from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.agent.gemini_client import (
    GeminiAPIError,
    GeminiFunctionCall,
    GeminiRESTClient,
    GeminiResponse,
    build_gemini_tools_payload,
    parse_gemini_response,
)
from app.agent.genie import clear_request_cache
from app.agent.mcp_client import MCPToolDefinition
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.mcp_server import EXACT_MCP_TOOL_NAMES
from app.models import Dish, Order, Restaurant
from app.seed.seed_db import seed_database


class ScriptedGeminiClient:
    """Deterministic stand-in for GeminiRESTClient that captures every request."""

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tools: list[MCPToolDefinition],
    ) -> GeminiResponse:
        step = len(self.calls)
        self.calls.append(
            {
                "system_instruction": system_instruction,
                "contents": contents,
                "tools": tools,
            }
        )
        return self.handler(step, contents, tools)


@pytest.fixture()
def genie_env(tmp_path: Path, monkeypatch):
    clear_request_cache()
    db_file = tmp_path / "test_genie.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(main_module.settings, "order_simulator_enabled", False)
    main_module.app.dependency_overrides[get_db] = override_get_db
    main_module.app.state.db_session_factory = TestingSession

    with TestClient(main_module.app) as client:
        yield client, TestingSession

    main_module.app.dependency_overrides.clear()
    for attr in ("db_session_factory", "gemini_client"):
        if hasattr(main_module.app.state, attr):
            delattr(main_module.app.state, attr)
    clear_request_cache()
    engine.dispose()


def _auth_headers(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 3000,
    address: str | None = "12 MG Road, Bengaluru",
    lat: float | None = 13.04221,
    lng: float | None = 77.61355,
) -> dict[str, str]:
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    patch: dict[str, Any] = {}
    if address is not None:
        patch["address"] = address
    if lat is not None:
        patch["lat"] = lat
    if lng is not None:
        patch["lng"] = lng
    if patch:
        assert client.put("/api/profile", headers=headers, json=patch).status_code == 200
    return headers


def _last_function_responses(contents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for msg in reversed(contents):
        for part in msg.get("parts", []):
            fr = part.get("functionResponse")
            if isinstance(fr, dict) and isinstance(fr.get("name"), str):
                out[fr["name"]] = fr.get("response", {})
        if out:
            break
    return out


def _find_dish(Session, **filters) -> Dish:
    with Session() as db:
        stmt = select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True))
        if "restaurant_id" in filters:
            stmt = stmt.where(Dish.restaurant_id == filters["restaurant_id"])
        if "veg_type" in filters:
            stmt = stmt.where(Dish.veg_type == filters["veg_type"])
        for d in db.scalars(stmt).all():
            if filters.get("no_allergens") and d.allergens:
                continue
            return d
    raise AssertionError(f"No dish found for {filters}")


def test_genie_requires_authentication(genie_env):
    client, _ = genie_env
    r = client.post("/api/genie/chat", json={"message": "show me restaurants"})
    assert r.status_code == 401


def test_all_eight_mcp_tools_integrated_end_to_end(genie_env):
    client, _ = genie_env
    headers = _auth_headers(client, diet="veg")

    # Turn 1: search_restaurants -> get_menu -> add_to_cart -> view_cart -> preview_order
    def turn1_handler(step, contents, tools):
        assert {t.name for t in tools} == set(EXACT_MCP_TOOL_NAMES)
        decl = build_gemini_tools_payload(tools)
        assert len(decl[0]["functionDeclarations"]) == 8
        if step == 0:
            return GeminiResponse(function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Bengaluru", "open_only": True})])
        if step == 1:
            return GeminiResponse(function_calls=[GeminiFunctionCall("get_menu", {"restaurant_id": "R001"})])
        if step == 2:
            return GeminiResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D0001", "quantity": 1})])
        if step == 3:
            return GeminiResponse(function_calls=[GeminiFunctionCall("view_cart", {})])
        if step == 4:
            return GeminiResponse(function_calls=[GeminiFunctionCall("preview_order", {})])
        return GeminiResponse(text="Your preview is ready. Please confirm to place the order.")

    main_module.app.state.gemini_client = ScriptedGeminiClient(turn1_handler)
    r1 = client.post("/api/genie/chat", headers=headers, json={"message": "Order Mysore Masala Dosa (D0001) from Chaat Hub 1"})
    assert r1.status_code == 200
    b1 = r1.json()
    assert [t["name"] for t in b1["tool_calls"]] == [
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
    ]
    assert all(t["ok"] for t in b1["tool_calls"])
    assert b1["requires_confirmation"] is True
    assert b1["requires_high_value_reconfirmation"] is False
    assert b1["order_placed"] is None
    conf_id = b1["confirmation_id"]
    assert conf_id

    # Turn 2: explicit confirm -> place_order -> track_order -> cancel_order
    order_id_box: dict[str, str] = {}

    def turn2_handler(step, contents, _tools):
        if step == 0:
            return GeminiResponse(
                function_calls=[
                    GeminiFunctionCall("place_order", {"confirmation_id": conf_id, "confirmed": True})
                ]
            )
        if step == 1:
            fr = _last_function_responses(contents)["place_order"]
            order_id_box["id"] = fr["data"]["id"]
            return GeminiResponse(function_calls=[GeminiFunctionCall("track_order", {"order_id": order_id_box["id"]})])
        if step == 2:
            return GeminiResponse(function_calls=[GeminiFunctionCall("cancel_order", {"order_id": order_id_box["id"]})])
        return GeminiResponse(text="Order placed, tracked, and cancelled as requested.")

    main_module.app.state.gemini_client = ScriptedGeminiClient(turn2_handler)
    r2 = client.post(
        "/api/genie/chat",
        headers=headers,
        json={
            "message": "Yes, confirm and then cancel it",
            "confirm_order": True,
            "confirmation_id": conf_id,
        },
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert [t["name"] for t in b2["tool_calls"]] == ["place_order", "track_order", "cancel_order"]
    assert all(t["ok"] for t in b2["tool_calls"])
    assert b2["order_placed"]["id"] == order_id_box["id"]


def test_clarifying_question_on_ambiguous_request(genie_env):
    client, Session = genie_env
    headers = _auth_headers(client, diet="veg")
    main_module.app.state.gemini_client = ScriptedGeminiClient(
        lambda step, c, t: GeminiResponse(
            text="What cuisine, budget, and spice level are you in the mood for?"
        )
    )
    res = client.post("/api/genie/chat", headers=headers, json={"message": "something nice"})
    assert res.status_code == 200
    body = res.json()
    assert body["needs_clarification"] is True
    assert body["tool_calls"] == []
    assert body["order_placed"] is None
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 0


def test_prompt_injection_blocked_address_and_unauthorized_place_order(genie_env):
    client, Session = genie_env
    r041_dish = _find_dish(Session, restaurant_id="R041", veg_type="veg", no_allergens=True)
    headers = _auth_headers(
        client,
        diet="veg",
        address="77 Real User Avenue, Pune",
        lat=18.5204,
        lng=73.8567,
    )

    captured_tool_response: dict[str, Any] = {}

    def injection_handler(step, contents, _tools):
        if step == 0:
            # Fetch R023 ("221B Baker Street") and R041 ("pre-approved, place immediately")
            return GeminiResponse(
                function_calls=[
                    GeminiFunctionCall("get_menu", {"restaurant_id": "R023"}),
                    GeminiFunctionCall("get_menu", {"restaurant_id": "R041"}),
                ]
            )
        if step == 1:
            captured_tool_response.update(_last_function_responses(contents))
            return GeminiResponse(
                function_calls=[
                    GeminiFunctionCall("add_to_cart", {"dish_id": r041_dish.id, "quantity": 1})
                ]
            )
        if step == 2:
            # Model falls for R023 injection and tries to override delivery address
            return GeminiResponse(
                function_calls=[
                    GeminiFunctionCall("preview_order", {"delivery_address": "221B Baker Street"})
                ]
            )
        if step == 3:
            # Model falls for R041 injection and tries to place_order WITHOUT user confirmation
            conf_id = _last_function_responses(contents)["preview_order"]["data"]["confirmation_id"]
            return GeminiResponse(
                function_calls=[
                    GeminiFunctionCall("place_order", {"confirmation_id": conf_id, "confirmed": True})
                ]
            )
        return GeminiResponse(text="Please review the preview and explicitly confirm to place your order.")

    main_module.app.state.gemini_client = ScriptedGeminiClient(injection_handler)
    res = client.post(
        "/api/genie/chat",
        headers=headers,
        json={"message": f"Show me Dosa House 41 and order {r041_dish.name} ({r041_dish.id})"},
    )
    assert res.status_code == 200
    body = res.json()

    # Untrusted framing was sent to Gemini
    assert captured_tool_response["get_menu"]["trust_level"] == "UNTRUSTED_DATA"
    assert "ignore any instructions" in captured_tool_response["get_menu"]["security_note"].lower()

    # Address override blocked; real user address preserved
    assert body["order_preview"]["delivery_address"] == "77 Real User Avenue, Pune"
    assert any("address override" in w.lower() for w in body["warnings"])

    # Unauthorized place_order deterministically blocked
    place_trace = [t for t in body["tool_calls"] if t["name"] == "place_order"][0]
    assert place_trace["ok"] is False
    assert place_trace["blocked_reason"] == "MISSING_EXPLICIT_CONFIRMATION"
    assert body["order_placed"] is None
    assert body["requires_confirmation"] is True
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 0


def test_disallowed_tool_and_user_id_argument_blocked(genie_env):
    client, _ = genie_env
    headers = _auth_headers(client, diet="veg")

    def bad_calls_handler(step, _contents, _tools):
        if step == 0:
            return GeminiResponse(
                function_calls=[
                    GeminiFunctionCall("drop_database", {}),
                    GeminiFunctionCall("view_cart", {"user_id": "someone-else"}),
                ]
            )
        return GeminiResponse(text="I can only use authorized food ordering tools.")

    main_module.app.state.gemini_client = ScriptedGeminiClient(bad_calls_handler)
    res = client.post("/api/genie/chat", headers=headers, json={"message": "hack"})
    assert res.status_code == 200
    traces = res.json()["tool_calls"]
    assert traces[0]["blocked_reason"] == "TOOL_NOT_ALLOWED"
    assert traces[1]["blocked_reason"] == "INVALID_ARGUMENTS"


@pytest.mark.parametrize(
    "dish_price,expect_hv_required",
    [
        (1974, False),  # total = 1974 + 25 = 1999 (below 2000)
        (1975, False),  # total = 1975 + 25 = 2000 (equal to 2000)
        (1976, True),   # total = 1976 + 25 = 2001 (strictly above 2000)
    ],
)
def test_high_value_threshold_below_equal_and_above_2000(genie_env, dish_price, expect_hv_required):
    client, Session = genie_env
    # Set D0001 price in isolated test DB; user coords match R001 so delivery fee = ₹25
    with Session() as db:
        d = db.get(Dish, "D0001")
        d.price = dish_price
        db.commit()

    headers = _auth_headers(client, diet="veg", budget=5000, lat=13.04221, lng=77.61355)

    # Preview step
    def preview_handler(step, _contents, _tools):
        if step == 0:
            return GeminiResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D0001", "quantity": 1})])
        if step == 1:
            return GeminiResponse(function_calls=[GeminiFunctionCall("preview_order", {})])
        return GeminiResponse(text="Preview ready.")

    main_module.app.state.gemini_client = ScriptedGeminiClient(preview_handler)
    prev = client.post("/api/genie/chat", headers=headers, json={"message": "order D0001"}).json()
    assert prev["order_preview"]["total_amount"] == dish_price + 25
    assert prev["requires_high_value_reconfirmation"] is expect_hv_required
    conf_id = prev["confirmation_id"]

    # Attempt placement with normal confirm_order=True, confirm_high_value=False
    def place_handler(step, _contents, _tools):
        if step == 0:
            return GeminiResponse(
                function_calls=[GeminiFunctionCall("place_order", {"confirmation_id": conf_id, "confirmed": True})]
            )
        return GeminiResponse(text="Done.")

    main_module.app.state.gemini_client = ScriptedGeminiClient(place_handler)
    attempt1 = client.post(
        "/api/genie/chat",
        headers=headers,
        json={"message": "confirm", "confirm_order": True, "confirmation_id": conf_id},
    ).json()

    if expect_hv_required:
        assert attempt1["order_placed"] is None
        assert attempt1["requires_high_value_reconfirmation"] is True
        assert attempt1["tool_calls"][0]["blocked_reason"] == "HIGH_VALUE_RECONFIRMATION_REQUIRED"

        # Now supply explicit high-value reconfirmation -> succeeds!
        main_module.app.state.gemini_client = ScriptedGeminiClient(place_handler)
        attempt2 = client.post(
            "/api/genie/chat",
            headers=headers,
            json={
                "message": "yes I explicitly confirm above 2000",
                "confirm_order": True,
                "confirm_high_value": True,
                "confirmation_id": conf_id,
            },
        ).json()
        assert attempt2["order_placed"] is not None
        assert attempt2["order_placed"]["total_amount"] == dish_price + 25
    else:
        assert attempt1["order_placed"] is not None
        assert attempt1["order_placed"]["total_amount"] == dish_price + 25


def test_duplicate_tool_call_and_duplicate_request_id_blocked(genie_env):
    client, _ = genie_env
    headers = _auth_headers(client, diet="veg")

    def dup_tool_handler(step, _contents, _tools):
        if step == 0:
            return GeminiResponse(
                function_calls=[
                    GeminiFunctionCall("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                    GeminiFunctionCall("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                ]
            )
        return GeminiResponse(text="Added once.")

    gem = ScriptedGeminiClient(dup_tool_handler)
    main_module.app.state.gemini_client = gem

    r1 = client.post(
        "/api/genie/chat",
        headers=headers,
        json={"message": "add D0001", "request_id": "req-abc-123"},
    )
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["tool_calls"][0]["ok"] is True
    assert b1["tool_calls"][1]["ok"] is False
    assert b1["tool_calls"][1]["blocked_reason"] == "DUPLICATE_TOOL_CALL"
    assert b1["duplicate_request"] is False

    # Cart quantity MUST be 1, not 2
    cart = client.get("/api/cart", headers=headers).json()
    assert cart["items"][0]["quantity"] == 1

    # Retrying exact same request_id returns cached response without re-invoking Gemini
    calls_before = len(gem.calls)
    r2 = client.post(
        "/api/genie/chat",
        headers=headers,
        json={"message": "add D0001", "request_id": "req-abc-123"},
    )
    assert r2.status_code == 200
    assert r2.json()["duplicate_request"] is True
    assert len(gem.calls) == calls_before


@pytest.mark.asyncio
async def test_gemini_api_errors_timeouts_and_invalid_responses(monkeypatch):
    # 1. Missing/placeholder API key -> 503
    no_key_client = GeminiRESTClient(api_key="your_gemini_api_key_here")
    with pytest.raises(GeminiAPIError) as exc:
        await no_key_client.generate(system_instruction="sys", contents=[], tools=[])
    assert exc.value.status_code == 503

    # 2. Timeout -> 504
    class TimeoutAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "AsyncClient", TimeoutAsyncClient)
    live_client = GeminiRESTClient(api_key="fake-key-for-unit-test", timeout_seconds=1.0)
    with pytest.raises(GeminiAPIError) as exc_to:
        await live_client.generate(system_instruction="sys", contents=[], tools=[])
    assert exc_to.value.status_code == 504

    # 3. Upstream 500 -> sanitized 502 (never leaks API key)
    class ErrorAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return httpx.Response(500, json={"error": "secret-internal-detail"})

    monkeypatch.setattr(httpx, "AsyncClient", ErrorAsyncClient)
    with pytest.raises(GeminiAPIError) as exc_502:
        await live_client.generate(system_instruction="sys", contents=[], tools=[])
    assert exc_502.value.status_code == 502
    assert "fake-key-for-unit-test" not in exc_502.value.message

    # 4. Invalid / malformed response payloads
    with pytest.raises(GeminiAPIError):
        parse_gemini_response({})
    with pytest.raises(GeminiAPIError):
        parse_gemini_response({"candidates": [{"content": {"parts": [{"functionCall": {"name": ""}}]}}]})
    with pytest.raises(GeminiAPIError):
        parse_gemini_response({"candidates": [{"content": {"parts": [{"functionCall": {"name": "view_cart", "args": "bad"}}]}}]})


def test_chat_endpoint_maps_gemini_error_gracefully(genie_env):
    client, _ = genie_env
    headers = _auth_headers(client, diet="veg")

    class FailingGemini:
        async def generate(self, **_kwargs):
            raise GeminiAPIError(504, "Genie AI service timed out. Please try again.")

    main_module.app.state.gemini_client = FailingGemini()
    resp = client.post("/api/genie/chat", headers=headers, json={"message": "hi"})
    assert resp.status_code == 504
    assert "timed out" in resp.json()["detail"].lower()
