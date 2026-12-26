from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import User
from app.security import hash_password
from app.seed.seed_db import seed_database


@pytest.fixture()
def owner_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_owner.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        db.add(
            User(
                email="owner@twiggy.example.com",
                password_hash=hash_password("StrongOwnerPass1!"),
                full_name="Platform Owner",
                city="Bengaluru",
                diet="veg",
                allergens=[],
                role="owner",
                is_eval_user=False,
            )
        )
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
        yield client, TestingSession

    main_module.app.dependency_overrides.clear()
    if hasattr(main_module.app.state, "db_session_factory"):
        delattr(main_module.app.state, "db_session_factory")
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> tuple[dict[str, str], dict]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def test_owner_admin_customer_rbac_matrix(owner_env):
    client, _ = owner_env
    oh, owner_user = _login(client, "owner@twiggy.example.com", "StrongOwnerPass1!")
    assert owner_user["role"] == "owner"

    # Unauthenticated -> 401 on admin & owner routes
    assert client.get("/api/admin/overview").status_code == 401
    assert client.get("/api/admin/admins").status_code == 401
    assert client.get("/api/admin/system-health").status_code == 401

    # Customer signup is hardcoded to role='customer' and cannot self-escalate
    cr = client.post(
        "/api/auth/signup",
        json={
            "email": "cust@twiggy.example.com",
            "password": "StrongCustomer1!",
            "full_name": "Customer",
            "city": "Hyderabad",
            "diet": "veg",
        },
    )
    assert cr.status_code == 201 and cr.json()["user"]["role"] == "customer"
    ch = {"Authorization": f"Bearer {cr.json()['access_token']}"}
    assert client.put("/api/profile", headers=ch, json={"role": "owner"}).status_code == 422
    assert client.put("/api/profile", headers=ch, json={"role": "admin"}).status_code == 422
    assert client.get("/api/admin/overview", headers=ch).status_code == 403
    assert client.get("/api/admin/admins", headers=ch).status_code == 403
    assert client.get("/api/admin/system-health", headers=ch).status_code == 403

    # OWNER creates an operational ADMIN account via OWNER-only endpoint
    ar = client.post(
        "/api/admin/admins",
        headers=oh,
        json={
            "email": "opsadmin@twiggy.example.com",
            "password": "StrongOpsPassword1!",
            "full_name": "Ops Admin",
            "city": "Bengaluru",
        },
    )
    assert ar.status_code == 201 and ar.json()["role"] == "admin"
    admin_id = ar.json()["id"]
    ah, admin_user = _login(client, "opsadmin@twiggy.example.com", "StrongOpsPassword1!")
    assert admin_user["role"] == "admin"

    # ADMIN can access operational admin endpoints
    for path in ("/api/admin/overview", "/api/admin/orders", "/api/admin/restaurants", "/api/admin/dishes", "/api/admin/customers", "/api/admin/analytics"):
        assert client.get(path, headers=ah).status_code == 200, path

    # ADMIN CANNOT access OWNER-only admin management or system health
    assert client.get("/api/admin/admins", headers=ah).status_code == 403
    assert client.post(
        "/api/admin/admins",
        headers=ah,
        json={"email": "rogue@twiggy.example.com", "password": "StrongPassword1!", "full_name": "Rogue", "city": "Delhi"},
    ).status_code == 403
    assert client.patch(f"/api/admin/admins/{owner_user['id']}/role", headers=ah, json={"role": "customer"}).status_code == 403
    assert client.get("/api/admin/system-health", headers=ah).status_code == 403

    # OWNER has full access including listing admins & live system health (no secrets exposed)
    listed = client.get("/api/admin/admins", headers=oh)
    assert listed.status_code == 200
    assert {u["role"] for u in listed.json()} == {"owner", "admin"}
    assert all("password_hash" not in u for u in listed.json())

    health = client.get("/api/admin/system-health", headers=oh)
    assert health.status_code == 200
    hbody = health.json()
    assert hbody["owners_count"] == 1
    assert hbody["admins_count"] == 1
    assert hbody["customers_count"] == 1
    assert hbody["restaurants_count"] == 120
    assert hbody["dishes_count"] == 3000
    assert "gemini_api_key" not in hbody

    # OWNER cannot escalate anyone to 'owner' or demote self
    assert client.patch(f"/api/admin/admins/{admin_id}/role", headers=oh, json={"role": "owner"}).status_code == 422
    assert client.patch(f"/api/admin/admins/{owner_user['id']}/role", headers=oh, json={"role": "customer"}).status_code == 409

    # OWNER can revoke ADMIN back to customer -> loses /api/admin access immediately (live DB check!)
    rev = client.patch(f"/api/admin/admins/{admin_id}/role", headers=oh, json={"role": "customer"})
    assert rev.status_code == 200 and rev.json()["role"] == "customer"
    assert client.get("/api/admin/overview", headers=ah).status_code == 403
