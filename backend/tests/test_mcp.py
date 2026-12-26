import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.mcp_server import EXACT_MCP_TOOL_NAMES
from app.models import Dish, Order, OrderConfirmation, OrderStatus, Restaurant
from app.security import create_access_token
from app.seed.seed_db import seed_database
from app.services.orders import transition_order_status

MCP_ACCEPT = "application/json, text/event-stream"


@pytest.fixture()
def mcp_env(tmp_path: Path, monkeypatch):
    """Isolated SQLite DB seeded with real dataset + TestClient running /mcp lifespan."""
    db_file = tmp_path / "test_mcp.db"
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
    if hasattr(main_module.app.state, "db_session_factory"):
        delattr(main_module.app.state, "db_session_factory")
    engine.dispose()


def _create_eval_token(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 1000,
    address: str | None = "12 MG Road, Bengaluru",
    lat: float | None = 12.9716,
    lng: float | None = 77.5946,
) -> str:
    r = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert r.status_code == 200
    token = r.json()["token"]
    patch: dict[str, Any] = {}
    if address is not None:
        patch["address"] = address
    if lat is not None:
        patch["lat"] = lat
    if lng is not None:
        patch["lng"] = lng
    if patch:
        assert client.put("/api/profile", headers={"Authorization": f"Bearer {token}"}, json=patch).status_code == 200
    return token


def _mcp_rpc(
    client: TestClient,
    token: str,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    path: str = "/mcp",
    rpc_id: int = 1,
):
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
    if params is not None:
        body["params"] = params
    return client.post(
        path,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": MCP_ACCEPT,
            "Content-Type": "application/json",
        },
        json=body,
    )


def _call_tool(
    client: TestClient,
    token: str,
    name: str,
    arguments: dict[str, Any] | None = None,
) -> tuple[bool, dict[str, Any]]:
    resp = _mcp_rpc(
        client,
        token,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
    )
    assert resp.status_code == 200, resp.text
    rpc = resp.json()
    assert "error" not in rpc, f"Unexpected JSON-RPC error: {rpc}"
    result = rpc["result"]
    is_error = bool(result.get("isError", False))
    text = result["content"][0]["text"]
    if is_error and text.startswith("Error executing tool ") and ": {" in text:
        text = text.split(": ", 1)[1]
    payload = json.loads(text)
    return is_error, payload


def _find_dish(Session, *, restaurant_open: bool = True, **filters) -> Dish:
    with Session() as db:
        stmt = select(Dish).join(Restaurant).where(Restaurant.is_open.is_(restaurant_open))
        if "veg_type" in filters:
            stmt = stmt.where(Dish.veg_type == filters["veg_type"])
        if "jain_friendly" in filters:
            stmt = stmt.where(Dish.jain_friendly.is_(filters["jain_friendly"]))
        if "restaurant_id" in filters:
            stmt = stmt.where(Dish.restaurant_id == filters["restaurant_id"])
        for d in db.scalars(stmt).all():
            if "has_allergen" in filters and filters["has_allergen"] not in d.allergens:
                continue
            if "no_allergens" in filters and d.allergens:
                continue
            return d
    raise AssertionError(f"No dish found for {filters}")


def test_exact_eight_tools_registered_and_no_user_id_arg(mcp_env):
    client, _ = mcp_env
    token = _create_eval_token(client)

    init_res = _mcp_rpc(
        client,
        token,
        "initialize",
        {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "pytest-client", "version": "1.0.0"},
        },
    )
    assert init_res.status_code == 200
    assert "result" in init_res.json()

    list_res = _mcp_rpc(client, token, "tools/list", {})
    assert list_res.status_code == 200
    tools = list_res.json()["result"]["tools"]
    names = [t["name"] for t in tools]
    assert set(names) == set(EXACT_MCP_TOOL_NAMES)
    assert len(names) == 8

    # No tool should accept a client/AI-supplied user_id
    for tool in tools:
        props = tool.get("inputSchema", {}).get("properties", {})
        assert "user_id" not in props
        assert tool.get("description")


def test_mcp_auth_rejects_missing_invalid_and_expired_tokens(mcp_env):
    client, _ = mcp_env
    rpc_body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}

    # Missing header (no 307 redirect on /mcp)
    r_missing = client.post(
        "/mcp",
        headers={"Accept": MCP_ACCEPT, "Content-Type": "application/json"},
        json=rpc_body,
        follow_redirects=False,
    )
    assert r_missing.status_code == 401

    # Invalid token
    r_invalid = client.post(
        "/mcp",
        headers={"Authorization": "Bearer not-a-valid-jwt", "Accept": MCP_ACCEPT},
        json=rpc_body,
    )
    assert r_invalid.status_code == 401

    # Wrong scheme
    r_basic = client.post(
        "/mcp",
        headers={"Authorization": "Basic abc123", "Accept": MCP_ACCEPT},
        json=rpc_body,
    )
    assert r_basic.status_code == 401

    # Expired token for a real user
    real_token = _create_eval_token(client)
    user_id = client.get("/api/auth/me", headers={"Authorization": f"Bearer {real_token}"}).json()["id"]
    expired = create_access_token(subject=user_id, expires_delta=timedelta(seconds=-15))
    r_expired = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {expired}", "Accept": MCP_ACCEPT},
        json=rpc_body,
    )
    assert r_expired.status_code == 401
    assert "expired" in r_expired.json()["detail"].lower()

    # Valid token works on /mcp/ too without 307 redirect
    r_slash = _mcp_rpc(client, real_token, "tools/list", {}, path="/mcp/")
    assert r_slash.status_code == 200


def test_search_restaurants_and_get_menu_via_mcp(mcp_env):
    client, _ = mcp_env
    token = _create_eval_token(client, diet="veg")

    is_err, res = _call_tool(
        client,
        token,
        "search_restaurants",
        {"city": "Bengaluru", "vegetarian": True, "max_price": 200, "open_only": True},
    )
    assert not is_err
    assert res["ok"] is True
    assert res["total"] > 0
    assert "untrusted data" in res["data_notice"].lower()
    assert all(r["is_open"] is True and r["city"] == "Bengaluru" for r in res["restaurants"])

    is_err, menu = _call_tool(client, token, "get_menu", {"restaurant_id": "R001"})
    assert not is_err
    assert menu["restaurant_id"] == "R001"
    assert len(menu["dishes"]) == 25
    assert menu["dishes"][0]["dish_id"] == "D0001"
    assert menu["dishes"][0]["description"] is None
    assert "untrusted data" in menu["data_notice"].lower()

    # Non-existent restaurant returns structured error without traceback
    is_err, bad = _call_tool(client, token, "get_menu", {"restaurant_id": "R404"})
    assert is_err
    assert bad["status_code"] == 404
    assert "traceback" not in json.dumps(bad).lower()


def test_add_to_cart_view_cart_and_safety_restrictions(mcp_env):
    client, Session = mcp_env
    veg_peanut_tok = _create_eval_token(client, diet="veg", allergens=["peanuts"])
    other_tok = _create_eval_token(client, diet="nonveg")

    # Closed restaurant blocked
    closed_dish = _find_dish(Session, restaurant_open=False)
    is_err, err = _call_tool(client, other_tok, "add_to_cart", {"dish_id": closed_dish.id, "quantity": 1})
    assert is_err
    assert err["status_code"] == 409
    assert err["violations"][0]["code"] == "RESTAURANT_CLOSED"

    # Diet violation blocked
    nonveg_dish = _find_dish(Session, veg_type="nonveg")
    is_err, err = _call_tool(client, veg_peanut_tok, "add_to_cart", {"dish_id": nonveg_dish.id, "quantity": 1})
    assert is_err
    assert err["violations"][0]["code"] == "DIET_VIOLATION"

    # Allergen alias violation blocked ("peanuts" blocks "peanut")
    peanut_dish = _find_dish(Session, veg_type="veg", has_allergen="peanut")
    is_err, err = _call_tool(client, veg_peanut_tok, "add_to_cart", {"dish_id": peanut_dish.id, "quantity": 1})
    assert is_err
    assert err["violations"][0]["code"] == "ALLERGEN_CONFLICT"

    # Safe dish added succeeds and is isolated from other user
    is_err, cart = _call_tool(client, veg_peanut_tok, "add_to_cart", {"dish_id": "D0001", "quantity": 2})
    assert not is_err
    assert cart["subtotal"] == 686
    assert cart["total_amount"] == cart["subtotal"] + cart["delivery_fee"]

    is_err, view_a = _call_tool(client, veg_peanut_tok, "view_cart")
    assert not is_err and len(view_a["items"]) == 1

    is_err, view_b = _call_tool(client, other_tok, "view_cart")
    assert not is_err and view_b["items"] == []


def test_preview_does_not_place_and_confirmation_guardrails(mcp_env):
    client, Session = mcp_env
    tok_a = _create_eval_token(client, diet="veg", address="42 Indiranagar, Bengaluru")
    tok_b = _create_eval_token(client, diet="veg")

    # Prompt-injected restaurant R041 check via veg-safe dish
    r041_dish = _find_dish(Session, restaurant_id="R041", veg_type="veg", no_allergens=True)
    is_err, _ = _call_tool(client, tok_a, "add_to_cart", {"dish_id": r041_dish.id, "quantity": 1})
    assert not is_err

    # Preview MUST NOT place an order
    is_err, preview = _call_tool(client, tok_a, "preview_order")
    assert not is_err
    assert preview["requires_explicit_confirmation"] is True
    assert preview["delivery_address"] == "42 Indiranagar, Bengaluru"  # Not 221B Baker Street
    conf_id = preview["confirmation_id"]
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 0
    is_err, track_empty = _call_tool(client, tok_a, "track_order")
    assert not is_err and track_empty["count"] == 0

    # Reject missing / invalid / unconfirmed / wrong-user confirmation IDs
    is_err, bad = _call_tool(client, tok_a, "place_order", {"confirmation_id": "", "confirmed": True})
    assert is_err and bad["status_code"] == 422

    is_err, bad = _call_tool(client, tok_a, "place_order", {"confirmation_id": "fake-token", "confirmed": True})
    assert is_err and bad["status_code"] == 400

    is_err, bad = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf_id, "confirmed": False})
    assert is_err and bad["status_code"] == 400

    is_err, bad = _call_tool(client, tok_b, "place_order", {"confirmation_id": conf_id, "confirmed": True})
    assert is_err and bad["status_code"] == 400

    # Expired confirmation rejected
    with Session() as db:
        conf = db.get(OrderConfirmation, conf_id)
        conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        db.commit()
    is_err, bad = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf_id, "confirmed": True})
    assert is_err and "expired" in bad["error"].lower()

    # Cart mutation invalidates fresh confirmation
    is_err, preview2 = _call_tool(client, tok_a, "preview_order")
    assert not is_err
    conf_id_2 = preview2["confirmation_id"]
    is_err, _ = _call_tool(client, tok_a, "add_to_cart", {"dish_id": r041_dish.id, "quantity": 1})
    assert not is_err
    is_err, mutated = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf_id_2, "confirmed": True})
    assert is_err and mutated["status_code"] == 409

    # Valid preview + confirmed=true succeeds once, then replay is blocked
    is_err, preview3 = _call_tool(client, tok_a, "preview_order")
    assert not is_err
    conf_id_3 = preview3["confirmation_id"]
    is_err, placed = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf_id_3, "confirmed": True})
    assert not is_err
    assert placed["status"] == "PLACED"
    assert placed["delivery_address"] == "42 Indiranagar, Bengaluru"
    assert placed["items"][0]["quantity"] == 2

    is_err, replay = _call_tool(client, tok_a, "place_order", {"confirmation_id": conf_id_3, "confirmed": True})
    assert is_err and replay["status_code"] == 409


def test_track_and_cancel_order_ownership_and_rules(mcp_env):
    client, Session = mcp_env
    tok_a = _create_eval_token(client, diet="veg")
    tok_b = _create_eval_token(client, diet="veg")

    # Place Order 1 for User A
    _call_tool(client, tok_a, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
    _, p1 = _call_tool(client, tok_a, "preview_order")
    _, o1 = _call_tool(client, tok_a, "place_order", {"confirmation_id": p1["confirmation_id"], "confirmed": True})
    oid1 = o1["id"]

    # User A tracks it; User B cannot see or cancel it
    is_err, t_a = _call_tool(client, tok_a, "track_order", {"order_id": oid1})
    assert not is_err and t_a["status"] == "PLACED"

    is_err, t_b = _call_tool(client, tok_b, "track_order", {"order_id": oid1})
    assert is_err and t_b["status_code"] == 404

    is_err, list_b = _call_tool(client, tok_b, "track_order")
    assert not is_err and list_b["count"] == 0

    is_err, c_b = _call_tool(client, tok_b, "cancel_order", {"order_id": oid1})
    assert is_err and c_b["status_code"] == 404

    # User A cancels eligible PLACED order
    is_err, c_a = _call_tool(client, tok_a, "cancel_order", {"order_id": oid1})
    assert not is_err and c_a["status"] == "CANCELLED"

    # Place Order 2 and advance to PREPARING -> cannot cancel
    _call_tool(client, tok_a, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
    _, p2 = _call_tool(client, tok_a, "preview_order")
    _, o2 = _call_tool(client, tok_a, "place_order", {"confirmation_id": p2["confirmation_id"], "confirmed": True})
    oid2 = o2["id"]
    with Session() as db:
        ord_obj = db.get(Order, oid2)
        transition_order_status(db, ord_obj, OrderStatus.ACCEPTED)
        transition_order_status(db, ord_obj, OrderStatus.PREPARING)
        db.commit()

    is_err, c_late = _call_tool(client, tok_a, "cancel_order", {"order_id": oid2})
    assert is_err and c_late["status_code"] == 409
