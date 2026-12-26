from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.agent.gemini_client import GeminiFunctionCall, GeminiResponse
from app.agent.genie import clear_request_cache
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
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
def reg_env(tmp_path: Path, monkeypatch):
    clear_request_cache()
    db_file = tmp_path / "test_live_bug_reg.db"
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


@pytest.mark.parametrize("bad_token", ["", "   ", "string", "NULL", "none", "undefined", "n/a", "123", "x", "bad!"])
def test_invalid_allergen_identifiers_rejected(reg_env, bad_token):
    client, _ = reg_env

    # Signup rejects placeholder / garbage allergen token
    r_sig = client.post(
        "/api/auth/signup",
        json={
            "email": "valid@example.com",
            "password": "StrongPassword1!",
            "full_name": "Valid User",
            "city": "Hyderabad",
            "diet": "veg",
            "allergens": ["peanut", bad_token],
        },
    )
    assert r_sig.status_code == 422

    # Eval token rejects placeholder / garbage allergen token
    r_ev = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [bad_token], "city": "Hyderabad", "budget": 500},
    )
    assert r_ev.status_code == 422

    # Profile update rejects placeholder / garbage allergen token
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Hyderabad", "budget": 500},
    ).json()["token"]
    r_upd = client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {tok}"},
        json={"allergens": ["dairy", bad_token]},
    )
    assert r_upd.status_code == 422


def test_valid_allergen_restrictions_accepted_and_enforced(reg_env):
    client, _ = reg_env
    tok = client.post(
        "/api/eval/token",
        json={"diet": "nonveg", "allergens": ["peanuts", "sesame"], "city": "Chennai", "budget": 500},
    ).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    # Both canonical alias ("peanuts") and rare real allergen ("sesame") are stored
    prof = client.get("/api/profile", headers=h).json()
    assert prof["allergens"] == ["peanuts", "sesame"]

    # Untracked real allergen "sesame" causes conservative blocking (not assumed safe)
    r_add = client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1})
    assert r_add.status_code == 400
    assert "sesame" in str(r_add.json()["detail"]).lower()


def test_empty_chinese_restaurant_search_in_hyderabad_reports_accurately(reg_env):
    client, _ = reg_env
    r = client.get("/api/restaurants", params={"city": "Hyderabad", "cuisine": "Chinese"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 0
    assert body["restaurants"] == []
    note = body["note"] or ""
    assert "Chinese" in note and "Hyderabad" in note
    assert "Available cuisines in Hyderabad:" in note
    assert "Biryani" in note and "Seafood" in note and "Healthy" in note and "South Indian" in note
    assert "Cities with 'Chinese' restaurants:" in note
    assert "Bengaluru" in note and "Pune" in note and "Chennai" in note


def test_restaurant_category_filtering_matches_actual_dataset(reg_env):
    client, _ = reg_env

    # Chinese exists in 5 cities (15 total, 14 open)
    all_cn = client.get("/api/restaurants", params={"cuisine": "Chinese", "limit": 50}).json()
    open_cn = client.get("/api/restaurants", params={"cuisine": "Chinese", "open_only": True, "limit": 50}).json()
    assert all_cn["total"] == 15
    assert open_cn["total"] == 14
    assert all(r["city"].lower() != "hyderabad" for r in all_cn["restaurants"])

    # Dataset fidelity: R040 Sweet Express 40 is tagged Seafood, R070 Biryani Hub 70 is tagged Healthy
    seafood_ids = {r["id"] for r in client.get("/api/restaurants", params={"city": "Hyderabad", "cuisine": "Seafood"}).json()["restaurants"]}
    healthy_ids = {r["id"] for r in client.get("/api/restaurants", params={"city": "Hyderabad", "cuisine": "Healthy"}).json()["restaurants"]}
    assert "R040" in seafood_ids
    assert "R070" in healthy_ids


def test_voice_restaurant_search_city_extraction_and_diet_enforcement(reg_env):
    client, _ = reg_env
    tok = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["peanut"], "city": "Hyderabad", "budget": 500},
    ).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    # Even if Gemini tries to pass stale profile city Hyderabad, backend overrides with Chennai!
    gem = ScriptedGemini(
        lambda s, _c: GeminiResponse(
            function_calls=[
                GeminiFunctionCall("search_restaurants", {"city": "Hyderabad", "cuisine": "Chinese"})
            ]
        )
        if s == 0
        else GeminiResponse(text="Found 1 Chinese restaurant in Chennai: Urban Point 120 (R120).")
    )
    main_module.app.state.gemini_client = gem

    r = client.post(
        "/api/genie/chat",
        headers=h,
        json={
            "message": "Show me Chinese restaurants in Chennai",
            "input_mode": "voice",
            "language": "en-IN",
        },
    )
    assert r.status_code == 200
    body = r.json()
    # Verified city extraction corrected MCP tool arg from Hyderabad -> Chennai
    assert body["tool_calls"][0]["arguments"]["city"] == "Chennai"
    assert body["tool_calls"][0]["ok"] is True
    assert "[INPUT_MODE=voice, lang=en-IN]" in gem.calls[0]["contents"][0]["parts"][0]["text"]
    assert "[LATEST_EXPLICIT_LOCATION=Chennai]" in gem.calls[0]["contents"][0]["parts"][0]["text"]
    # Allergy disclaimer preserved
    assert any("cross-contamination" in w.lower() for w in body["warnings"])


def test_unknown_allergen_compatibility_never_marked_safe(reg_env):
    client, _ = reg_env
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["dairy"], "city": "Chennai", "budget": 500},
    ).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    menu = client.get("/api/restaurants/R042/menu", headers=h).json()
    d1031 = next(d for d in menu["dishes"] if d["dish_id"] == "D1031")
    assert d1031["allergen_status"] == "UNKNOWN"
    assert d1031["ingredients_verified"] is False

    assert client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1}).status_code == 201
    prev = client.post("/api/orders/preview", headers=h, json={}).json()
    assert prev["allergen_status"] == "UNKNOWN"
    assert prev["ingredients_verified"] is False
    assert any("UNKNOWN allergen/ingredient verification" in w for w in prev["warnings"])


def test_profile_restriction_update_unblocks_safe_and_blocks_unsafe(reg_env):
    client, _ = reg_env
    tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 500},
    ).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    # Safe untagged veg dish D1031 adds cleanly (allergen_status remains UNKNOWN)
    r_safe = client.post("/api/cart/items", headers=h, json={"dish_id": "D1031", "quantity": 1})
    assert r_safe.status_code == 201
    assert r_safe.json()["items"][0]["allergen_status"] == "UNKNOWN"

    # Update profile to add 'dairy' -> persists to DB
    r_upd = client.put("/api/profile", headers=h, json={"allergens": ["peanut", "dairy"]})
    assert r_upd.status_code == 200
    assert client.get("/api/profile", headers=h).json()["allergens"] == ["peanut", "dairy"]

    # Genuinely unsafe dish containing dairy (find any open veg dairy dish in the dataset)
    from sqlalchemy import select
    from app.models import Dish, Restaurant

    _, Session = reg_env
    with Session() as db:
        dairy_dish_row = next(
            d
            for d in db.scalars(
                select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True), Dish.veg_type == "veg")
            ).all()
            if isinstance(d.allergens, list) and "dairy" in d.allergens
        )
    # Remove safe item before testing unsafe dairy dish from another restaurant
    item_id = r_safe.json()["items"][0]["id"]
    assert client.delete(f"/api/cart/items/{item_id}", headers=h).status_code == 200
    r_bad = client.post("/api/cart/items", headers=h, json={"dish_id": dairy_dish_row.id, "quantity": 1})
    assert r_bad.status_code == 400
    assert "dairy" in str(r_bad.json()["detail"]).lower()


def test_masala_dosa_d0250_allowed_without_string_placeholder_and_warns_unknown(reg_env):
    """Profile with the 7 real allergens (without Swagger 'string') can add D0250 with UNKNOWN warning."""
    client, _ = reg_env
    tok = client.post(
        "/api/eval/token",
        json={
            "diet": "nonveg",
            "allergens": ["dairy", "gluten", "soy", "tree_nut", "egg", "shellfish", "peanut"],
            "city": "Hyderabad",
            "budget": 500,
        },
    ).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    r_add = client.post("/api/cart/items", headers=h, json={"dish_id": "D0250", "quantity": 1})
    assert r_add.status_code == 201
    cart = r_add.json()
    assert cart["items"][0]["dish_id"] == "D0250"
    assert cart["items"][0]["allergen_status"] == "UNKNOWN"
    assert cart["items"][0]["ingredients_verified"] is False

    prev = client.post("/api/orders/preview", headers=h, json={}).json()
    assert prev["allergen_status"] == "UNKNOWN"
    assert prev["ingredients_verified"] is False
    assert any("UNKNOWN allergen/ingredient verification" in w for w in prev["warnings"])


def test_swagger_placeholder_fields_and_fake_coords_rejected(reg_env):
    client, _ = reg_env
    # Reject placeholder city / address / fake (-90, -180) coordinates / unpaired coords
    for payload in [
        {"city": "string"},
        {"address": "string"},
        {"city": "null"},
        {"lat": -90.0, "lng": -180.0},
        {"lat": 17.4},
    ]:
        r_sig = client.post(
            "/api/auth/signup",
            json={
                "email": "placeholder@example.com",
                "password": "StrongPassword1!",
                "full_name": "Test User",
                "city": payload.get("city", "Hyderabad"),
                **{k: v for k, v in payload.items() if k != "city"},
            },
        )
        assert r_sig.status_code == 422, f"Expected 422 for {payload}, got {r_sig.status_code}"

    # Verify OpenAPI schema examples do NOT ship 'string' placeholders
    openapi = client.get("/openapi.json").json()
    schemas = openapi["components"]["schemas"]
    for name in ("SignupRequest", "ProfileUpdateRequest", "EvalTokenRequest"):
        examples = schemas[name].get("examples") or []
        assert examples, f"Missing realistic example for {name}"
        assert examples[0]["allergens"] == []
        assert examples[0]["city"] != "string"


def test_empty_allergens_allowed_and_saved_as_empty_list(reg_env):
    client, _ = reg_env
    r = client.post(
        "/api/auth/signup",
        json={
            "email": "noallergen@example.com",
            "password": "StrongPassword1!",
            "full_name": "No Allergen",
            "city": "Hyderabad",
            "diet": "veg",
        },
    )
    assert r.status_code == 201
    assert r.json()["user"]["allergens"] == []
    tok = r.json()["access_token"]
    r_add = client.post(
        "/api/cart/items",
        headers={"Authorization": f"Bearer {tok}"},
        json={"dish_id": "D0250", "quantity": 1},
    )
    assert r_add.status_code == 201


def test_admin_dish_schema_rejects_placeholder_allergens(reg_env):
    client, Session = reg_env
    from app.models.user import User
    from app.security import create_access_token, hash_password

    with Session() as db:
        owner = User(
            email="owner-check@example.com",
            password_hash=hash_password("StrongOwnerPass1!"),
            full_name="Owner Check",
            city="Hyderabad",
            diet="veg",
            allergens=[],
            role="owner",
            is_eval_user=False,
        )
        db.add(owner)
        db.commit()
        owner_id = owner.id

    h = {"Authorization": f"Bearer {create_access_token(subject=owner_id, extra_claims={'role': 'owner'})}"}
    r = client.post(
        "/api/admin/dishes",
        headers=h,
        json={
            "id": "DT999",
            "restaurant_id": "R010",
            "name": "Test Placeholder Dish",
            "price": 150,
            "allergens": ["string"],
        },
    )
    assert r.status_code == 422


def test_init_admin_refuses_to_demote_owner(tmp_path: Path, monkeypatch):
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker
    from app import init_admin
    from app.models.user import User
    from app.security import hash_password

    db_file = tmp_path / "test_owner_guard.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSession() as db:
        db.add(
            User(
                email="boss@example.com",
                password_hash=hash_password("StrongOwnerPass1!"),
                full_name="Boss",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="owner",
                is_eval_user=False,
            )
        )
        db.commit()

    monkeypatch.setattr(init_admin, "SessionLocal", TestingSession)
    monkeypatch.setattr(init_admin, "init_db", lambda: None)
    monkeypatch.setenv("ADMIN_EMAIL", "boss@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "NewAdminPass1!")

    with pytest.raises(SystemExit) as exc:
        init_admin.main()
    assert exc.value.code == 1

    with TestingSession() as db:
        assert db.scalar(select(User).where(User.email == "boss@example.com")).role == "owner"
    engine.dispose()
