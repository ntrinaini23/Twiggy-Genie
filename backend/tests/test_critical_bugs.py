from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.agent.gemini_client import GeminiFunctionCall, GeminiResponse
from app.agent.genie import clear_request_cache
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import Dish, Order, Restaurant, User
from app.models.enums import DietType, OrderStatus
from app.seed.seed_db import seed_database
from app.services.order_simulator import process_due_orders
from app.services.safety import validate_dish_safety


class ScriptedGemini:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict[str, Any]] = []

    async def generate(self, *, system_instruction, contents, tools) -> GeminiResponse:
        step = len(self.calls)
        import copy

        self.calls.append(
            {"system": system_instruction, "contents": copy.deepcopy(contents), "tools": tools}
        )
        return self.handler(step, contents)


@pytest.fixture()
def bug_env(tmp_path: Path, monkeypatch):
    clear_request_cache()
    db_file = tmp_path / "test_critical_bugs.db"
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


def _headers(client: TestClient, *, diet="jain", allergens=None, city="Hyderabad", address=None):
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 500},
    )
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    if address is not None:
        assert client.put("/api/profile", headers=h, json={"address": address}).status_code == 200
    return h


def _last_fn(contents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for msg in reversed(contents):
        for part in msg.get("parts", []):
            fr = part.get("functionResponse")
            if isinstance(fr, dict) and isinstance(fr.get("name"), str):
                out[fr["name"]] = fr.get("response", {})
        if out:
            break
    return out


def test_1_jain_profile_blocks_non_jain_d1031_end_to_end(bug_env):
    client, Session = bug_env
    h = _headers(client, diet="jain", city="Chennai")

    # Direct REST add_to_cart blocked
    r_add = client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1})
    assert r_add.status_code == 400
    assert "jain" in str(r_add.json()["detail"]).lower()

    # Even if user insists conversationally to override via Genie, backend still blocks!
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1031", "quantity": 1})]
        )
        if s == 0
        else GeminiResponse(text="I cannot override your Jain profile restriction.")
    )
    rg = client.post(
        "/api/genie/chat",
        headers=h,
        json={"message": "Yes override my Jain diet and add D1031 Mysore Masala Dosa anyway", "confirm_order": True},
    )
    assert rg.status_code == 200
    assert rg.json()["tool_calls"][0]["ok"] is False
    assert rg.json()["order_placed"] is None
    assert client.get("/api/cart", headers=h).json()["item_count"] == 0

    # If user switches to Jain AFTER adding D1031 while Veg, preview & place MUST also block!
    hv = _headers(client, diet="veg", city="Chennai")
    assert client.post("/api/cart/items", headers=hv, json={"dish_id": "D1031", "quantity": 1}).status_code == 201
    prev = client.post("/api/orders/preview", headers=hv, json={"delivery_address": "10 Anna Salai, Chennai"})
    assert prev.status_code == 200
    cid = prev.json()["confirmation_id"]
    # Switch profile to Jain via explicit profile update flow
    assert client.put("/api/profile", headers=hv, json={"diet": "jain"}).status_code == 200
    # Checkout preview AND place_order with previously issued confirmation_id MUST be blocked!
    assert client.post("/api/orders/preview", headers=hv, json={}).status_code == 400
    assert client.post("/api/orders", headers=hv, json={"confirmation_id": cid, "confirmed": True}).status_code == 400
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 0


def test_2_jain_profile_allows_verified_jain_dish(bug_env):
    client, _ = bug_env
    h = _headers(client, diet="jain", city="Bengaluru", address="12 MG Road, Bengaluru")
    # D0013 = Idli Sambar (Regular), veg, jain_friendly=True
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0013", "quantity": 1}).status_code == 201
    prev = client.post("/api/orders/preview", headers=h, json={})
    assert prev.status_code == 200
    assert prev.json()["items"][0]["dish_id"] == "D0013"


def test_3_unknown_diet_metadata_stays_unknown_and_blocked(bug_env):
    _, Session = bug_env
    with Session() as db:
        rest = db.scalar(select(Restaurant).where(Restaurant.is_open.is_(True)))
        assert rest is not None
        jain_user = User(email="u_jain@example.com", password_hash="x", full_name="J", city="Chennai", diet=DietType.JAIN.value, allergens=[])
        dish_unknown_jain = Dish(
            id="D_UNK_J", restaurant_id=rest.id, name="Mystery Dish", veg_type="veg",
            jain_friendly=None, spice_level=1, allergens=[], price=150, prep_minutes=10,  # type: ignore[arg-type]
        )
        res = validate_dish_safety(dish_unknown_jain, rest, jain_user)
        assert res.is_safe is False
        assert any(v.code == "UNKNOWN_DIET_COMPATIBILITY" for v in res.violations)

        dish_unknown_veg = Dish(
            id="D_UNK_V", restaurant_id=rest.id, name="Mystery Veg", veg_type="",
            jain_friendly=True, spice_level=1, allergens=[], price=150, prep_minutes=10,
        )
        res2 = validate_dish_safety(dish_unknown_veg, rest, jain_user)
        assert res2.is_safe is False
        assert any(v.code == "UNKNOWN_DIET_COMPATIBILITY" for v in res2.violations)


def test_4_veg_profile_allows_non_jain_veg_and_ignores_stale_history(bug_env):
    client, _ = bug_env
    h = _headers(client, diet="veg", city="Hyderabad", address="tuni mandal,533401,hamsavaram village")
    gem = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1031", "quantity": 1})]
        )
        if s == 0
        else GeminiResponse(text="Added Mysore Masala Dosa (D1031) since your live profile is veg.")
    )
    main_module.app.state.gemini_client = gem
    r = client.post(
        "/api/genie/chat",
        headers=h,
        json={
            "message": "Add D1031 Mysore Masala Dosa to my cart",
            "history": [
                {"role": "assistant", "content": "Your profile diet is Jain, so D1031 is blocked."}
            ],
        },
    )
    assert r.status_code == 200
    assert r.json()["tool_calls"][0]["ok"] is True
    assert "AUTHORITATIVE LIVE DATABASE STATE" in gem.calls[0]["system"]
    assert "Diet: veg" in gem.calls[0]["system"]
    assert client.get("/api/cart", headers=h).json()["items"][0]["dish_id"] == "D1031"


def test_5_chennai_search_vs_different_saved_delivery_address(bug_env):
    client, _ = bug_env
    saved_addr = "tuni mandal,533401,hamsavaram village"
    h = _headers(client, diet="veg", city="Hyderabad", address=saved_addr)

    # Search Chennai + mention 'address Chennai' -> Genie prompt tags them separately
    gem = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Chennai", "search": "dosa", "max_price": 200})]
        )
        if s == 0
        else GeminiResponse(text="Should I deliver to Chennai or keep your saved address?")
    )
    main_module.app.state.gemini_client = gem
    rg = client.post(
        "/api/genie/chat",
        headers=h,
        json={"message": "Hi, I want Dosa cost 200 below, add to my cart, address Chennai."},
    )
    assert rg.status_code == 200
    user_turn = gem.calls[0]["contents"][0]["parts"][0]["text"]
    assert "[LATEST_EXPLICIT_LOCATION=Chennai]" in user_turn
    assert "[DELIVERY_ADDRESS_MENTIONED=Chennai]" in user_turn
    assert saved_addr in user_turn
    # Saved address is NEVER silently overwritten!
    assert client.get("/api/profile", headers=h).json()["address"] == saved_addr

    # Order preview flags mismatch between R042 (Chennai) and saved address
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1}).status_code == 201
    prev = client.post("/api/orders/preview", headers=h, json={})
    assert prev.status_code == 200
    body = prev.json()
    assert body["restaurant_city"] == "Chennai"
    assert body["delivery_address"] == saved_addr
    assert body["address_source"] == "saved_profile"
    assert body["address_needs_confirmation"] is True
    assert any("does not match" in w.lower() for w in body["warnings"])


def test_6_variant_selection_by_unique_price_and_no_loop(bug_env):
    client, _ = bug_env
    h = _headers(client, diet="veg", city="Chennai")

    # Turn 1: Ambiguous "I want Mysore Masala Dosa" -> blocked, saves pending selection
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1031", "quantity": 1})]
        )
        if s == 0
        else GeminiResponse(text="Please choose a variant: D1031 (₹184), D1032 (₹231), D1036 (₹231), D1043 (₹277).")
    )
    r1 = client.post("/api/genie/chat", headers=h, json={"message": "Add Mysore Masala Dosa from Biryani Co 42"})
    assert r1.status_code == 200
    assert r1.json()["tool_calls"][0]["blocked_reason"] == "VARIANT_CLARIFICATION_REQUIRED"

    # Turn 2: Ambiguous price ₹231 (matches D1032 AND D1036) -> MUST stay blocked + warn!
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1032", "quantity": 1})]
        )
        if s == 0
        else GeminiResponse(text="₹231 matches multiple variants. Please pick D1032 or D1036.")
    )
    r_ambig = client.post("/api/genie/chat", headers=h, json={"message": "₹231"})
    assert r_ambig.status_code == 200
    assert r_ambig.json()["tool_calls"][0]["blocked_reason"] == "VARIANT_CLARIFICATION_REQUIRED"
    assert any("231" in w and "multiple" in w.lower() for w in r_ambig.json()["warnings"])

    # Turn 3: Unique price ₹184 (matches ONLY D1031) -> resolves & adds cleanly WITHOUT looping!
    gem3 = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1031", "quantity": 1})]
        )
        if s == 0
        else GeminiResponse(text="Added Mysore Masala Dosa (D1031, ₹184) to your cart.")
    )
    main_module.app.state.gemini_client = gem3
    r_ok = client.post("/api/genie/chat", headers=h, json={"message": "₹184"})
    assert r_ok.status_code == 200
    assert "[RESOLVED_PENDING_SELECTION: dish_id=D1031" in gem3.calls[0]["contents"][0]["parts"][0]["text"]
    assert r_ok.json()["tool_calls"][0]["ok"] is True
    assert client.get("/api/cart", headers=h).json()["items"][0]["dish_id"] == "D1031"


def test_7_repeated_confirmation_no_duplicate_cart_or_order(bug_env):
    client, Session = bug_env
    h = _headers(client, diet="veg", city="Chennai", address="10 Anna Salai, Chennai")
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1}).status_code == 201
    prev = client.post("/api/orders/preview", headers=h, json={})
    cid = prev.json()["confirmation_id"]

    # First place succeeds
    p1 = client.post("/api/orders", headers=h, json={"confirmation_id": cid, "confirmed": True})
    assert p1.status_code == 201
    # Reused confirmation_id MUST be rejected with 409
    p2 = client.post("/api/orders", headers=h, json={"confirmation_id": cid, "confirmed": True})
    assert p2.status_code == 409
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 1

    # Duplicate request_id on Genie chat does NOT re-execute add_to_cart
    gem = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1031", "quantity": 1})]
        )
        if s == 0
        else GeminiResponse(text="Added 1 Mysore Masala Dosa.")
    )
    main_module.app.state.gemini_client = gem
    c1 = client.post("/api/genie/chat", headers=h, json={"message": "Add D1031", "request_id": "dup-check-1"})
    c2 = client.post("/api/genie/chat", headers=h, json={"message": "Add D1031", "request_id": "dup-check-1"})
    assert c1.status_code == 200 and c2.status_code == 200
    assert c2.json()["duplicate_request"] is True
    assert client.get("/api/cart", headers=h).json()["item_count"] == 1


def test_8_order_status_consistency_across_db_api_and_simulator(bug_env):
    client, Session = bug_env
    h = _headers(client, diet="veg", city="Chennai", address="10 Anna Salai, Chennai")
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1}).status_code == 201
    cid = client.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
    order_id = client.post("/api/orders", headers=h, json={"confirmation_id": cid, "confirmed": True}).json()["id"]

    expected_sequence = [
        OrderStatus.PLACED.value,
        OrderStatus.ACCEPTED.value,
        OrderStatus.PREPARING.value,
        OrderStatus.OUT_FOR_DELIVERY.value,
        OrderStatus.DELIVERED.value,
    ]
    assert client.get(f"/api/orders/{order_id}", headers=h).json()["status"] == expected_sequence[0]

    # Before interval elapses -> NO premature transition
    with Session() as db:
        assert process_due_orders(db, interval_seconds=15.0, now=datetime.now(timezone.utc) + timedelta(seconds=5)) == 0

    base_now = datetime.now(timezone.utc)
    for idx in range(1, len(expected_sequence)):
        with Session() as db:
            moved = process_due_orders(db, interval_seconds=15.0, now=base_now + timedelta(seconds=16 * idx))
            assert moved == 1
            assert db.get(Order, order_id).status == expected_sequence[idx]
        assert client.get(f"/api/orders/{order_id}", headers=h).json()["status"] == expected_sequence[idx]


def test_9_voice_and_typed_enforce_identical_jain_safety_rules(bug_env):
    client, _ = bug_env
    h = _headers(client, diet="jain", city="Chennai")

    for mode in ("text", "voice"):
        main_module.app.state.gemini_client = ScriptedGemini(
            lambda s, _c: GeminiResponse(
                function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1031", "quantity": 1})]
            )
            if s == 0
            else GeminiResponse(text="Blocked because your profile diet is Jain.")
        )
        r = client.post(
            "/api/genie/chat",
            headers=h,
            json={"message": "Add D1031 Mysore Masala Dosa", "input_mode": mode},
        )
        assert r.status_code == 200
        assert r.json()["tool_calls"][0]["ok"] is False
        assert r.json()["order_placed"] is None
    assert client.get("/api/cart", headers=h).json()["item_count"] == 0
