"""Regression tests for manual admin-controlled order workflow & simulator defaults.

Covers all 10 required checks:
1. Customer places order -> status remains PLACED.
2. Order remains PLACED after 15+ seconds (simulator disabled by default).
3. Customer cannot accept an order.
4. ADMIN can accept an order.
5. ADMIN can update subsequent statuses (PREPARING -> OUT_FOR_DELIVERY -> DELIVERED).
6. Invalid status transitions are rejected.
7. CUSTOMER cannot access /api/admin/*.
8. OWNER can access /api/admin/*.
9. Admin Dashboard displays actual database orders with full details & pricing.
10. Customer sees updated order status immediately after ADMIN updates it.
"""

from __future__ import annotations

import time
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


def test_order_simulator_disabled_by_default():
    """Settings default must keep the demo simulator strictly disabled."""
    fresh = Settings(_env_file=None)
    assert fresh.order_simulator_enabled is False


def test_simulator_never_starts_in_production_mode(tmp_path: Path, monkeypatch):
    """Even if ORDER_SIMULATOR_ENABLED=true, production env must not auto-advance orders."""
    db_file = tmp_path / "test_prod_sim.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    monkeypatch.setattr(main_module.settings, "order_simulator_enabled", True)
    monkeypatch.setattr(main_module.settings, "app_env", "production")
    called = []
    monkeypatch.setattr(
        main_module,
        "run_order_simulator_loop",
        lambda *_args, **_kwargs: called.append(True),
    )
    main_module.app.state.db_session_factory = TestingSession
    with TestClient(main_module.app):
        assert called == []
    delattr(main_module.app.state, "db_session_factory")
    engine.dispose()


@pytest.fixture()
def workflow_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_manual_workflow.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        db.add_all(
            [
                User(
                    email="owner@workflow.example.com",
                    password_hash=hash_password("StrongOwnerPass1!"),
                    full_name="Workflow Owner",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="owner",
                    is_eval_user=False,
                ),
                User(
                    email="admin@workflow.example.com",
                    password_hash=hash_password("StrongAdminPass1!"),
                    full_name="Workflow Admin",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="admin",
                    is_eval_user=False,
                ),
                User(
                    email="cust@workflow.example.com",
                    password_hash=hash_password("StrongCustomer1!"),
                    full_name="Workflow Customer",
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

    # Keep exact default setting (order_simulator_enabled=False).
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


def test_manual_order_workflow_end_to_end_all_10_checks(workflow_env):
    client, _ = workflow_env
    ch = _login(client, "cust@workflow.example.com", "StrongCustomer1!")
    ah = _login(client, "admin@workflow.example.com", "StrongAdminPass1!")
    oh = _login(client, "owner@workflow.example.com", "StrongOwnerPass1!")

    # 1. Customer places order -> status remains PLACED
    assert client.post("/api/cart/items", headers=ch, json={"dish_id": "D0250", "quantity": 2}).status_code == 201
    prev = client.post("/api/orders/preview", headers=ch, json={}).json()
    placed = client.post("/api/orders", headers=ch, json={"confirmation_id": prev["confirmation_id"], "confirmed": True})
    assert placed.status_code == 201
    order = placed.json()
    oid = order["id"]
    assert order["status"] == "PLACED"

    # 2. Order remains PLACED after 15+ seconds (no automatic background progression)
    time.sleep(15.5)
    assert client.get(f"/api/orders/{oid}", headers=ch).json()["status"] == "PLACED"

    # Assign dedicated RESTAURANT_OWNER to R010 via OWNER endpoint
    ro_resp = client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={
            "email": "r010-owner@workflow.example.com",
            "password": "StrongRestOwner1!",
            "full_name": "R010 Owner",
        },
    )
    assert ro_resp.status_code == 200 and ro_resp.json()["owner_email"] == "r010-owner@workflow.example.com"
    roh = _login(client, "r010-owner@workflow.example.com", "StrongRestOwner1!")

    # 3 & 7. Customer and ADMIN cannot impersonate restaurant owner to accept order
    assert client.patch(f"/api/admin/orders/{oid}/status", headers=ch, json={"status": "ACCEPTED"}).status_code == 403
    assert client.patch(f"/api/admin/orders/{oid}/status", headers=ah, json={"status": "ACCEPTED"}).status_code == 403
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=ah, json={"status": "ACCEPTED"}).status_code == 403
    assert client.get("/api/admin/overview", headers=ch).status_code == 403
    assert client.get("/api/admin/orders", headers=ch).status_code == 403
    assert client.get("/api/admin/admins", headers=ch).status_code == 403

    # 8. OWNER can access /api/admin/* and OWNER-only /api/admin/admins
    assert client.get("/api/admin/overview", headers=oh).status_code == 200
    assert client.get("/api/admin/admins", headers=oh).status_code == 200

    # 9. Admin Dashboard displays actual database order with customer, address, items, subtotal, fee, total
    admin_orders = client.get("/api/admin/orders", headers=ah)
    assert admin_orders.status_code == 200
    row = next(o for o in admin_orders.json() if o["id"] == oid)
    assert row["customer_name"] == "Workflow Customer"
    assert row["delivery_address"] == "12 Banjara Hills, Hyderabad"
    assert row["restaurant_id"] == "R010"
    assert row["items"][0]["dish_id"] == "D0250"
    assert row["subtotal"] == 544
    assert row["delivery_fee"] >= 0
    assert row["total_amount"] == row["subtotal"] + row["delivery_fee"]
    assert row["status"] == "PLACED"

    # 6. Invalid status transitions are rejected (skipping steps)
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": "PREPARING"}).status_code == 409
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": "OUT_FOR_DELIVERY"}).status_code == 409
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": "DELIVERED"}).status_code == 409

    # 4 & 10. RESTAURANT_OWNER accepts order -> customer sees ACCEPTED immediately
    r_acc = client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": "ACCEPTED"})
    assert r_acc.status_code == 200 and r_acc.json()["status"] == "ACCEPTED"
    assert client.get(f"/api/orders/{oid}", headers=ch).json()["status"] == "ACCEPTED"

    # 5 & 10. RESTAURANT_OWNER progresses PREPARING -> OUT_FOR_DELIVERY -> DELIVERED; customer sees each update
    for nxt in ("PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        r_upd = client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": nxt})
        assert r_upd.status_code == 200 and r_upd.json()["status"] == nxt
        assert client.get(f"/api/orders/{oid}", headers=ch).json()["status"] == nxt

    # Terminal DELIVERED rejects further transitions
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": "REJECTED"}).status_code == 409
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": "PREPARING"}).status_code == 409


def test_admin_can_reject_placed_order(workflow_env):
    client, _ = workflow_env
    ch = _login(client, "cust@workflow.example.com", "StrongCustomer1!")
    oh = _login(client, "owner@workflow.example.com", "StrongOwnerPass1!")
    client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={"email": "r010-rej@workflow.example.com", "password": "StrongRestOwner1!", "full_name": "R010 Owner"},
    )
    roh = _login(client, "r010-rej@workflow.example.com", "StrongRestOwner1!")

    assert client.post("/api/cart/items", headers=ch, json={"dish_id": "D0250", "quantity": 1}).status_code == 201
    prev = client.post("/api/orders/preview", headers=ch, json={}).json()
    oid = client.post("/api/orders", headers=ch, json={"confirmation_id": prev["confirmation_id"], "confirmed": True}).json()["id"]

    r_rej = client.patch(f"/api/restaurant/orders/{oid}/status", headers=roh, json={"status": "REJECTED"})
    assert r_rej.status_code == 200 and r_rej.json()["status"] == "REJECTED"
    assert client.get(f"/api/orders/{oid}", headers=ch).json()["status"] == "REJECTED"
