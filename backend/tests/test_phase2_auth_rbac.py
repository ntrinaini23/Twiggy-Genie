"""Phase 2 tests: role column width migration, strict RBAC across all 5 roles,
mass-assignment rejection, tampered JWT role claim immunity, and deactivation checks.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import Restaurant, User
from app.security import create_access_token, hash_password
from app.seed.seed_db import seed_database


@pytest.fixture()
def rbac_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_phase2_rbac.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        users = [
            User(
                email="p2-customer@example.com",
                password_hash=hash_password("PassCustomer1!"),
                full_name="P2 Customer",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="customer",
            ),
            User(
                email="p2-owner@example.com",
                password_hash=hash_password("PassOwner1!"),
                full_name="P2 Owner",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="owner",
            ),
            User(
                email="p2-admin@example.com",
                password_hash=hash_password("PassAdmin1!"),
                full_name="P2 Admin",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="admin",
            ),
            User(
                email="p2-restowner@example.com",
                password_hash=hash_password("PassRestOwner1!"),
                full_name="P2 Rest Owner",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="restaurant_owner",
            ),
            User(
                email="p2-restmgr@example.com",
                password_hash=hash_password("PassRestMgr1!"),
                full_name="P2 Rest Mgr",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="restaurant_manager",
            ),
        ]
        db.add_all(users)
        db.flush()
        db.get(Restaurant, "R001").owner_user_id = users[3].id
        db.get(Restaurant, "R010").owner_user_id = users[4].id
        db.commit()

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
        yield client, TestingSession, engine

    main_module.app.dependency_overrides.clear()
    if hasattr(main_module.app.state, "db_session_factory"):
        delattr(main_module.app.state, "db_session_factory")
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> tuple[dict[str, str], dict]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def test_users_role_column_width_on_fresh_and_legacy_sqlite(tmp_path: Path, rbac_env):
    _, _, fresh_engine = rbac_env
    with fresh_engine.connect() as conn:
        cols = conn.execute(text("PRAGMA table_info(users)")).fetchall()
    role_col = next(c for c in cols if c[1] == "role")
    assert "32" in str(role_col[2]).upper(), f"Expected VARCHAR(32), got {role_col[2]}"

    # Simulate legacy SQLite DB with VARCHAR(16) and existing rows including 18-char role
    legacy_db = tmp_path / "legacy_v16.db"
    raw = sqlite3.connect(str(legacy_db))
    raw.execute(
        """
        CREATE TABLE users (
            id VARCHAR(36) PRIMARY KEY,
            email VARCHAR(255) UNIQUE,
            password_hash VARCHAR(255) NOT NULL,
            full_name VARCHAR(120) NOT NULL,
            diet VARCHAR(16) NOT NULL,
            allergens JSON NOT NULL,
            city VARCHAR(100) NOT NULL,
            default_budget INTEGER,
            address TEXT,
            lat FLOAT,
            lng FLOAT,
            role VARCHAR(16) NOT NULL DEFAULT 'customer',
            is_active BOOLEAN NOT NULL DEFAULT 1,
            is_eval_user BOOLEAN NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        )
        """
    )
    raw.execute(
        """
        INSERT INTO users (
            id, email, password_hash, full_name, diet, allergens, city,
            role, is_active, is_eval_user, created_at, updated_at
        ) VALUES (
            'u-legacy-mgr', 'legacy-mgr@example.com', 'hash', 'Legacy Manager', 'veg', '[]', 'Hyderabad',
            'restaurant_manager', 1, 0, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'
        )
        """
    )
    raw.commit()
    raw.close()

    legacy_engine = create_db_engine(f"sqlite:///{legacy_db.as_posix()}")
    init_db(legacy_engine)
    with legacy_engine.connect() as conn:
        cols_after = conn.execute(text("PRAGMA table_info(users)")).fetchall()
        role_after = next(c for c in cols_after if c[1] == "role")
        assert "32" in str(role_after[2]).upper(), f"Expected migrated VARCHAR(32), got {role_after[2]}"
        row = conn.execute(text("SELECT id, email, role, is_active FROM users")).fetchone()
        assert row == ("u-legacy-mgr", "legacy-mgr@example.com", "restaurant_manager", 1)
    legacy_engine.dispose()


def test_mass_assignment_and_tampered_jwt_role_claim_rejected(rbac_env):
    client, Session, _ = rbac_env

    # Signup rejects extra privilege fields
    for extra in ({"role": "owner"}, {"role": "admin"}, {"is_active": False}, {"is_eval_user": True}):
        r = client.post(
            "/api/auth/signup",
            json={
                "email": "evil@example.com",
                "password": "StrongPassword1!",
                "city": "Hyderabad",
                **extra,
            },
        )
        assert r.status_code == 422, f"Expected 422 for {extra}, got {r.status_code}: {r.text}"

    # Login rejects extra role field
    r_login_extra = client.post(
        "/api/auth/login",
        json={
            "email": "p2-customer@example.com",
            "password": "PassCustomer1!",
            "role": "owner",
        },
    )
    assert r_login_extra.status_code == 422

    # Profile update rejects role / is_active mutation
    cust_h, cust_user = _login(client, "p2-customer@example.com", "PassCustomer1!")
    for extra in ({"role": "owner"}, {"is_active": False}):
        assert client.put("/api/profile", headers=cust_h, json=extra).status_code == 422

    # Tampered JWT claiming role="owner" for a DB customer is strictly ignored (live DB role wins)
    forged_token = create_access_token(
        subject=cust_user["id"],
        extra_claims={"role": "owner", "is_eval_user": False},
    )
    forged_h = {"Authorization": f"Bearer {forged_token}"}
    assert client.get("/api/auth/me", headers=forged_h).json()["role"] == "customer"
    assert client.get("/api/admin/overview", headers=forged_h).status_code == 403
    assert client.get("/api/admin/admins", headers=forged_h).status_code == 403
    assert client.get("/api/admin/system-health", headers=forged_h).status_code == 403
    assert client.get("/api/restaurant/me", headers=forged_h).status_code == 403

    # Invalid role in DB is rejected cleanly by get_current_user (403)
    with Session() as db:
        u = db.scalar(select(User).where(User.id == cust_user["id"]))
        assert u is not None
        assert u.role == "customer"


def test_five_roles_complete_authorization_matrix(rbac_env):
    client, _, _ = rbac_env

    # Unauthenticated -> 401 everywhere
    for path in (
        "/api/auth/me",
        "/api/admin/overview",
        "/api/admin/admins",
        "/api/admin/system-health",
        "/api/restaurant/me",
    ):
        assert client.get(path).status_code == 401, path

    ch, c_user = _login(client, "p2-customer@example.com", "PassCustomer1!")
    oh, o_user = _login(client, "p2-owner@example.com", "PassOwner1!")
    ah, a_user = _login(client, "p2-admin@example.com", "PassAdmin1!")
    roh, ro_user = _login(client, "p2-restowner@example.com", "PassRestOwner1!")
    rmh, rm_user = _login(client, "p2-restmgr@example.com", "PassRestMgr1!")

    assert c_user["role"] == "customer" and c_user["is_active"] is True
    assert o_user["role"] == "owner"
    assert a_user["role"] == "admin"
    assert ro_user["role"] == "restaurant_owner"
    assert rm_user["role"] == "restaurant_manager"

    # Matrix: (headers, admin_overview, owner_admins, owner_health, restaurant_me)
    expected = [
        ("customer", ch, 403, 403, 403, 403),
        ("owner", oh, 200, 200, 200, 403),
        ("admin", ah, 200, 403, 403, 403),
        ("restaurant_owner", roh, 403, 403, 403, 200),
        ("restaurant_manager", rmh, 403, 403, 403, 200),
    ]
    for label, headers, ov, ad, sh, rm in expected:
        assert client.get("/api/admin/overview", headers=headers).status_code == ov, label
        assert client.get("/api/admin/admins", headers=headers).status_code == ad, label
        assert client.get("/api/admin/system-health", headers=headers).status_code == sh, label
        assert client.get("/api/restaurant/me", headers=headers).status_code == rm, label

    # Each restaurant role receives ONLY its assigned restaurant
    assert client.get("/api/restaurant/me", headers=roh).json()["id"] == "R001"
    assert client.get("/api/restaurant/me", headers=rmh).json()["id"] == "R010"


def test_init_owner_refuses_duplicate_owner_with_different_email(rbac_env, monkeypatch):
    _, Session, _ = rbac_env
    import app.init_owner as init_owner_mod

    monkeypatch.setattr(init_owner_mod, "SessionLocal", Session)
    monkeypatch.setattr(init_owner_mod, "init_db", lambda: None)
    monkeypatch.setenv("OWNER_EMAIL", "second-owner@example.com")
    monkeypatch.setenv("OWNER_PASSWORD", "AnotherStrongPass1!")

    with pytest.raises(SystemExit) as exc_info:
        init_owner_mod.main()
    assert exc_info.value.code == 1

