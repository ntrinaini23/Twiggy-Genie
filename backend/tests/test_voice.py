from __future__ import annotations

import copy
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
from app.models import Order
from app.seed.seed_db import seed_database


class ScriptedGemini:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict[str, Any]] = []

    async def generate(self, *, system_instruction, contents, tools) -> GeminiResponse:
        step = len(self.calls)
        self.calls.append({"system": system_instruction, "contents": copy.deepcopy(contents), "tools": tools})
        return self.handler(step, contents)


@pytest.fixture()
def voice_env(tmp_path: Path, monkeypatch):
    clear_request_cache()
    db_file = tmp_path / "test_voice.db"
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


def _headers(client: TestClient, *, diet="veg", allergens=None, city="Bengaluru"):
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 1000},
    )
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    client.put(
        "/api/profile",
        headers=h,
        json={"address": "12 MG Road, Bengaluru", "lat": 12.9716, "lng": 77.5946},
    )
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


def test_voice_restaurant_search_and_prompt_marker(voice_env):
    client, _ = voice_env
    h = _headers(client)
    gem = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Bengaluru", "vegetarian": True})]
        )
        if s == 0
        else GeminiResponse(text="Found vegetarian restaurants in Bengaluru.")
    )
    main_module.app.state.gemini_client = gem
    r = client.post(
        "/api/genie/chat",
        headers=h,
        json={"message": "Find vegetarian restaurants in Bengaluru.", "input_mode": "voice", "language": "en-IN"},
    )
    assert r.status_code == 200
    assert r.json()["tool_calls"][0]["ok"] is True
    assert "[INPUT_MODE=voice, lang=en-IN]" in gem.calls[0]["contents"][-1]["parts"][0]["text"]


def test_voice_dish_search_add_cart_total_and_track(voice_env):
    client, _ = voice_env
    h = _headers(client, city="Mumbai")

    # 1. Dish search for paneer biryani via single search_restaurants call
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("search_restaurants", {"search": "paneer biryani", "vegetarian": True})]
        )
        if s == 0
        else GeminiResponse(text="Found restaurants serving Paneer Biryani.")
    )
    rs = client.post("/api/genie/chat", headers=h, json={"message": "Find paneer biryani", "input_mode": "voice"})
    assert rs.status_code == 200 and rs.json()["tool_calls"][0]["ok"] is True

    # 2. Add explicit variant (D0013 Idli Sambar Regular) + check cart total
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D0013", "quantity": 2})])
        if s == 0
        else (
            GeminiResponse(function_calls=[GeminiFunctionCall("view_cart", {})])
            if s == 1
            else GeminiResponse(text="Added 2 Idli Sambar Regular. Subtotal is 572 rupees.")
        )
    )
    ra = client.post(
        "/api/genie/chat",
        headers=h,
        json={"message": "Add 2 Idli Sambar (Regular) and tell me my cart total", "input_mode": "voice"},
    )
    assert ra.status_code == 200
    assert [t["name"] for t in ra.json()["tool_calls"]] == ["add_to_cart", "view_cart"]
    assert all(t["ok"] for t in ra.json()["tool_calls"])
    assert client.get("/api/cart", headers=h).json()["subtotal"] == 572

    # 3. Voice order tracking
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("track_order", {})])
        if s == 0
        else GeminiResponse(text="You have no placed orders yet.")
    )
    rt = client.post("/api/genie/chat", headers=h, json={"message": "Track my order", "input_mode": "voice"})
    assert rt.status_code == 200 and rt.json()["tool_calls"][0]["ok"] is True


def test_telugu_english_mixed_voice_query(voice_env):
    client, _ = voice_env
    h = _headers(client, city="Hyderabad")
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[GeminiFunctionCall("search_restaurants", {"city": "Bengaluru", "vegetarian": True})]
        )
        if s == 0
        else GeminiResponse(text="Bengaluru lo open vegetarian restaurants ikkada unnayi.")
    )
    r = client.post(
        "/api/genie/chat",
        headers=h,
        json={
            "message": "Bengaluru lo vegetarian restaurants chupinchu",
            "input_mode": "voice",
            "language": "te-IN",
        },
    )
    assert r.status_code == 200
    assert r.json()["tool_calls"][0]["arguments"]["city"] == "Bengaluru"
    assert r.json()["tool_calls"][0]["ok"] is True


def test_voice_confirmation_safety_never_auto_places_order(voice_env):
    client, Session = voice_env
    h = _headers(client)
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D0013", "quantity": 1}).status_code == 201

    def rogue_place(step, contents):
        if step == 0:
            return GeminiResponse(function_calls=[GeminiFunctionCall("preview_order", {})])
        if step == 1:
            cid = _last_fn(contents)["preview_order"]["data"]["confirmation_id"]
            return GeminiResponse(
                function_calls=[GeminiFunctionCall("place_order", {"confirmation_id": cid, "confirmed": True})]
            )
        return GeminiResponse(text="Please tap the Confirm button on screen to place this order.")

    main_module.app.state.gemini_client = ScriptedGemini(rogue_place)
    # Spoken "yes" WITHOUT confirm_order=True MUST NEVER place an order
    r = client.post(
        "/api/genie/chat",
        headers=h,
        json={"message": "yes", "input_mode": "voice", "confirm_order": False},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["order_placed"] is None
    assert body["requires_confirmation"] is True
    assert any(t["blocked_reason"] == "MISSING_EXPLICIT_CONFIRMATION" for t in body["tool_calls"])
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 0


def test_voice_allergy_and_ambiguous_variant_safety(voice_env):
    client, _ = voice_env
    h = _headers(client, diet="veg", allergens=["peanuts"])

    # Allergy disclaimer must always be returned for peanut-allergic voice query
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(text="Ingredients are unverified; please confirm with the restaurant.")
    )
    ra = client.post(
        "/api/genie/chat",
        headers=h,
        json={"message": "I am vegetarian and allergic to peanuts, suggest safe dishes", "input_mode": "voice"},
    )
    assert ra.status_code == 200
    assert any("cross-contamination" in w.lower() for w in ra.json()["warnings"])

    # Ambiguous "I want idli sambar" must NOT silently add a variant
    main_module.app.state.gemini_client = ScriptedGemini(
        lambda s, _c: GeminiResponse(function_calls=[GeminiFunctionCall("add_to_cart", {"dish_id": "D0013", "quantity": 1})])
        if s == 0
        else GeminiResponse(text="Idli Sambar has multiple sizes. Which variant would you like?")
    )
    rv = client.post(
        "/api/genie/chat",
        headers=h,
        json={"message": "I want idli sambar", "input_mode": "voice"},
    )
    assert rv.status_code == 200
    assert rv.json()["tool_calls"][0]["blocked_reason"] == "VARIANT_CLARIFICATION_REQUIRED"
    assert rv.json()["needs_clarification"] is True


def test_empty_voice_transcript_rejected_and_text_chat_still_works(voice_env):
    client, _ = voice_env
    h = _headers(client)
    assert client.post("/api/genie/chat", headers=h, json={"message": "", "input_mode": "voice"}).status_code == 422

    # Default text chat (without input_mode) continues to work identically
    gem = ScriptedGemini(lambda s, _c: GeminiResponse(text="Hello! How can I help?"))
    main_module.app.state.gemini_client = gem
    rt = client.post("/api/genie/chat", headers=h, json={"message": "hi"})
    assert rt.status_code == 200
    assert "INPUT_MODE=voice" not in gem.calls[0]["contents"][-1]["parts"][0]["text"]
