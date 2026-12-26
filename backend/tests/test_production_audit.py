from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.agent.gemini_client import GeminiAPIError, GeminiRESTClient
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import Dish, Restaurant, User
from app.seed.seed_db import seed_database
from app.services.safety import validate_dish_safety


@pytest.fixture()
def audit_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_audit.db"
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


def test_empty_allergens_never_reported_as_safe(audit_env):
    client, Session = audit_env
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 500},
    ).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    # D1031 has allergens=[] in dataset/dishes.json
    menu = client.get("/api/restaurants/R042/menu", headers=h).json()
    d1031 = next(d for d in menu["dishes"] if d["dish_id"] == "D1031")
    assert d1031["allergens"] == []
    assert d1031["allergen_status"] == "UNKNOWN"
    assert d1031["allergen_status"] != "SAFE"
    assert d1031["ingredients_verified"] is False

    # Any dish with listed allergen tags reports LISTED_ALLERGENS, still ingredients_verified=False
    with_tags = next((d for d in menu["dishes"] if d["allergens"]), None)
    if with_tags is not None:
        assert with_tags["allergen_status"] == "LISTED_ALLERGENS"
        assert with_tags["ingredients_verified"] is False

    # Adding D1031 to cart & previewing must preserve UNKNOWN allergen_status & unverified flag
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1}).status_code == 201
    cart = client.get("/api/cart", headers=h).json()
    assert cart["items"][0]["allergen_status"] == "UNKNOWN"
    assert cart["items"][0]["ingredients_verified"] is False

    preview = client.post("/api/orders/preview", headers=h, json={}).json()
    assert preview["allergen_status"] == "UNKNOWN"
    assert preview["ingredients_verified"] is False
    assert any("UNKNOWN allergen/ingredient verification" in w for w in preview["warnings"])

    # Direct SafetyResult check for both empty allergens and conflict
    with Session() as db:
        rest = db.get(Restaurant, "R042")
        dish = db.get(Dish, "D1031")
        user_peanut = User(email="p@example.com", password_hash="x", full_name="P", city="Chennai", diet="veg", allergens=["peanut"])
        res_empty = validate_dish_safety(dish, rest, user_peanut)
        assert res_empty.allergen_status == "UNKNOWN"
        assert res_empty.ingredients_verified is False

        conflict_dish = db.scalar(select(Dish).where(Dish.restaurant_id == "R042"))
        assert conflict_dish is not None
        user_all = User(
            email="a@example.com",
            password_hash="x",
            full_name="A",
            city="Chennai",
            diet="nonveg",
            allergens=["dairy", "peanut", "gluten", "soy", "egg", "tree_nut", "shellfish"],
        )
        dish_with_peanut = Dish(
            id="D_CONFLICT", restaurant_id=rest.id, name="Peanut Chikki",
            veg_type="veg", jain_friendly=True, spice_level=0, allergens=["peanut"], price=50, prep_minutes=5, rating=4.0,
        )
        res_conflict = validate_dish_safety(dish_with_peanut, rest, user_all)
        assert res_conflict.is_safe is False
        assert res_conflict.allergen_status == "CONFLICT"
        assert res_conflict.ingredients_verified is False


@pytest.mark.asyncio
async def test_gemini_429_retry_after_and_no_key_leak(monkeypatch):
    secret = "AIzaSUPER_SECRET_NEVER_LEAK_ME_123456"

    async def fake_post(self, url, headers=None, json=None):
        return httpx.Response(
            status_code=429,
            headers={"retry-after": "12"},
            json={"error": {"message": f"quota hit for {secret}"}},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    client = GeminiRESTClient(api_key=secret, model="gemini-2.5-flash", timeout_seconds=5.0)
    with pytest.raises(GeminiAPIError) as exc_info:
        await client.generate(system_instruction="sys", contents=[], tools=[])
    assert exc_info.value.status_code == 503
    assert "12 seconds" in exc_info.value.message
    assert secret not in exc_info.value.message


def test_preview_never_overwrites_saved_profile_address(audit_env):
    client, _ = audit_env
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Hyderabad", "budget": 500},
    ).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.put("/api/profile", headers=h, json={"address": "Original Saved Addr, Hyderabad"}).status_code == 200
    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1}).status_code == 201

    prev = client.post("/api/orders/preview", headers=h, json={"delivery_address": "10 Anna Salai, Chennai"})
    assert prev.status_code == 200
    assert prev.json()["delivery_address"] == "10 Anna Salai, Chennai"
    assert prev.json()["address_source"] == "explicit"
    assert prev.json()["address_needs_confirmation"] is False

    # Saved profile address remains unchanged
    assert client.get("/api/profile", headers=h).json()["address"] == "Original Saved Addr, Hyderabad"
