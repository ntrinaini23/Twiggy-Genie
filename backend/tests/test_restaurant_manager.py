"""Comprehensive isolated test suite for the RESTAURANT_MANAGER module."""

from __future__ import annotations

import io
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
def mgr_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_restaurant_manager.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        db.add_all(
            [
                User(
                    email="owner@mgr.example.com",
                    password_hash=hash_password("StrongOwnerPass1!"),
                    full_name="Platform Owner",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="owner",
                    is_eval_user=False,
                ),
                User(
                    email="admin@mgr.example.com",
                    password_hash=hash_password("StrongAdminPass1!"),
                    full_name="Platform Admin",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="admin",
                    is_eval_user=False,
                ),
                User(
                    email="cust@mgr.example.com",
                    password_hash=hash_password("StrongCustomer1!"),
                    full_name="Mgr Customer",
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
    monkeypatch.setattr(main_module.settings, "app_env", "development")
    # Route dish image uploads into tmp_path so tests never pollute backend/uploads/
    import app.routers.restaurant_owner as ro_mod
    monkeypatch.setattr(ro_mod, "_UPLOAD_DIR", tmp_path / "uploads" / "dishes")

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


def test_manager_full_lifecycle_security_reset_upload_and_analytics(mgr_env):
    client, _, monkeypatch = mgr_env
    oh = _login(client, "owner@mgr.example.com", "StrongOwnerPass1!")
    ah = _login(client, "admin@mgr.example.com", "StrongAdminPass1!")
    ch = _login(client, "cust@mgr.example.com", "StrongCustomer1!")

    # 1. OWNER & ADMIN create dedicated RESTAURANT_OWNER + RESTAURANT_MANAGER accounts for R010 & R001
    o1_resp = client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={
            "email": "owner-r010@mgr.example.com",
            "password": "OwnerPassword1!",
            "full_name": "R010 Owner",
            "role": "restaurant_owner",
        },
    )
    assert o1_resp.status_code == 200
    m1_resp = client.post(
        "/api/admin/restaurants/R010/assign-owner",
        headers=oh,
        json={
            "email": "mgr-r010@mgr.example.com",
            "password": "ManagerPassword1!",
            "full_name": "R010 Manager",
            "role": "restaurant_manager",
        },
    )
    assert m1_resp.status_code == 200
    m2_resp = client.post(
        "/api/admin/restaurants/R001/assign-owner",
        headers=ah,
        json={
            "email": "mgr-r001@mgr.example.com",
            "password": "ManagerPassword2!",
            "full_name": "R001 Manager",
            "role": "restaurant_manager",
        },
    )
    assert m2_resp.status_code == 200

    # List restaurant staff includes both roles
    staff = client.get("/api/admin/restaurant-owners", headers=ah).json()
    assert {s["role"] for s in staff} == {"restaurant_manager", "restaurant_owner"}

    # 2. Manager login & role check
    login_m1 = client.post("/api/auth/login", json={"email": "mgr-r010@mgr.example.com", "password": "ManagerPassword1!"})
    assert login_m1.status_code == 200 and login_m1.json()["user"]["role"] == "restaurant_manager"
    o1h = _login(client, "owner-r010@mgr.example.com", "OwnerPassword1!")
    m1h = {"Authorization": f"Bearer {login_m1.json()['access_token']}"}
    m2h = _login(client, "mgr-r001@mgr.example.com", "ManagerPassword2!")

    # 3. Password reset flow (dev token issued, single-use, old password rejected, prod hides token)
    from app.config import get_settings
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    prod_req = client.post("/api/auth/password-reset/request", json={"email": "mgr-r010@mgr.example.com"})
    assert prod_req.status_code == 200 and prod_req.json()["dev_reset_token"] is None

    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    req = client.post("/api/auth/password-reset/request", json={"email": "mgr-r010@mgr.example.com"})
    assert req.status_code == 200
    tok = req.json()["dev_reset_token"]
    assert tok

    conf = client.post("/api/auth/password-reset/confirm", json={"token": tok, "new_password": "NewManagerPassword9!"})
    assert conf.status_code == 200
    # Token reuse rejected
    assert client.post("/api/auth/password-reset/confirm", json={"token": tok, "new_password": "AnotherPassword9!"}).status_code == 400
    # Old password fails, new password works
    assert client.post("/api/auth/login", json={"email": "mgr-r010@mgr.example.com", "password": "ManagerPassword1!"}).status_code == 401
    m1h = _login(client, "mgr-r010@mgr.example.com", "NewManagerPassword9!")

    # 4. Security boundaries: Manager blocked from /api/admin/*, customer blocked from /api/restaurant/*
    assert client.get("/api/admin/overview", headers=m1h).status_code == 403
    assert client.get("/api/admin/admins", headers=m1h).status_code == 403
    assert client.get("/api/restaurant/me", headers=ch).status_code == 403
    assert client.patch("/api/restaurant/me", headers=o1h, json={"owner_user_id": "fake"}).status_code == 422
    assert client.patch("/api/restaurant/me", headers=m1h, json={"is_open": False}).status_code == 403
    assert client.get("/api/restaurant/analytics", headers=m1h).status_code == 403
    assert client.get("/api/restaurant/staff", headers=m1h).status_code == 403

    # 5. Customer places order on R010 -> Manager accepts -> PREPARING -> READY_FOR_PICKUP -> OUT_FOR_DELIVERY -> DELIVERED
    assert client.post("/api/cart/items", headers=ch, json={"dish_id": "D0250", "quantity": 2}).status_code == 201
    cid = client.post("/api/orders/preview", headers=ch, json={}).json()["confirmation_id"]
    oid = client.post("/api/orders", headers=ch, json={"confirmation_id": cid, "confirmed": True}).json()["id"]

    # Cross-restaurant isolation: R001 manager gets 403
    assert client.get(f"/api/restaurant/orders/{oid}", headers=m2h).status_code == 403
    assert client.patch(f"/api/restaurant/orders/{oid}/status", headers=m2h, json={"status": "ACCEPTED"}).status_code == 403

    for st in ("ACCEPTED", "PREPARING", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY", "DELIVERED"):
        upd = client.patch(f"/api/restaurant/orders/{oid}/status", headers=m1h, json={"status": st})
        assert upd.status_code == 200 and upd.json()["status"] == st
        assert client.get(f"/api/orders/{oid}", headers=ch).json()["status"] == st

    # Customer also receives READY_FOR_PICKUP notification
    note_statuses = {n["status"] for n in client.get("/api/orders/notifications", headers=ch).json()}
    assert "READY_FOR_PICKUP" in note_statuses and "ACCEPTED" in note_statuses

    # 6. Order rejection flow on a second order
    assert client.post("/api/cart/items", headers=ch, json={"dish_id": "D0250", "quantity": 1}).status_code == 201
    cid2 = client.post("/api/orders/preview", headers=ch, json={}).json()["confirmation_id"]
    oid2 = client.post("/api/orders", headers=ch, json={"confirmation_id": cid2, "confirmed": True}).json()["id"]
    rej = client.patch(f"/api/restaurant/orders/{oid2}/status", headers=m1h, json={"status": "REJECTED"})
    assert rej.status_code == 200 and rej.json()["status"] == "REJECTED"

    # 7. Menu management RBAC: Owner creates/edits/uploads; Manager can ONLY toggle is_available
    assert client.post(
        "/api/restaurant/menu",
        headers=m1h,
        json={"id": "D9920", "name": "Blocked Mgr Dish", "category": "Tiffin", "veg_type": "veg", "price": 160},
    ).status_code == 403

    nd = client.post(
        "/api/restaurant/menu",
        headers=o1h,
        json={"id": "D9920", "name": "Owner Masala Idli", "category": "Tiffin", "veg_type": "veg", "price": 160, "is_available": True},
    )
    assert nd.status_code == 201 and nd.json()["category"] == "Tiffin"
    # Manager cannot edit price (403)
    assert client.patch("/api/restaurant/menu/D9920", headers=m1h, json={"price": 175}).status_code == 403
    # Manager CAN toggle availability
    assert client.patch("/api/restaurant/menu/D9920", headers=m1h, json={"is_available": False}).status_code == 200
    assert client.post("/api/cart/items", headers=ch, json={"dish_id": "D9920", "quantity": 1}).status_code == 409
    # Owner updates price
    upd_price = client.patch("/api/restaurant/menu/D9920", headers=o1h, json={"price": 175})
    assert upd_price.status_code == 200 and upd_price.json()["price"] == 175

    # 8. Food image upload validation & cross-restaurant/manager blocks
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 32
    assert client.post(
        "/api/restaurant/menu/D9920/image",
        headers=m1h,
        files={"file": ("dish.png", io.BytesIO(png_bytes), "image/png")},
    ).status_code == 403

    up_bad_ext = client.post(
        "/api/restaurant/menu/D9920/image",
        headers=o1h,
        files={"file": ("malware.exe", io.BytesIO(b"MZ"), "application/octet-stream")},
    )
    assert up_bad_ext.status_code == 422

    up_cross = client.post(
        "/api/restaurant/menu/D9920/image",
        headers=m2h,
        files={"file": ("dish.png", io.BytesIO(png_bytes), "image/png")},
    )
    assert up_cross.status_code == 403

    up_ok = client.post(
        "/api/restaurant/menu/D9920/image",
        headers=o1h,
        files={"file": ("dish.png", io.BytesIO(png_bytes), "image/png")},
    )
    assert up_ok.status_code == 200 and up_ok.json()["image_url"].startswith("/uploads/dishes/")

    # 9. Owner analytics reflects real DB sales (excludes rejected order oid2!) & Owner Staff works
    an = client.get("/api/restaurant/analytics", headers=o1h).json()
    assert an["today_orders"] == 1
    assert an["total_orders"] == 2
    assert an["today_revenue"] > 0
    assert len(an["daily_sales"]) == 7
    assert len(an["weekly_sales"]) == 4
    assert len(an["monthly_sales"]) == 6
    assert an["popular_dishes"][0]["dish_id"] == "D0250"
    assert an["popular_dishes"][0]["quantity_sold"] == 2

    staff_resp = client.get("/api/restaurant/staff?restaurant_id=R010", headers=o1h)
    assert staff_resp.status_code == 200
    assert [m["email"] for m in staff_resp.json()["managers"]] == ["mgr-r010@mgr.example.com"]
    assert client.post(
        "/api/restaurant/staff/invite?restaurant_id=R001",
        headers=o1h,
        json={"email": "cross@mgr.example.com", "full_name": "Cross"},
    ).status_code == 403
    inv_ok = client.post(
        "/api/restaurant/staff/invite?restaurant_id=R010",
        headers=o1h,
        json={"email": "newshiftmgr@mgr.example.com", "full_name": "Shift Mgr"},
    )
    assert inv_ok.status_code == 201 and inv_ok.json()["restaurant_id"] == "R010"
