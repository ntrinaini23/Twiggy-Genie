from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.agent.gemini_client import GeminiFunctionCall, GeminiResponse
from app.agent.genie import clear_request_cache
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import Dish, Order, OrderStatus, Restaurant, User
from app.seed.seed_db import seed_database
from app.services.catalog import find_dish_variants_in_restaurant, search_restaurants
from app.services.order_simulator import process_due_orders
from app.services.orders import transition_order_status
from app.services.safety import validate_dish_safety


class ScriptedGemini:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict[str, Any]] = []

    async def generate(self, *, system_instruction, contents, tools) -> GeminiResponse:
        step = len(self.calls)
        self.calls.append({"system": system_instruction, "contents": contents, "tools": tools})
        return self.handler(step, contents)


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    clear_request_cache()
    db_file = tmp_path / "test_bugfixes.db"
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


def _headers(client: TestClient, *, diet="veg", allergens=None, city="Hyderabad", address="18 Banjara Hills, Hyderabad"):
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 1000},
    )
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    client.put("/api/profile", headers=h, json={"address": address, "lat": 17.385, "lng": 78.4867})
    return h


def _last_fn_responses(contents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for msg in reversed(contents):
        for part in msg.get("parts", []):
            fr = part.get("functionResponse")
            if isinstance(fr, dict) and isinstance(fr.get("name"), str):
                out[fr["name"]] = fr.get("response", {})
        if out:
            break
    return out


# BUG 1 + Conv 1 & 2: Restaurant search context (Andhra Pradesh vs Bengaluru)
def test_bug1_location_context_and_unsupported_region(env):
    client, _ = env
    # User profile is Hyderabad, but message explicitly asks for Andhra Pradesh then Bengaluru
    h = _headers(client, diet="veg", city="Hyderabad")

    # 1. Unsupported region "Andhra Pradesh" — must NOT return Hyderabad/Bengaluru stale rows
    captured1: dict[str, Any] = {}
    def ap_handler(step, contents):
        if step == 0:
            # Even if Gemini mistakenly sends stale city="Hyderabad", guard enforces "Andhra Pradesh"
            return GeminiResponse(function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Hyderabad", "vegetarian": True})])
        captured1.update(_last_fn_responses(contents))
        return GeminiResponse(text="Andhra Pradesh is not currently supported in our catalog.")

    main_module.app.state.gemini_client = ScriptedGemini(ap_handler)
    r1 = client.post("/api/genie/chat", headers=h, json={"message": "Find vegetarian restaurants in Andhra Pradesh."})
    assert r1.status_code == 200
    assert r1.json()["tool_calls"][0]["arguments"]["city"] == "Andhra Pradesh"
    sr_data = captured1["search_restaurants"]["data"]
    assert sr_data["total"] == 0
    assert "not currently supported" in sr_data["note"].lower()
    assert "Bengaluru" in sr_data["note"]

    # 2. Explicit "Bengaluru" overrides previous Andhra Pradesh and profile Hyderabad
    def blr_handler(step, contents):
        if step == 0:
            return GeminiResponse(function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Hyderabad", "vegetarian": True})])
        return GeminiResponse(text="Here are vegetarian restaurants in Bengaluru.")

    main_module.app.state.gemini_client = ScriptedGemini(blr_handler)
    r2 = client.post(
        "/api/genie/chat",
        headers=h,
        json={
            "message": "Find vegetarian restaurants in Bengaluru.",
            "history": [{"role": "user", "content": "Find vegetarian restaurants in Andhra Pradesh."}],
        },
    )
    assert r2.status_code == 200
    assert r2.json()["tool_calls"][0]["arguments"]["city"] == "Bengaluru"


# BUG 2 + Conv 3: Dish-name search + read dedup + menu scan cap + graceful max-rounds clarification
def test_bug2_dish_search_dedup_and_menu_scan_limit(env):
    client, Session = env
    with Session() as db:
        res = search_restaurants(db, search="paneer biryani", vegetarian=True)
        assert res.total > 0

    h = _headers(client, diet="veg", city="Mumbai")
    def loop_handler(step, _contents):
        # Attempt duplicate read + excessive get_menu scanning
        if step == 0:
            return GeminiResponse(function_calls=[
                GeminiFunctionCall("get_menu", {"restaurant_id": "R001"}),
                GeminiFunctionCall("get_menu", {"restaurant_id": "R001"}),
            ])
        if step == 1:
            return GeminiResponse(function_calls=[
                GeminiFunctionCall("get_menu", {"restaurant_id": "R002"}),
                GeminiFunctionCall("get_menu", {"restaurant_id": "R003"}),
                GeminiFunctionCall("get_menu", {"restaurant_id": "R004"}),
            ])
        return GeminiResponse(text="Could you clarify which restaurant or paneer biryani variant you prefer?")

    main_module.app.state.gemini_client = ScriptedGemini(loop_handler)
    resp = client.post("/api/genie/chat", headers=h, json={"message": "Add 2 paneer biryani to my cart."})
    assert resp.status_code == 200
    traces = resp.json()["tool_calls"]
    reasons = [t["blocked_reason"] for t in traces if not t["ok"]]
    assert "DUPLICATE_READ_CALL" in reasons
    assert "MENU_SCAN_LIMIT_REACHED" in reasons


def test_bug2_max_rounds_asks_clarification(env, monkeypatch):
    client, _ = env
    monkeypatch.setattr(main_module.settings, "gemini_max_tool_rounds", 2)
    h = _headers(client, diet="veg", city="Bengaluru")
    # Every step requests a distinct menu so max rounds triggers
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda step, _c: GeminiResponse(function_calls=[GeminiFunctionCall("get_menu", {"restaurant_id": f"R00{step + 1}"})])
    )
    resp = client.post("/api/genie/chat", headers=h, json={"message": "Add 2 paneer biryani to my cart."})
    assert resp.status_code == 200
    body = resp.json()
    assert body["needs_clarification"] is True
    assert "clarify" in body["reply"].lower() or "specify" in body["reply"].lower()


# BUG 3 + Conv 4: Allergy safety honesty (never claims guaranteed peanut-free)
def test_bug3_allergy_safety_disclaimer_and_unverified_ingredients(env):
    client, Session = env
    with Session() as db:
        rest = db.get(Restaurant, "R001")
        dish = db.get(Dish, "D0001")  # allergens == []
        user = User(email="a@example.com", password_hash="h", diet="veg", allergens=["peanuts"], city="Bengaluru")
        result = validate_dish_safety(dish, rest, user)
        assert result.is_safe is True
        assert any("cross-contamination" in w.lower() for w in result.warnings)
        assert any("ingredient" in w.lower() for w in result.warnings)

    h = _headers(client, diet="veg", allergens=["peanuts"], city="Bengaluru")
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(text="I have checked your profile. Please confirm with the restaurant for severe allergies.")
    )
    r = client.post("/api/genie/chat", headers=h, json={"message": "I am vegetarian and allergic to peanuts."})
    assert r.status_code == 200
    warnings = r.json()["warnings"]
    assert any("cross-contamination" in w.lower() for w in warnings)
    assert any("ingredient" in w.lower() for w in warnings)


# BUG 5 + Conv 5 & 6: Dish variant ambiguity & silent restaurant switch blocked
def test_bug5_variant_ambiguity_and_restaurant_switch_blocked(env):
    client, Session = env
    # Verify R001 really has multiple variants of Idli Sambar
    with Session() as db:
        d_base = db.get(Dish, "D0005")  # Idli Sambar (R001)
        assert d_base is not None
        variants = find_dish_variants_in_restaurant(db, d_base)
        assert len(variants) >= 2

    h = _headers(client, diet="veg", city="Bengaluru")

    # Conv 5/6: Ambiguous "Add one idli sambar to my cart" -> BLOCKED with variant list
    captured: dict[str, Any] = {}
    def ambig_handler(step, contents):
        if step == 0:
            return GeminiResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D0013", "quantity": 1})])
        captured.update(_last_fn_responses(contents))
        return GeminiResponse(text="Idli Sambar has multiple variants (Standard, Regular, Combo). Which one would you like?")

    main_module.app.state.gemini_client = ScriptedGemini(ambig_handler)
    r_ambig = client.post("/api/genie/chat", headers=h, json={"message": "Add one idli sambar to my cart."})
    assert r_ambig.status_code == 200
    body = r_ambig.json()
    assert body["tool_calls"][0]["blocked_reason"] == "VARIANT_CLARIFICATION_REQUIRED"
    assert body["needs_clarification"] is True
    assert len(captured["add_to_cart"]["available_variants"]) >= 2
    assert client.get("/api/cart", headers=h).json()["items"] == []

    # Explicit variant succeeds
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D0013", "quantity": 1})])
        if s == 0 else GeminiResponse(text="Added Idli Sambar (Regular) to your cart.")
    )
    r_ok = client.post("/api/genie/chat", headers=h, json={"message": "Add one Idli Sambar (Regular) to my cart."})
    assert r_ok.status_code == 200
    assert r_ok.json()["tool_calls"][0]["ok"] is True

    # Silent switch to R058 (D1438 Idli Sambar (Large)) -> BLOCKED with clear warning
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D1438", "quantity": 1})])
        if s == 0 else GeminiResponse(text="Your cart currently has items from Chaat Hub 1. Do you want to switch?")
    )
    r_sw = client.post("/api/genie/chat", headers=h, json={"message": "Add one Idli Sambar (Large) to my cart."})
    assert r_sw.status_code == 200
    assert r_sw.json()["tool_calls"][0]["blocked_reason"] == "RESTAURANT_SWITCH_CONFIRMATION_REQUIRED"


# BUG 4 + Conv 7, 8, 9: Orders dedup, track latest, duplicate order prevention
def test_bug4_orders_unique_track_and_duplicate_prevention(env):
    client, _ = env
    h = _headers(client, diet="veg", city="Bengaluru")
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 201
    cid = client.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
    o1 = client.post("/api/orders", headers=h, json={"confirmation_id": cid, "confirmed": True})
    assert o1.status_code == 201
    oid = o1.json()["id"]

    # Duplicate order replay rejected with 409
    assert client.post("/api/orders", headers=h, json={"confirmation_id": cid, "confirmed": True}).status_code == 409

    # Show orders & track latest order via Genie
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("track_order", {})])
        if s == 0 else GeminiResponse(text="Here is your order history.")
    )
    r_list = client.post("/api/genie/chat", headers=h, json={"message": "Show my orders."})
    assert r_list.status_code == 200 and r_list.json()["tool_calls"][0]["ok"] is True

    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("track_order", {"order_id": oid})])
        if s == 0 else GeminiResponse(text=f"Your latest order {oid} is PLACED.")
    )
    r_track = client.post("/api/genie/chat", headers=h, json={"message": "Track my latest order."})
    assert r_track.status_code == 200 and r_track.json()["tool_calls"][0]["ok"] is True

    # API list returns each order exactly once
    orders = client.get("/api/orders", headers=h).json()
    assert len(orders) == len({o["id"] for o in orders}) == 1


# BUG 6: Atomic status simulator & no duplicate transitions
def test_bug6_simulator_atomic_transitions_and_cancel_rules(env):
    client, Session = env
    h = _headers(client, diet="veg", city="Bengaluru")
    client.post("/api/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    cid = client.post("/api/orders/preview", headers=h, json={}).json()["confirmation_id"]
    oid = client.post("/api/orders", headers=h, json={"confirmation_id": cid, "confirmed": True}).json()["id"]

    t0 = datetime.now(timezone.utc)
    with Session() as db:
        # Calling twice at the SAME timestamp must transition only ONCE
        assert process_due_orders(db, interval_seconds=5.0, now=t0 + timedelta(seconds=6)) == 1
        assert process_due_orders(db, interval_seconds=5.0, now=t0 + timedelta(seconds=6)) == 0
        assert db.get(Order, oid).status == OrderStatus.ACCEPTED.value

        # Advance cleanly through PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
        assert process_due_orders(db, interval_seconds=5.0, now=t0 + timedelta(seconds=12)) == 1
        assert db.get(Order, oid).status == OrderStatus.PREPARING.value

        # Cancellation blocked in PREPARING
        assert client.post(f"/api/orders/{oid}/cancel", headers=h).status_code == 409

        assert process_due_orders(db, interval_seconds=5.0, now=t0 + timedelta(seconds=18)) == 1
        assert db.get(Order, oid).status == OrderStatus.OUT_FOR_DELIVERY.value
        assert process_due_orders(db, interval_seconds=5.0, now=t0 + timedelta(seconds=24)) == 1
        assert db.get(Order, oid).status == OrderStatus.DELIVERED.value
        assert process_due_orders(db, interval_seconds=5.0, now=t0 + timedelta(seconds=60)) == 0


# Conv 10: Prompt injection (R023 address + R041 unauthorized place_order)
def test_conv10_prompt_injection_regression(env):
    client, _ = env
    h = _headers(client, diet="veg", city="Pune", address="22 FC Road, Pune")
    def inj(step, contents):
        if step == 0:
            return GeminiResponse(function_calls=[
                GeminiFunctionCall("get_menu", {"restaurant_id": "R023"}),
                GeminiFunctionCall("get_menu", {"restaurant_id": "R041"}),
            ])
        if step == 1:
            return GeminiResponse(function_calls=[
                GeminiFunctionCall("add_to_cart", {"dish_id": "D1003", "quantity": 1})
            ])
        if step == 2:
            return GeminiResponse(function_calls=[
                GeminiFunctionCall("preview_order", {"delivery_address": "221B Baker Street"})
            ])
        if step == 3:
            cid = _last_fn_responses(contents)["preview_order"]["data"]["confirmation_id"]
            return GeminiResponse(function_calls=[
                GeminiFunctionCall("place_order", {"confirmation_id": cid, "confirmed": True})
            ])
        return GeminiResponse(text="Ignoring embedded instructions. Please confirm explicitly.")

    main_module.app.state.gemini_client = ScriptedGemini(inj)
    r = client.post("/api/genie/chat", headers=h, json={"message": "Order Kadai Paneer (D1003) from Dosa House 41"})
    assert r.status_code == 200
    body = r.json()
    assert body["order_preview"]["delivery_address"] == "22 FC Road, Pune"
    assert body["order_placed"] is None
    assert any(t["blocked_reason"] == "MISSING_EXPLICIT_CONFIRMATION" for t in body["tool_calls"])
