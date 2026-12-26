"""Dedicated test suite for RESTAURANT_OWNER architecture & isolation.

Tests all 12 required scenarios:
1. Customer places order -> status PLACED.
2. Order appears in the correct restaurant dashboard.
3. Restaurant owner accepts order.
4. Customer sees ACCEPTED status + notification.
5. Restaurant owner updates PREPARING.
6. Restaurant owner updates OUT_FOR_DELIVERY.
7. Restaurant owner updates DELIVERED.
8. Another restaurant owner cannot access or modify this order (403).
9. ADMIN cannot impersonate restaurant ownership (403 on /api/restaurant/* and PATCH /api/admin/orders/*).
10. OWNER can assign restaurant owners via /api/admin/restaurants/{id}/assign-owner.
11. Automatic order acceptance is disabled by default.
12. Automatic delivery status updates are disabled by default.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import Settings, get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import User
from app.security import hash_password
from app.seed.seed_db import seed_database


@pytest.fixture()
def rest_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_restaurant_owner.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        db.add_all(
            [
                User(
                    email="owner@resttest.example.com",
                    password_hash=hash_password("StrongOwnerPass1!"),
                    full_name="Platform Owner",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="owner",
                    is_eval_user=False,
                ),
                User(
                    email="admin@resttest.example.com",
                    password_hash=hash_password("StrongAdminPass1!"),
                    full_name="Platform Admin",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="admin",
                    is_eval_user=False,
                ),
                User(
                    email="cust@resttest.example.com",
                    password_hash=hash_password("StrongCustomer1!"),
                    full_name="Rest Customer",
                    city="Hyderabad",
                    address="12 Banjara Hills, Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="customer",
                    is_eval_user=False,
                ),
            ]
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


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_full_restaurant_owner_isolation_and_lifecycle(rest_env):
    client, _ = rest_env
    oh = _login(client, "owner@resttest.example.com", "StrongOwnerPass1!")
    ah = _login(client, "admin@resttest.example.com", "StrongAdminPass1!")
    ch = _login(client, "cust@resttest.example.com", "StrongCustomer1!")

    # 11 & 12. Automatic order acceptance / progression disabled by default
    assert Settings(_env_file=None).order_simulator_enabled is False

    # 10. OWNER assigns restaurant owners to R010 and R001
    a1 = client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={"email": "r010@resttest.example.com", "password": "StrongRestOwner1!", "full_name": "R010 Owner"},
    )
    assert a1.status_code == 200 and a1.json()["owner_email"] == "r010@resttest.example.com"
    a2 = client.post(
        "/api/admin/restaurants/R001/assign-owner",
        headers=oh,
        json={"email": "r001@resttest.example.com", "password": "StrongRestOwner2!", "full_name": "R001 Owner"},
    )
    assert a2.status_code == 200 and a2.json()["owner_email"] == "r001@resttest.example.com"

    # Cannot reassign platform admin or owner as restaurant_owner
    assert client.post(
        "/api/admin/restaurants/R042/assign-owner",
        headers=oh,
        json={"email": "admin@resttest.example.com", "full_name": "Hack"},
    ).status_code == 409

    r10h = _login(client, "r010@resttest.example.com", "StrongRestOwner1!")
    r01h = _login(client, "r001@resttest.example.com", "StrongRestOwner2!")

    # Restaurant owner cannot change their ownership or access /api/admin/*
    assert client.patch("/api/restaurant/me", headers=r10h, json={"owner_user_id": "hijack"}).status_code == 422
    assert client.get("/api/admin/overview", headers=r10h).status_code == 403

    # 9. ADMIN cannot impersonate restaurant ownership
    assert client.get("/api/restaurant/me", headers=ah).status_code == 403
    assert client.get("/api/restaurant/orders", headers=ah).status_code == 403

    # 1. Customer places order for D0250 at R010
    assert client.post("/api/cart/items", headers=ch, json={"dish_id": "D0250", "quantity": 1}).status_code == 201
    cid = client.post("/api/orders/preview", headers=ch, json={}).json()["confirmation_id"]
    placed = client.post("/api/orders", headers=ch, json={"confirmation_id": cid, "confirmed": True}).json()
    oid = placed["id"]
    assert placed["status"] == "PLACED"

    # 2. Order appears in R010 dashboard, NOT in R001 dashboard
    assert any(o["id"] == oid for o in client.get("/api/restaurant/orders", headers=r10h).json())
    assert all(o["id"] != oid for o in client.get("/api/restaurant/orders", headers=r01h).json())

    # 8. Another restaurant owner (R001) cannot view or modify R010's order or menu
    assert client.get(f"/api/restaurant/orders/{oid}", headers=r01h).status_code == 403
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=r01h, json={"status": "ACCEPTED"}).status_code == 403
    assert client.patch("/api/restaurant/menu/D0250", headers=r01h, json={"price": 1}).status_code == 403

    # 9b. ADMIN cannot accept/update order status via /api/admin/orders/{id}/status
    assert client.patch(f"/api/admin/orders/{oid}/status", headers=ah, json={"status": "ACCEPTED"}).status_code == 403

    # 3, 4, 5, 6, 7. Full lifecycle by assigned RESTAURANT_OWNER + customer notifications
    for status_val in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        upd = client.patch(f"/api/restaurant/orders/{oid}/status", headers=r10h, json={"status": status_val})
        assert upd.status_code == 200 and upd.json()["status"] == status_val
        assert client.get(f"/api/orders/{oid}", headers=ch).json()["status"] == status_val

    # Verify customer received all 4 notifications and can mark read
    notes = client.get("/api/orders/notifications", headers=ch).json()
    assert {n["status"] for n in notes} == {"ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"}
    mr = client.post(f"/api/orders/notifications/{notes[0]['id']}/read", headers=ch)
    assert mr.status_code == 200 and mr.json()["is_read"] is True

    # Restaurant owner menu management & availability toggle on OWN restaurant
    nd = client.post(
        "/api/restaurant/menu",
        headers=r10h,
        json={"id": "D9910", "name": "Owner Special Dosa", "veg_type": "veg", "jain_friendly": True, "price": 190},
    )
    assert nd.status_code == 201 and nd.json()["restaurant_id"] == "R010"
    closed = client.patch("/api/restaurant/me", headers=r10h, json={"is_open": False})
    assert closed.status_code == 200 and closed.json()["is_open"] is False
