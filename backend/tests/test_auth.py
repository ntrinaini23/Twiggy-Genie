from datetime import timedelta
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.main import app
from app.models.user import User
from app.security import create_access_token, get_jwt_secret, verify_password


@pytest.fixture()
def client_and_db(tmp_path: Path):
    """Provide a FastAPI TestClient wired to an isolated temporary SQLite database."""
    db_file = tmp_path / "test_auth.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSession

    app.dependency_overrides.clear()
    engine.dispose()


def _signup(client: TestClient, **overrides):
    payload = {
        "email": "alice@example.com",
        "password": "StrongPassword123!",
        "full_name": "Alice Rao",
        "address": "12 MG Road",
        "city": "Bengaluru",
        "diet": "veg",
        "allergens": ["peanuts"],
        "default_budget": 450,
    }
    payload.update(overrides)
    return client.post("/api/auth/signup", json=payload)


def test_successful_signup_and_password_hashing(client_and_db):
    client, Session = client_and_db
    resp = _signup(client)
    assert resp.status_code == 201

    body = resp.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and len(body["access_token"]) > 20
    user_data = body["user"]
    assert user_data["email"] == "alice@example.com"
    assert user_data["full_name"] == "Alice Rao"
    assert user_data["diet"] == "veg"
    assert user_data["allergens"] == ["peanuts"]
    assert user_data["city"] == "Bengaluru"
    assert user_data["default_budget"] == 450
    assert user_data["is_eval_user"] is False
    assert "password" not in user_data
    assert "password_hash" not in user_data

    # Stored password must be bcrypt hash, never plaintext
    with Session() as db:
        db_user = db.get(User, user_data["id"])
        assert db_user is not None
        assert db_user.password_hash != "StrongPassword123!"
        assert db_user.password_hash.startswith("$2")
        assert verify_password("StrongPassword123!", db_user.password_hash) is True


def test_duplicate_email_rejection(client_and_db):
    client, _ = client_and_db
    assert _signup(client, email="dup@example.com").status_code == 201
    dup_resp = _signup(client, email="DUP@example.com")
    assert dup_resp.status_code == 409


def test_successful_login(client_and_db):
    client, _ = client_and_db
    _signup(client, email="bob@example.com", password="CorrectHorseBattery9!")

    resp = client.post(
        "/api/auth/login",
        json={"email": "BOB@example.com", "password": "CorrectHorseBattery9!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "bob@example.com"
    assert "password_hash" not in body["user"]


def test_incorrect_password_and_unknown_email_rejection(client_and_db):
    client, _ = client_and_db
    _signup(client, email="carol@example.com", password="RightPassword123!")

    wrong_pw = client.post(
        "/api/auth/login",
        json={"email": "carol@example.com", "password": "WrongPassword123!"},
    )
    assert wrong_pw.status_code == 401

    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "RightPassword123!"},
    )
    assert unknown_email.status_code == 401


def test_invalid_jwt_rejection(client_and_db):
    client, _ = client_and_db

    # Missing header
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/profile").status_code == 401

    # Malformed token
    assert (
        client.get("/api/profile", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )

    # Non-Bearer scheme
    assert (
        client.get("/api/profile", headers={"Authorization": "Basic abc123"}).status_code
        == 401
    )

    # Wrong signature
    forged = jwt.encode(
        {"sub": "fake-user", "type": "access", "iat": 1700000000, "exp": 4000000000},
        "completely-wrong-secret-key-that-does-not-match",
        algorithm=get_settings().jwt_algorithm,
    )
    assert (
        client.get("/api/profile", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )

    # Wrong token type claim
    wrong_type = jwt.encode(
        {"sub": "fake-user", "type": "refresh", "iat": 1700000000, "exp": 4000000000},
        get_jwt_secret(),
        algorithm=get_settings().jwt_algorithm,
    )
    assert (
        client.get("/api/profile", headers={"Authorization": f"Bearer {wrong_type}"}).status_code
        == 401
    )

    # Properly signed token for non-existent user
    ghost = create_access_token(subject="non-existent-user-id")
    assert (
        client.get("/api/profile", headers={"Authorization": f"Bearer {ghost}"}).status_code
        == 401
    )


def test_expired_jwt_rejection(client_and_db):
    client, _ = client_and_db
    signup_resp = _signup(client, email="exp@example.com")
    user_id = signup_resp.json()["user"]["id"]

    expired_token = create_access_token(
        subject=user_id,
        expires_delta=timedelta(seconds=-10),
    )
    resp = client.get("/api/profile", headers={"Authorization": f"Bearer {expired_token}"})
    assert resp.status_code == 401
    assert "expired" in resp.json()["detail"].lower()


def test_authenticated_profile_retrieval(client_and_db):
    client, _ = client_and_db
    token = _signup(client, email="me@example.com").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me_resp = client.get("/api/auth/me", headers=headers)
    profile_resp = client.get("/api/profile", headers=headers)

    assert me_resp.status_code == 200
    assert profile_resp.status_code == 200
    assert me_resp.json() == profile_resp.json()
    assert me_resp.json()["email"] == "me@example.com"


def test_profile_update_and_user_isolation(client_and_db):
    client, _ = client_and_db
    alice = _signup(client, email="alice2@example.com", diet="veg", city="Bengaluru").json()
    bob = _signup(client, email="bob2@example.com", diet="nonveg", city="Mumbai").json()

    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}

    # Attempt to pass bob's user_id, id, or email — MUST be rejected by extra="forbid"
    forbidden_resp = client.put(
        "/api/profile",
        headers=alice_headers,
        json={
            "id": bob["user"]["id"],
            "user_id": bob["user"]["id"],
            "email": "hijack@example.com",
            "city": "Hyderabad",
        },
    )
    assert forbidden_resp.status_code == 422

    # Valid update affects only the authenticated user
    update_resp = client.put(
        "/api/profile",
        headers=alice_headers,
        json={
            "full_name": "Alice Updated",
            "address": "42 Indiranagar",
            "city": "Hyderabad",
            "diet": "eggetarian",
            "allergens": ["Dairy", "dairy", "gluten"],
            "default_budget": 600,
        },
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    assert updated["id"] == alice["user"]["id"]
    assert updated["email"] == "alice2@example.com"
    assert updated["full_name"] == "Alice Updated"
    assert updated["address"] == "42 Indiranagar"
    assert updated["city"] == "Hyderabad"
    assert updated["diet"] == "egg"
    assert updated["allergens"] == ["dairy", "gluten"]
    assert updated["default_budget"] == 600

    # Bob's profile remains completely untouched
    bob_profile = client.get("/api/profile", headers=bob_headers).json()
    assert bob_profile["diet"] == "nonveg"
    assert bob_profile["city"] == "Mumbai"
    assert bob_profile["email"] == "bob2@example.com"


@pytest.mark.parametrize(
    "input_diet,expected_diet",
    [
        ("veg", "veg"),
        ("nonveg", "nonveg"),
        ("jain", "jain"),
        ("eggetarian", "egg"),
    ],
)
def test_all_four_supported_diets(client_and_db, input_diet, expected_diet):
    client, _ = client_and_db
    resp = _signup(client, email=f"{input_diet}@example.com", diet=input_diet)
    assert resp.status_code == 201
    assert resp.json()["user"]["diet"] == expected_diet

    eval_resp = client.post(
        "/api/eval/token",
        json={"diet": input_diet, "allergens": [], "city": "Kakinada", "budget": 500},
    )
    assert eval_resp.status_code == 200
    token = eval_resp.json()["token"]
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof.status_code == 200
    assert prof.json()["diet"] == expected_diet


def test_allergen_storage(client_and_db):
    client, _ = client_and_db
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["Peanuts", "peanuts", "  SHELLFISH  ", "dairy"],
            "city": "Chennai",
            "budget": 500,
        },
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    prof = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"}).json()
    assert prof["allergens"] == ["peanuts", "shellfish", "dairy"]


def test_eval_token_generation_and_fresh_user_every_time(client_and_db):
    client, Session = client_and_db
    payload = {
        "diet": "veg",
        "allergens": ["peanuts"],
        "city": "Kakinada",
        "budget": 500,
    }

    r1 = client.post("/api/eval/token", json=payload)
    r2 = client.post("/api/eval/token", json=payload)

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert set(r1.json().keys()) == {"token"}
    assert set(r2.json().keys()) == {"token"}

    t1 = r1.json()["token"]
    t2 = r2.json()["token"]
    assert t1 != t2

    p1 = client.get("/api/profile", headers={"Authorization": f"Bearer {t1}"})
    p2 = client.get("/api/profile", headers={"Authorization": f"Bearer {t2}"})
    assert p1.status_code == 200
    assert p2.status_code == 200

    u1, u2 = p1.json(), p2.json()
    assert u1["id"] != u2["id"]
    assert u1["email"] != u2["email"]
    assert u1["is_eval_user"] is True
    assert u1["diet"] == "veg"
    assert u1["allergens"] == ["peanuts"]
    assert u1["city"] == "Kakinada"
    assert u1["default_budget"] == 500
    assert "password" not in u1 and "password_hash" not in u1

    with Session() as db:
        count = db.scalar(select(func.count()).select_from(User))
        assert count == 2


def test_eval_token_works_as_bearer_on_protected_endpoints(client_and_db):
    client, _ = client_and_db
    token = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["gluten"], "city": "Mumbai", "budget": 400},
    ).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["diet"] == "jain"

    updated = client.put("/api/profile", headers=headers, json={"address": "10 Marine Drive"})
    assert updated.status_code == 200
    assert updated.json()["address"] == "10 Marine Drive"


def test_invalid_diet_rejection(client_and_db):
    client, _ = client_and_db

    assert _signup(client, email="bad1@example.com", diet="keto").status_code == 422

    bad_eval = client.post(
        "/api/eval/token",
        json={"diet": "vegan", "allergens": [], "city": "Kakinada", "budget": 500},
    )
    assert bad_eval.status_code == 422

    token = _signup(client, email="ok@example.com", diet="veg").json()["access_token"]
    bad_update = client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"diet": "paleo"},
    )
    assert bad_update.status_code == 422


def test_missing_required_fields_and_invalid_budget_rejection(client_and_db):
    client, _ = client_and_db

    # Signup missing required fields
    assert client.post("/api/auth/signup", json={"email": "a@example.com"}).status_code == 422
    assert client.post("/api/auth/signup", json={"password": "StrongPassword123!"}).status_code == 422

    # Login missing password
    assert client.post("/api/auth/login", json={"email": "a@example.com"}).status_code == 422

    # Eval token missing required fields
    assert client.post("/api/eval/token", json={}).status_code == 422
    assert (
        client.post(
            "/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Kakinada"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token", json={"diet": "veg", "allergens": [], "budget": 500}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Kakinada", "budget": 0},
        ).status_code
        == 422
    )


def test_production_fails_safely_without_jwt_secret(monkeypatch):
    from app import security

    for bad_secret in ("", "CHANGE_ME_TO_A_STRONG_RANDOM_SECRET"):
        get_settings.cache_clear()
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("JWT_SECRET_KEY", bad_secret)
        try:
            with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
                security.get_jwt_secret()
        finally:
            get_settings.cache_clear()


def test_profile_update_rejects_unknown_extra_fields(client_and_db):
    client, _ = client_and_db
    token = _signup(client, email="extra@example.com", diet="veg").json()["access_token"]
    resp = client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"is_eval_user": True},
    )
    assert resp.status_code == 422

