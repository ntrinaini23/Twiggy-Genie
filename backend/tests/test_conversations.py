"""Tests for DB-persisted Genie AI chat conversations & strict per-user isolation."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.agent.gemini_client import GeminiResponse
from app.agent.genie import clear_request_cache
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.seed.seed_db import seed_database


class EchoGemini:
    def __init__(self):
        self.calls: list[list[dict[str, Any]]] = []

    async def generate(self, *, system_instruction, contents, tools) -> GeminiResponse:
        self.calls.append(copy.deepcopy(contents))
        last = contents[-1]["parts"][0]["text"]
        return GeminiResponse(text=f"Echo: {last[:60]}")


@pytest.fixture()
def conv_env(tmp_path: Path, monkeypatch):
    clear_request_cache()
    db_file = tmp_path / "test_conversations.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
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
        yield client

    main_module.app.dependency_overrides.clear()
    for attr in ("db_session_factory", "gemini_client"):
        if hasattr(main_module.app.state, attr):
            delattr(main_module.app.state, attr)
    clear_request_cache()
    engine.dispose()


def _signup(client: TestClient, email: str) -> dict[str, str]:
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword1!",
            "full_name": "Chat User",
            "city": "Hyderabad",
            "diet": "veg",
        },
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_conversation_persistence_search_rename_delete_and_isolation(conv_env):
    client = conv_env
    gem = EchoGemini()
    main_module.app.state.gemini_client = gem

    ua = _signup(client, "alice@conv.example.com")
    ub = _signup(client, "bob@conv.example.com")

    # 1. Chat without conversation_id auto-creates one with smart title
    r1 = client.post("/api/genie/chat", headers=ua, json={"message": "Find chicken biryani in Hyderabad"})
    assert r1.status_code == 200
    c1_id = r1.json()["conversation_id"]
    assert c1_id

    convs = client.get("/api/genie/conversations", headers=ua).json()
    assert len(convs) == 1
    assert convs[0]["id"] == c1_id
    assert "chicken biryani" in convs[0]["title"].lower()
    assert convs[0]["message_count"] == 2

    # 2. Follow-up with empty history=[] restores DB history automatically
    r2 = client.post(
        "/api/genie/chat",
        headers=ua,
        json={"conversation_id": c1_id, "message": "Make it under 300"},
    )
    assert r2.status_code == 200
    assert len(gem.calls[-1]) >= 3  # prior user + assistant + new user

    # 3. New Chat creates separate isolated conversation (does not mix context)
    c2 = client.post("/api/genie/conversations", headers=ua, json={}).json()
    c2_id = c2["id"]
    assert c2_id != c1_id
    client.post(
        "/api/genie/chat",
        headers=ua,
        json={"conversation_id": c2_id, "message": "Show me Chinese restaurants in Chennai"},
    )
    assert len(gem.calls[-1]) == 1  # fresh context only!

    # 4. Search conversations matches title / message content
    found = client.get("/api/genie/conversations", headers=ua, params={"search": "chinese"}).json()
    assert len(found) == 1 and found[0]["id"] == c2_id

    # 5. Rename conversation
    ren = client.patch(
        f"/api/genie/conversations/{c1_id}",
        headers=ua,
        json={"title": "Chicken Biryani Order"},
    )
    assert ren.status_code == 200 and ren.json()["title"] == "Chicken Biryani Order"

    # 6. Strict per-user isolation: Bob cannot see/open/rename/delete/post to Alice's chats
    assert client.get("/api/genie/conversations", headers=ub).json() == []
    assert client.get(f"/api/genie/conversations/{c1_id}", headers=ub).status_code == 404
    assert client.patch(f"/api/genie/conversations/{c1_id}", headers=ub, json={"title": "Hack"}).status_code == 404
    assert client.delete(f"/api/genie/conversations/{c1_id}", headers=ub).status_code == 404
    assert client.post("/api/genie/chat", headers=ub, json={"conversation_id": c1_id, "message": "Hijack"}).status_code == 404

    # 7. Delete conversation removes it and its messages
    assert client.delete(f"/api/genie/conversations/{c2_id}", headers=ua).status_code == 200
    assert client.get(f"/api/genie/conversations/{c2_id}", headers=ua).status_code == 404
    assert len(client.get("/api/genie/conversations", headers=ua).json()) == 1
