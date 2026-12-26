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
def admin_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_admin.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        db.add(
            User(
                email="admin@twiggy.example.com",
                password_hash=hash_password("StrongAdminPass1!"),
                full_name="Test Admin",
                city="Bengaluru",
                diet="veg",
                allergens=[],
                role="admin",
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


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _signup_customer(client: TestClient, email: str = "cust@twiggy.example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongCustomer1!",
            "full_name": "Customer One",
            "city": "Bengaluru",
            "address": "12 MG Road, Bengaluru",
            "diet": "veg",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["user"]["role"] == "customer"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_customer_cannot_access_any_admin_endpoint(admin_env):
    client, _ = admin_env
    ch = _signup_customer(client)
    # Profile update cannot self-promote role (extra="forbid")
    assert client.put("/api/profile", headers=ch, json={"role": "admin"}).status_code == 422

    # Unauthenticated -> 401
    assert client.get("/api/admin/overview").status_code == 401

    # Customer JWT -> 403 on every admin route
    for path in (
        "/api/admin/overview",
        "/api/admin/analytics",
        "/api/admin/orders",
        "/api/admin/restaurants",
        "/api/admin/dishes",
        "/api/admin/customers",
    ):
        assert client.get(path, headers=ch).status_code == 403, path

    assert client.post(
        "/api/admin/restaurants",
        headers=ch,
        json={"id": "R999", "name": "Hacked", "city": "Chennai", "cuisine": "South Indian", "lat": 13.0, "lng": 80.0},
    ).status_code == 403
    assert client.patch("/api/admin/restaurants/R001", headers=ch, json={"is_open": False}).status_code == 403
    assert client.patch("/api/admin/dishes/D0001", headers=ch, json={"price": 1}).status_code == 403


def test_admin_overview_analytics_orders_and_transitions(admin_env):
    client, _ = admin_env
    ah = _login(client, "admin@twiggy.example.com", "StrongAdminPass1!")
    ch = _signup_customer(client)

    # Customer places a real order (D0013 = Idli Sambar Regular, Bengaluru)
    assert client.post("/api/cart/items", headers=ch, json={"dish_id": "D0013", "quantity": 2}).status_code == 201
    cid = client.post("/api/orders/preview", headers=ch, json={}).json()["confirmation_id"]
    order = client.post("/api/orders", headers=ch, json={"confirmation_id": cid, "confirmed": True}).json()
    oid = order["id"]

    # Overview reflects real DB stats
    ov = client.get("/api/admin/overview", headers=ah)
    assert ov.status_code == 200
    kpis = ov.json()["kpis"]
    assert kpis["total_orders"] == 1
    assert kpis["total_revenue"] == order["total_amount"]
    assert kpis["total_restaurants"] == 120
    assert kpis["total_dishes"] == 3000
    assert kpis["total_customers"] == 1

    # Analytics reflects real DB revenue & order value
    an = client.get("/api/admin/analytics?days=30", headers=ah)
    assert an.status_code == 200
    assert an.json()["total_orders"] == 1
    assert an.json()["total_revenue"] == order["total_amount"]

    # Customer cannot transition their own order via admin route
    assert client.patch(f"/api/admin/orders/{oid}/status", headers=ch, json={"status": "ACCEPTED"}).status_code == 403

    # Platform ADMIN cannot impersonate restaurant ownership to accept/progress orders (403)
    assert client.patch(f"/api/admin/orders/{oid}/status", headers=ah, json={"status": "ACCEPTED"}).status_code == 403
    assert client.patch(f"/api/admin/orders/{oid}/status", headers=ah, json={"status": "DELIVERED"}).status_code == 403


def test_admin_restaurant_dish_and_customer_management(admin_env):
    client, _ = admin_env
    ah = _login(client, "admin@twiggy.example.com", "StrongAdminPass1!")
    _signup_customer(client, "alice@twiggy.example.com")

    # Create & toggle restaurant
    cr = client.post(
        "/api/admin/restaurants",
        headers=ah,
        json={
            "id": "R900",
            "name": "Green Bowl Kitchen",
            "city": "Chennai",
            "cuisine": "South Indian",
            "description": "Fresh kitchen.",
            "lat": 13.08,
            "lng": 80.27,
            "rating": 4.6,
            "open_hours": "09:00-22:00",
            "is_open": True,
            "price_band": 2,
        },
    )
    assert cr.status_code == 201 and cr.json()["id"] == "R900"
    ur = client.patch("/api/admin/restaurants/R900", headers=ah, json={"is_open": False, "rating": 4.8})
    assert ur.status_code == 200 and ur.json()["is_open"] is False

    # Create & update dish (nonveg forces jain_friendly=False)
    cd = client.post(
        "/api/admin/dishes",
        headers=ah,
        json={
            "id": "D9001",
            "restaurant_id": "R900",
            "name": "Chicken Roast",
            "veg_type": "nonveg",
            "jain_friendly": True,
            "spice_level": 3,
            "allergens": ["Dairy"],
            "price": 320,
            "prep_minutes": 25,
            "rating": 4.5,
        },
    )
    assert cd.status_code == 201
    assert cd.json()["jain_friendly"] is False
    assert cd.json()["allergens"] == ["dairy"]
    assert cd.json()["ingredients_verified"] is False

    ud = client.patch("/api/admin/dishes/D9001", headers=ah, json={"price": 340})
    assert ud.status_code == 200 and ud.json()["price"] == 340

    # Customer list & detail
    customers = client.get("/api/admin/customers", headers=ah)
    assert customers.status_code == 200
    alice = next(c for c in customers.json() if c["email"] == "alice@twiggy.example.com")
    detail = client.get(f"/api/admin/customers/{alice['id']}", headers=ah)
    assert detail.status_code == 200 and "password_hash" not in detail.json()
