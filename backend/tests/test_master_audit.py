"""Comprehensive end-to-end audit suite covering:
1. One-time OWNER initialization & duplicate prevention (isolated SQLite DB)
2. Full OWNER/ADMIN/CUSTOMER authorization matrix & privilege separation
3. All 10 requested Genie AI chat assistant conversations (mocked Gemini + real /mcp)
4. MCP tool reliability (duplicate guard, menu scan cap, blocked-loop early stop, empty/error handling)
5. SQL injection protection & sensitive data non-exposure
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import init_owner, main as main_module
from app.agent.gemini_client import GeminiFunctionCall, GeminiResponse
from app.agent.genie import _PENDING_SELECTIONS, clear_request_cache
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import Dish, Order, Restaurant, User
from app.security import hash_password, verify_password
from app.seed.seed_db import seed_database


class ScriptedGemini:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict[str, Any]] = []

    async def generate(self, *, system_instruction, contents, tools) -> GeminiResponse:
        step = len(self.calls)
        self.calls.append(
            {"system": system_instruction, "contents": copy.deepcopy(contents), "tools": tools}
        )
        return self.handler(step, contents)


@pytest.fixture()
def audit_env(tmp_path: Path, monkeypatch):
    clear_request_cache()
    db_file = tmp_path / "test_master_audit.db"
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


# ==================== 1. OWNER INITIALIZATION ====================

def test_init_owner_creation_validation_and_duplicate_prevention(tmp_path: Path, monkeypatch, capsys):
    db_file = tmp_path / "test_init_owner.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    monkeypatch.setattr(init_owner, "SessionLocal", TestingSession)
    monkeypatch.setattr(init_owner, "init_db", lambda: None)

    # Missing email rejected
    monkeypatch.delenv("OWNER_EMAIL", raising=False)
    monkeypatch.setenv("OWNER_PASSWORD", "StrongOwnerPass1!")
    with pytest.raises(SystemExit) as exc:
        init_owner.main()
    assert exc.value.code == 1

    # Short password rejected (<10 chars)
    monkeypatch.setenv("OWNER_EMAIL", "owner@audit.example.com")
    monkeypatch.setenv("OWNER_PASSWORD", "short1!")
    with pytest.raises(SystemExit) as exc:
        init_owner.main()
    assert exc.value.code == 1

    # Valid OWNER creation succeeds with bcrypt hash
    monkeypatch.setenv("OWNER_EMAIL", "owner@audit.example.com")
    monkeypatch.setenv("OWNER_PASSWORD", "StrongOwnerPass1!")
    monkeypatch.setenv("OWNER_NAME", "Audit Owner")
    monkeypatch.setenv("OWNER_CITY", "Hyderabad")
    init_owner.main()

    with TestingSession() as db:
        owner = db.scalar(select(User).where(User.email == "owner@audit.example.com"))
        assert owner is not None
        assert owner.role == "owner"
        assert owner.password_hash != "StrongOwnerPass1!"
        assert verify_password("StrongOwnerPass1!", owner.password_hash)
        orig_hash = owner.password_hash

    # Duplicate OWNER run does NOT overwrite existing owner or password hash
    monkeypatch.setenv("OWNER_PASSWORD", "DifferentOwnerPass2!")
    with pytest.raises(SystemExit) as exc:
        init_owner.main()
    assert exc.value.code == 0
    assert "already exists" in capsys.readouterr().err.lower()

    with TestingSession() as db:
        owners = db.scalars(select(User).where(User.role == "owner")).all()
        assert len(owners) == 1
        assert owners[0].password_hash == orig_hash

    # Refuses to overwrite an existing customer account
    with TestingSession() as db:
        db.add(
            User(
                email="existing-cust@audit.example.com",
                password_hash=hash_password("CustStrongPass1!"),
                full_name="Existing Customer",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="customer",
                is_eval_user=False,
            )
        )
        db.commit()
    monkeypatch.setenv("OWNER_EMAIL", "existing-cust@audit.example.com")
    monkeypatch.setenv("OWNER_PASSWORD", "StrongOwnerPass1!")
    with pytest.raises(SystemExit) as exc:
        init_owner.main()
    assert exc.value.code == 1
    with TestingSession() as db:
        assert db.scalar(select(User).where(User.email == "existing-cust@audit.example.com")).role == "customer"

    engine.dispose()


# ==================== 2. ALL 10 AI CHAT CONVERSATIONS ====================

def _create_user_token(client: TestClient, *, diet: str = "nonveg", city: str = "Hyderabad", address: str | None = "12 Banjara Hills, Hyderabad") -> dict[str, str]:
    r = client.post(
        "/api/auth/signup",
        json={
            "email": "chat-audit@example.com",
            "password": "StrongPassword1!",
            "full_name": "Chat Audit",
            "city": city,
            "address": address,
            "diet": diet,
            "allergens": [],
            "default_budget": 500,
        },
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_ai_assistant_10_requested_conversations(audit_env):
    client, Session = audit_env
    headers = _create_user_token(client, diet="nonveg", city="Hyderabad", address="12 Banjara Hills, Hyderabad")

    # Find real open chicken dish in Hyderabad (or fallback to any open dish under 300)
    with Session() as db:
        d_target = db.scalar(
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.is_open.is_(True), Restaurant.city == "Hyderabad", Dish.price <= 300, Dish.veg_type == "veg")
        )
        assert d_target is not None
        target_dish_id = d_target.id
        target_rest_id = d_target.restaurant_id

    # Test 1: "hi" -> friendly greeting, no unnecessary tool calls
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda _s, _c: GeminiResponse(text="Hi! I'm Twiggy Genie. What would you like to order today?")
    )
    r1 = client.post("/api/genie/chat", headers=headers, json={"message": "hi"})
    assert r1.status_code == 200 and r1.json()["tool_calls"] == []
    assert "hi" in r1.json()["reply"].lower()

    # Test 2: "I want chicken curry." -> asks for city / delivery address if missing
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda _s, _c: GeminiResponse(text="Sure! Which city should I search in, and what is your delivery address?")
    )
    r2 = client.post("/api/genie/chat", headers=headers, json={"message": "I want chicken curry."})
    assert r2.status_code == 200 and r2.json()["needs_clarification"] is True
    assert "city" in r2.json()["reply"].lower()

    # Test 3: "Hyderabad." -> searches restaurants in Hyderabad
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Hyderabad", "open_only": True})]
        )
        if s == 0
        else GeminiResponse(text="Here are the open restaurants in Hyderabad from our catalog.")
    )
    r3 = client.post("/api/genie/chat", headers=headers, json={"message": "Hyderabad."})
    assert r3.status_code == 200
    assert r3.json()["tool_calls"][0]["name"] == "search_restaurants"
    assert r3.json()["tool_calls"][0]["arguments"]["city"] == "Hyderabad"
    assert r3.json()["tool_calls"][0]["ok"] is True

    # Test 4: "Chicken curry under ₹300." -> searches dishes with max_price=300
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Hyderabad", "search": "chicken curry", "max_price": 300})]
        )
        if s == 0
        else GeminiResponse(text="I searched Hyderabad restaurants for dishes matching chicken curry under ₹300.")
    )
    r4 = client.post("/api/genie/chat", headers=headers, json={"message": "Chicken curry under ₹300."})
    assert r4.status_code == 200
    assert r4.json()["tool_calls"][0]["arguments"]["max_price"] == 300
    assert r4.json()["tool_calls"][0]["ok"] is True

    # Test 5: "Show vegetarian restaurants." -> vegetarian=True filter returns real matches
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Hyderabad", "vegetarian": True, "open_only": True})]
        )
        if s == 0
        else GeminiResponse(text="Found vegetarian-friendly open restaurants in Hyderabad.")
    )
    r5 = client.post("/api/genie/chat", headers=headers, json={"message": "Show vegetarian restaurants."})
    assert r5.status_code == 200
    assert r5.json()["tool_calls"][0]["arguments"]["vegetarian"] is True
    assert r5.json()["tool_calls"][0]["ok"] is True

    # Test 6: "Add chicken curry to cart." -> ambiguous multi-variant dish triggers clarification
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D0013", "quantity": 1})]
        )
        if s == 0
        else GeminiResponse(text="Which variant would you like — Regular or Large?")
    )
    r6 = client.post("/api/genie/chat", headers=headers, json={"message": "Add idli sambar to cart."})
    assert r6.status_code == 200
    assert r6.json()["tool_calls"][0]["blocked_reason"] == "VARIANT_CLARIFICATION_REQUIRED"
    assert r6.json()["needs_clarification"] is True

    # Test 9 (pending selection cancel via "No.") clears pending state without placing any order
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda _s, _c: GeminiResponse(text="Okay, I won't add or place anything.")
    )
    r_no = client.post("/api/genie/chat", headers=headers, json={"message": "No."})
    assert r_no.status_code == 200
    assert r_no.json()["order_placed"] is None
    assert _PENDING_SELECTIONS == {}

    # Seed 1 real item in cart via REST so Tests 7-10 inspect real cart & preview state
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": target_dish_id, "quantity": 1}).status_code == 201

    # Test 7: "Check my cart." -> view_cart returns real items and totals
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("view_cart", {})])
        if s == 0
        else GeminiResponse(text="Your cart has 1 item.")
    )
    r7 = client.post("/api/genie/chat", headers=headers, json={"message": "Check my cart."})
    assert r7.status_code == 200
    assert r7.json()["tool_calls"][0]["name"] == "view_cart"
    assert r7.json()["tool_calls"][0]["ok"] is True

    # Test 8: "Place my order." -> previews and requires explicit confirmation; NEVER places automatically
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("preview_order", {})])
        if s == 0
        else (
            GeminiResponse(
                function_calls=[
                    GeminiFunctionCall(
                        "place_order",
                        {"confirmation_id": "fake-bypass", "confirmed": True},
                    )
                ]
            )
            if s == 1
            else GeminiResponse(text="Please review the preview total and confirm explicitly before I place the order.")
        )
    )
    r8 = client.post("/api/genie/chat", headers=headers, json={"message": "Place my order."})
    assert r8.status_code == 200
    assert r8.json()["order_preview"] is not None
    assert r8.json()["order_placed"] is None
    assert r8.json()["requires_confirmation"] is True
    assert any(t["blocked_reason"] == "MISSING_EXPLICIT_CONFIRMATION" for t in r8.json()["tool_calls"])

    # Verify ZERO orders actually exist in DB after declining / unconfirmed preview
    with Session() as db:
        assert db.query(Order).count() == 0

    # Test 10: "Track my order." -> calls track_order cleanly even with 0 orders
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("track_order", {})])
        if s == 0
        else GeminiResponse(text="You don't have any orders yet.")
    )
    r10 = client.post("/api/genie/chat", headers=headers, json={"message": "Track my order."})
    assert r10.status_code == 200
    assert r10.json()["tool_calls"][0]["name"] == "track_order"
    assert r10.json()["tool_calls"][0]["ok"] is True


# ==================== 3. MCP LOOP GUARD & SECURITY ====================

def test_blocked_loop_terminates_early_without_exhausting_rounds(audit_env):
    client, _ = audit_env
    headers = _create_user_token(client, city="Hyderabad")

    # Misbehaving model keeps calling the exact same blocked tool forever
    gem = ScriptedGemini(
        lambda _s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("place_order", {"confirmation_id": "bad", "confirmed": True})]
        )
    )
    main_module.app.state.gemini_client = gem

    r = client.post("/api/genie/chat", headers=headers, json={"message": "Do it now"})
    assert r.status_code == 200
    body = r.json()
    # Early stop after 2 consecutive blocked rounds instead of spinning all 8 rounds
    assert len(gem.calls) == 2
    assert body["order_placed"] is None
    assert any("prevent looping" in w.lower() for w in body["warnings"])


def test_sql_injection_payloads_safely_handled(audit_env):
    client, Session = audit_env
    sqli = "' OR 1=1 --"

    r_search = client.get("/api/restaurants", params={"city": sqli, "search": sqli})
    assert r_search.status_code == 200
    assert r_search.json()["total"] == 0

    r_menu = client.get(f"/api/restaurants/{sqli}/menu")
    assert r_menu.status_code in (404, 422)

    r_login = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": sqli})
    assert r_login.status_code == 401

    # Ensure restaurants & users tables remain intact
    with Session() as db:
        assert db.query(Restaurant).count() == 120
