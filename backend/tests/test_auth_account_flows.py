"""Tests for Restaurant Manager account management, SMTP password reset, and RBAC."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import PasswordResetToken, User
from app.security import hash_password, verify_password
from app.seed.seed_db import seed_database


@pytest.fixture()
def flows_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_auth_flows.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        db.add_all(
            [
                User(
                    email="owner@flows.example.com",
                    password_hash=hash_password("StrongOwnerPass1!"),
                    full_name="Flow Owner",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="owner",
                    is_eval_user=False,
                ),
                User(
                    email="admin@flows.example.com",
                    password_hash=hash_password("StrongAdminPass1!"),
                    full_name="Flow Admin",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="admin",
                    is_eval_user=False,
                ),
                User(
                    email="cust@flows.example.com",
                    password_hash=hash_password("StrongCustomer1!"),
                    full_name="Flow Customer",
                    city="Hyderabad",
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
        yield client, TestingSession, monkeypatch

    main_module.app.dependency_overrides.clear()
    if hasattr(main_module.app.state, "db_session_factory"):
        delattr(main_module.app.state, "db_session_factory")
    get_settings.cache_clear()
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_manager_and_owner_account_creation_duplicate_and_unassign(flows_env):
    client, _, _ = flows_env
    oh = _login(client, "owner@flows.example.com", "StrongOwnerPass1!")
    ah = _login(client, "admin@flows.example.com", "StrongAdminPass1!")
    ch = _login(client, "cust@flows.example.com", "StrongCustomer1!")

    # CUSTOMER cannot access restaurant manager management or restaurant endpoints
    assert client.get("/api/admin/restaurant-owners", headers=ch).status_code == 403
    assert client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=ch,
        json={"email": "hack@flows.example.com", "password": "Password1!", "full_name": "Hack"},
    ).status_code == 403
    assert client.post("/api/admin/restaurants/R010/unassign-owner", headers=ch).status_code == 403
    assert client.get("/api/restaurant/me", headers=ch).status_code == 403

    # ADMIN cannot create OWNER accounts
    assert client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=ah,
        json={
            "email": "fakeowner@flows.example.com",
            "password": "Password1!",
            "full_name": "Fake Owner",
            "role": "owner",
        },
    ).status_code == 422
    assert client.post(
        "/api/admin/admins",
        headers=ah,
        json={"email": "newadmin@flows.example.com", "password": "Password1!", "full_name": "New Admin", "city": "Hyderabad"},
    ).status_code == 403

    # Duplicate email rejection for existing customer, admin, and owner
    for existing_email in ("cust@flows.example.com", "admin@flows.example.com", "owner@flows.example.com"):
        r_dup = client.post(
            "/api/admin/restaurants/R010/assign-owner",
            headers=oh,
            json={"email": existing_email, "password": "Password1!", "full_name": "Dup"},
        )
        assert r_dup.status_code == 409

    # OWNER creates RESTAURANT_MANAGER on R010; ADMIN creates RESTAURANT_OWNER on R001
    r_mgr = client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={
            "email": "mgr10@flows.example.com",
            "password": "MgrPassword1!",
            "full_name": "R010 Manager",
            "role": "restaurant_manager",
        },
    )
    assert r_mgr.status_code == 200 and r_mgr.json()["owner_email"] == "mgr10@flows.example.com"

    r_ro = client.post(
        "/api/admin/restaurants/R001/assign-owner",
        headers=ah,
        json={
            "email": "owner01@flows.example.com",
            "password": "RoPassword1!",
            "full_name": "R001 Owner",
            "role": "restaurant_owner",
        },
    )
    assert r_ro.status_code == 200 and r_ro.json()["owner_email"] == "owner01@flows.example.com"

    # Phase 3: multi-restaurant assignment lets one manager hold explicitly assigned restaurants
    r_second = client.post(
        "/api/admin/restaurants/R042/assign-owner",
        headers=ah,
        json={"email": "mgr10@flows.example.com", "full_name": "Second Assignment"},
    )
    assert r_second.status_code == 200
    mgr_list = client.get("/api/admin/restaurant-owners?role=restaurant_manager", headers=ah).json()
    mgr_entry = next(u for u in mgr_list if u["email"] == "mgr10@flows.example.com")
    assert sorted(r["id"] for r in mgr_entry["assigned_restaurants"]) == ["R010", "R042"]

    # Cross-restaurant isolation (R010 manager is NOT assigned to R001)
    m10h = _login(client, "mgr10@flows.example.com", "MgrPassword1!")
    ro01h = _login(client, "owner01@flows.example.com", "RoPassword1!")
    assert client.get("/api/restaurant/me", headers=ro01h).json()["id"] == "R001"
    assert client.patch("/api/restaurant/menu/D0013", headers=m10h, json={"price": 999}).status_code == 403

    # Unassign removes manager's R010 assignment safely (leaving R042 assigned)
    un = client.post("/api/admin/restaurants/R010/unassign-owner", headers=ah)
    assert un.status_code == 200 and un.json()["owner_email"] is None
    assert client.get("/api/restaurant/me", headers=m10h).json()["id"] == "R042"
    un2 = client.post("/api/admin/restaurants/R042/unassign-owner", headers=ah)
    assert un2.status_code == 200 and un2.json()["owner_email"] is None
    assert client.get("/api/restaurant/me", headers=m10h).status_code == 404


def test_password_reset_email_enumeration_expiry_reuse_and_portals(flows_env):
    client, Session, monkeypatch = flows_env
    sent_emails: list[dict] = []

    import app.routers.auth as auth_mod

    def fake_send(*, to_email: str, reset_url: str, expires_minutes: int) -> bool:
        sent_emails.append({"to": to_email, "url": reset_url, "ttl": expires_minutes})
        return True

    monkeypatch.setattr(auth_mod, "send_password_reset_email", fake_send)
    monkeypatch.setenv("APP_FRONTEND_URL", "https://twiggy.example.com")
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()

    # Non-existent email returns identical generic message, sends no email, leaks no token
    r_missing = client.post(
        "/api/auth/password-reset/request",
        json={"email": "nobody@flows.example.com", "portal": "main"},
    )
    r_real = client.post(
        "/api/auth/password-reset/request",
        json={"email": "cust@flows.example.com", "portal": "main"},
    )
    assert r_missing.status_code == 200 and r_real.status_code == 200
    assert r_missing.json()["message"] == r_real.json()["message"]
    assert r_real.json()["dev_reset_token"] is None
    assert len(sent_emails) == 1
    assert sent_emails[0]["url"].startswith("https://twiggy.example.com/login?reset_token=")

    # Issuing a second reset invalidates the first token & sends restaurant portal link when requested
    r_second = client.post(
        "/api/auth/password-reset/request",
        json={"email": "cust@flows.example.com", "portal": "restaurant"},
    )
    assert r_second.status_code == 200 and r_second.json()["dev_reset_token"] is None
    assert len(sent_emails) == 2
    assert sent_emails[1]["url"].startswith("https://twiggy.example.com/restaurant/login?reset_token=")

    first_tok = sent_emails[0]["url"].split("reset_token=", 1)[1]
    second_tok = sent_emails[1]["url"].split("reset_token=", 1)[1]

    # First token was invalidated when second was issued
    assert client.get("/api/auth/password-reset/validate", params={"token": first_tok}).json()["valid"] is False
    assert client.post(
        "/api/auth/password-reset/confirm",
        json={"token": first_tok, "new_password": "ShouldFailPassword1!"},
    ).status_code == 400

    # Second token validates cleanly and resets password securely
    assert client.get("/api/auth/password-reset/validate", params={"token": second_tok}).json()["valid"] is True
    r_ok = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": second_tok, "new_password": "BrandNewPassword9!"},
    )
    assert r_ok.status_code == 200

    # Password is bcrypt hashed, old fails (401), new logs in (200)
    with Session() as db:
        u = db.scalar(select(User).where(User.email == "cust@flows.example.com"))
        assert u.password_hash != "BrandNewPassword9!"
        assert verify_password("BrandNewPassword9!", u.password_hash)
    assert client.post("/api/auth/login", json={"email": "cust@flows.example.com", "password": "StrongCustomer1!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "cust@flows.example.com", "password": "BrandNewPassword9!"}).status_code == 200

    # Reusing the second token is rejected
    assert client.get("/api/auth/password-reset/validate", params={"token": second_tok}).json()["valid"] is False
    assert client.post(
        "/api/auth/password-reset/confirm",
        json={"token": second_tok, "new_password": "ThirdPassword9!"},
    ).status_code == 400

    # Expired token is rejected
    r_third = client.post(
        "/api/auth/password-reset/request",
        json={"email": "cust@flows.example.com", "portal": "main"},
    )
    assert r_third.status_code == 200
    third_tok = sent_emails[-1]["url"].split("reset_token=", 1)[1]
    with Session() as db:
        rec = db.scalars(
            select(PasswordResetToken).where(PasswordResetToken.used_at.is_(None))
        ).first()
        assert rec is not None
        rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.add(rec)
        db.commit()

    val_exp = client.get("/api/auth/password-reset/validate", params={"token": third_tok}).json()
    assert val_exp["valid"] is False and "expired" in (val_exp["reason"] or "").lower()
    assert client.post(
        "/api/auth/password-reset/confirm",
        json={"token": third_tok, "new_password": "ExpiredFailPassword1!"},
    ).status_code == 400


def test_manager_activation_approval_categories_and_dish_delete(flows_env):
    client, Session, _ = flows_env
    oh = _login(client, "owner@flows.example.com", "StrongOwnerPass1!")
    ah = _login(client, "admin@flows.example.com", "StrongAdminPass1!")
    ch = _login(client, "cust@flows.example.com", "StrongCustomer1!")

    # Create restaurant_owner on R010 (dish create/delete requires restaurant_owner)
    r_mgr = client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={
            "email": "mgrstatus@flows.example.com",
            "password": "MgrPassword1!",
            "full_name": "Status Owner",
            "role": "restaurant_owner",
        },
    )
    assert r_mgr.status_code == 200, r_mgr.text
    mgr_headers = _login(client, "mgrstatus@flows.example.com", "MgrPassword1!")
    assert client.get("/api/restaurant/me", headers=mgr_headers).status_code == 200

    with Session() as db:
        mgr_user = db.scalar(select(User).where(User.email == "mgrstatus@flows.example.com"))
        owner_user = db.scalar(select(User).where(User.email == "owner@flows.example.com"))
        admin_user = db.scalar(select(User).where(User.email == "admin@flows.example.com"))
        assert mgr_user and owner_user and admin_user
        mgr_id, owner_id, admin_id = mgr_user.id, owner_user.id, admin_user.id

    # Cannot deactivate owner or admin via restaurant-owners status endpoint
    assert (
        client.patch(
            f"/api/admin/restaurant-owners/{owner_id}/status",
            headers=oh,
            json={"is_active": False},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/admin/restaurant-owners/{admin_id}/status",
            headers=oh,
            json={"is_active": False},
        ).status_code
        == 403
    )

    # Deactivate manager -> existing JWT rejected (403) AND new login rejected (403)
    deact = client.patch(
        f"/api/admin/restaurant-owners/{mgr_id}/status",
        headers=ah,
        json={"is_active": False},
    )
    assert deact.status_code == 200 and deact.json()["is_active"] is False
    assert client.get("/api/restaurant/me", headers=mgr_headers).status_code == 403
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "mgrstatus@flows.example.com", "password": "MgrPassword1!"},
        ).status_code
        == 403
    )

    # List shows is_active=False
    owners_list = client.get("/api/admin/restaurant-owners", headers=ah).json()
    listed = next(u for u in owners_list if u["id"] == mgr_id)
    assert listed["is_active"] is False

    # Reactivate -> login and access restored
    react = client.patch(
        f"/api/admin/restaurant-owners/{mgr_id}/status",
        headers=ah,
        json={"is_active": True},
    )
    assert react.status_code == 200 and react.json()["is_active"] is True
    assert client.get("/api/restaurant/me", headers=mgr_headers).status_code == 200
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "mgrstatus@flows.example.com", "password": "MgrPassword1!"},
        ).status_code
        == 200
    )

    # Approval status persistence: pending -> approved -> rejected
    for status_val in ("pending", "approved", "rejected"):
        up = client.patch(
            "/api/admin/restaurants/R010",
            headers=ah,
            json={"approval_status": status_val},
        )
        assert up.status_code == 200, up.text
        assert up.json()["approval_status"] == status_val
    assert (
        client.patch(
            "/api/admin/restaurants/R010",
            headers=ah,
            json={"approval_status": "invalid"},
        ).status_code
        == 422
    )

    # Categories endpoint: real DB counts for staff, 403 for customer/manager
    assert client.get("/api/admin/categories", headers=ch).status_code == 403
    assert client.get("/api/admin/categories", headers=mgr_headers).status_code == 403
    cat_res = client.get("/api/admin/categories", headers=ah)
    assert cat_res.status_code == 200, cat_res.text
    cats = cat_res.json()
    assert len(cats["cuisines"]) > 0
    assert sum(c["count"] for c in cats["cuisines"]) == 120
    assert sum(c["count"] for c in cats["dish_categories"]) == 3000

    # Dish delete: create temp dish on R010, block cross-restaurant delete, delete unreferenced dish, block ordered dish
    created = client.post(
        "/api/restaurant/menu",
        headers=mgr_headers,
        json={
            "id": "D9991",
            "name": "Temp Delete Test Dish",
            "category": "Starters",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": 1,
            "allergens": [],
            "price": 150,
            "prep_minutes": 15,
            "rating": 4.2,
            "is_available": True,
        },
    )
    assert created.status_code == 200 or created.status_code == 201, created.text

    # Cross-restaurant dish delete blocked (R001 dish D0013 belongs to R001, not R010)
    assert client.delete("/api/restaurant/menu/D0013", headers=mgr_headers).status_code == 403

    # Unreferenced owned dish deletes cleanly
    del_ok = client.delete("/api/restaurant/menu/D9991", headers=mgr_headers)
    assert del_ok.status_code == 200, del_ok.text
    assert all(d["id"] != "D9991" for d in client.get("/api/restaurant/menu", headers=mgr_headers).json())

    # Dish referenced in an OrderItem cannot be deleted (409)
    from app.models import Dish, Order, OrderItem

    with Session() as db:
        r010_dish = db.scalars(select(Dish).where(Dish.restaurant_id == "R010")).first()
        cust_user = db.scalar(select(User).where(User.email == "cust@flows.example.com"))
        assert r010_dish and cust_user
        ref_dish_id = r010_dish.id
        order = Order(
            user_id=cust_user.id,
            restaurant_id="R010",
            status="PLACED",
            subtotal=r010_dish.price,
            delivery_fee=30,
            total_amount=r010_dish.price + 30,
            delivery_address="Test Address",
        )
        db.add(order)
        db.flush()
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=ref_dish_id,
                dish_name=r010_dish.name,
                unit_price=r010_dish.price,
                quantity=1,
                line_total=r010_dish.price,
            )
        )
        db.commit()

    assert client.delete(f"/api/restaurant/menu/{ref_dish_id}", headers=mgr_headers).status_code == 409

