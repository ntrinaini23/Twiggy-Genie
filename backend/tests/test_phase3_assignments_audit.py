"""Phase 3 tests: many-to-many restaurant_assignments, backfill migration,
pending_approvals KPI, OWNER-only admin activate/deactivate, and admin_audit_logs.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import _backfill_restaurant_assignments, create_db_engine, get_db, init_db
from app.models import Restaurant, RestaurantAssignment, User
from app.security import hash_password
from app.seed.seed_db import seed_database


@pytest.fixture()
def p3_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_phase3.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        users = [
            User(
                email="p3-owner@example.com",
                password_hash=hash_password("P3OwnerPass1!"),
                full_name="P3 Owner",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="owner",
            ),
            User(
                email="p3-admin@example.com",
                password_hash=hash_password("P3AdminPass1!"),
                full_name="P3 Admin",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="admin",
            ),
            User(
                email="p3-customer@example.com",
                password_hash=hash_password("P3Customer1!"),
                full_name="P3 Customer",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="customer",
            ),
            User(
                email="p3-legacy-mgr@example.com",
                password_hash=hash_password("P3LegacyMgr1!"),
                full_name="Legacy Manager",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="restaurant_manager",
            ),
        ]
        db.add_all(users)
        db.flush()
        # Simulate legacy 1:1 owner_user_id with NO restaurant_assignments row yet
        db.get(Restaurant, "R005").owner_user_id = users[3].id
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


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_backfill_restaurant_assignments_idempotent(p3_env):
    _, Session, engine = p3_env
    _backfill_restaurant_assignments(engine)
    _backfill_restaurant_assignments(engine)
    with Session() as db:
        rows = db.scalars(select(RestaurantAssignment)).all()
        assert len(rows) == 1
        assert rows[0].restaurant_id == "R005"
        assert rows[0].assignment_role == "restaurant_manager"


def test_multi_restaurant_assignments_role_filters_and_pending_kpi(p3_env):
    client, Session, _ = p3_env
    oh = _login(client, "p3-owner@example.com", "P3OwnerPass1!")
    ah = _login(client, "p3-admin@example.com", "P3AdminPass1!")
    ch = _login(client, "p3-customer@example.com", "P3Customer1!")

    # Pending approvals KPI starts at 0, updates immediately when restaurants set to pending
    assert client.get("/api/admin/overview", headers=ah).json()["kpis"]["pending_approvals"] == 0
    assert client.patch("/api/admin/restaurants/R001", headers=ah, json={"approval_status": "pending"}).status_code == 200
    assert client.patch("/api/admin/restaurants/R002", headers=ah, json={"approval_status": "pending"}).status_code == 200
    assert client.get("/api/admin/overview", headers=ah).json()["kpis"]["pending_approvals"] == 2

    # Create a restaurant_owner and assign 2 restaurants
    r_ro = client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={
            "email": "multi-owner@example.com",
            "password": "MultiOwnerPass1!",
            "full_name": "Multi Owner",
            "role": "restaurant_owner",
        },
    )
    assert r_ro.status_code == 200
    owner_uid = r_ro.json()["owner_user_id"]

    # Replace assignments with 3 explicit restaurants
    rep = client.put(
        f"/api/admin/restaurant-owners/{owner_uid}/assignments",
        headers=ah,
        json={"restaurant_ids": ["R010", "R011", "R012"]},
    )
    assert rep.status_code == 200, rep.text
    assert sorted(r["id"] for r in rep.json()["assigned_restaurants"]) == ["R010", "R011", "R012"]

    # Reject unknown restaurant IDs cleanly
    assert (
        client.put(
            f"/api/admin/restaurant-owners/{owner_uid}/assignments",
            headers=ah,
            json={"restaurant_ids": ["R010", "R9999"]},
        ).status_code
        == 404
    )

    # Separate role filters work accurately
    owners_only = client.get("/api/admin/restaurant-owners?role=restaurant_owner", headers=ah).json()
    mgrs_only = client.get("/api/admin/restaurant-owners?role=restaurant_manager", headers=ah).json()
    assert [u["email"] for u in owners_only] == ["multi-owner@example.com"]
    assert all(u["role"] == "restaurant_manager" for u in mgrs_only)
    assert client.get("/api/admin/restaurant-owners?role=invalid", headers=ah).status_code == 422

    # Replacing with a smaller list removes dropped assignment cleanly
    rep2 = client.put(
        f"/api/admin/restaurant-owners/{owner_uid}/assignments",
        headers=ah,
        json={"restaurant_ids": ["R011"]},
    )
    assert rep2.status_code == 200
    assert [r["id"] for r in rep2.json()["assigned_restaurants"]] == ["R011"]
    with Session() as db:
        assert db.get(Restaurant, "R010").owner_user_id is None
        assert db.get(Restaurant, "R011").owner_user_id == owner_uid

    # Audit logs exist and are denied to customers
    assert client.get("/api/admin/audit-logs", headers=ch).status_code == 403
    logs = client.get("/api/admin/audit-logs", headers=oh).json()
    actions = {entry["action"] for entry in logs}
    assert "restaurant.approval_updated" in actions
    assert "restaurant.owner_assigned" in actions
    assert "restaurant_assignments.replaced" in actions


def test_owner_only_admin_activate_deactivate(p3_env):
    client, Session, _ = p3_env
    oh = _login(client, "p3-owner@example.com", "P3OwnerPass1!")
    ah = _login(client, "p3-admin@example.com", "P3AdminPass1!")

    with Session() as db:
        owner_id = db.scalar(select(User).where(User.email == "p3-owner@example.com")).id
        admin_id = db.scalar(select(User).where(User.email == "p3-admin@example.com")).id

    # ADMIN cannot toggle admin status
    assert (
        client.patch(
            f"/api/admin/admins/{admin_id}/status",
            headers=ah,
            json={"is_active": False},
        ).status_code
        == 403
    )

    # OWNER cannot deactivate self
    assert (
        client.patch(
            f"/api/admin/admins/{owner_id}/status",
            headers=oh,
            json={"is_active": False},
        ).status_code
        == 409
    )

    # OWNER deactivates ADMIN -> existing JWT & login return 403
    deact = client.patch(
        f"/api/admin/admins/{admin_id}/status",
        headers=oh,
        json={"is_active": False},
    )
    assert deact.status_code == 200 and deact.json()["is_active"] is False
    assert client.get("/api/admin/overview", headers=ah).status_code == 403
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "p3-admin@example.com", "password": "P3AdminPass1!"},
        ).status_code
        == 403
    )

    # OWNER reactivates ADMIN -> access & login restored
    react = client.patch(
        f"/api/admin/admins/{admin_id}/status",
        headers=oh,
        json={"is_active": True},
    )
    assert react.status_code == 200 and react.json()["is_active"] is True
    assert client.get("/api/admin/overview", headers=ah).status_code == 200
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "p3-admin@example.com", "password": "P3AdminPass1!"},
        ).status_code
        == 200
    )

    # Verify audit log recorded admin.status_changed
    logs = client.get("/api/admin/audit-logs?action=admin.status_changed", headers=oh).json()
    assert len(logs) == 2
