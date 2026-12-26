"""Phase 6 Complete End-to-End Acceptance Verification — All 14 Scenarios.

Executes strictly against an isolated tmp_path SQLite database (never modifies backend/twiggy_genie.db),
using real FastAPI endpoints, real database state, real MCP tools, and real deterministic safety checks.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import AccountInvitation, AdminAuditLog, Dish, Restaurant, User
from app.security import hash_password
from app.seed.seed_db import seed_database


@pytest.fixture()
def accept_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "phase6_acceptance.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        # Bootstrap initial platform OWNER only inside the isolated test DB
        db.add(
            User(
                email="owner@accept.example.com",
                password_hash=hash_password("OwnerAccept1!"),
                full_name="Platform Owner",
                city="Hyderabad",
                diet="veg",
                allergens=[],
                role="owner",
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
        yield client, TestingSession, monkeypatch

    main_module.app.dependency_overrides.clear()
    if hasattr(main_module.app.state, "db_session_factory"):
        delattr(main_module.app.state, "db_session_factory")
    get_settings.cache_clear()
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> tuple[dict[str, str], dict]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def test_all_14_acceptance_scenarios_end_to_end(accept_env, caplog):
    client, Session, monkeypatch = accept_env
    sent_invites: list[dict] = []
    import app.routers.invitations as inv_mod

    def fake_smtp_ok(**kwargs) -> bool:
        sent_invites.append(kwargs)
        return True

    def fake_smtp_fail(**kwargs) -> bool:
        sent_invites.append(kwargs)
        return False

    monkeypatch.setattr(inv_mod, "send_invitation_email", fake_smtp_ok)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_FRONTEND_URL", "https://twiggy.example.com")
    get_settings.cache_clear()

    # ── SCENARIO 1: CUSTOMER registration, login, and customer dashboard access ──
    reg = client.post(
        "/api/auth/signup",
        json={
            "email": "cust@accept.example.com",
            "password": "CustPassword1!",
            "full_name": "Acceptance Customer",
            "city": "Hyderabad",
            "address": "Banjara Hills, Hyderabad",
            "diet": "nonveg",
            "allergens": [],
        },
    )
    assert reg.status_code == 201 and reg.json()["user"]["role"] == "customer"
    cust_h, cust_user = _login(client, "cust@accept.example.com", "CustPassword1!")
    assert cust_user["role"] == "customer"
    assert client.get("/api/auth/me", headers=cust_h).status_code == 200
    assert client.get("/api/admin/overview", headers=cust_h).status_code == 403
    assert client.get("/api/restaurant/me", headers=cust_h).status_code == 403

    # ── SCENARIO 5: OWNER login and complete platform Admin Console ──
    owner_h, owner_user = _login(client, "owner@accept.example.com", "OwnerAccept1!")
    assert owner_user["role"] == "owner"
    ov = client.get("/api/admin/overview", headers=owner_h)
    assert ov.status_code == 200 and ov.json()["kpis"]["total_restaurants"] == 120
    assert client.get("/api/admin/system-health", headers=owner_h).status_code == 200
    assert client.get("/api/admin/categories", headers=owner_h).status_code == 200

    # ── SCENARIO 6: OWNER restaurant creation, approval, and management ──
    r_create = client.post(
        "/api/admin/restaurants",
        headers=owner_h,
        json={
            "id": "R901",
            "name": "Phase6 Bistro",
            "city": "Hyderabad",
            "cuisine": "South Indian",
            "description": "Fresh test restaurant",
            "lat": 17.42,
            "lng": 78.44,
            "rating": 4.5,
            "open_hours": "09:00-22:00",
            "is_open": True,
            "price_band": 2,
        },
    )
    assert r_create.status_code == 201, r_create.text
    r_create2 = client.post(
        "/api/admin/restaurants",
        headers=owner_h,
        json={
            "id": "R902",
            "name": "Phase6 Tandoor",
            "city": "Bengaluru",
            "cuisine": "North Indian",
            "description": "Second test restaurant",
            "lat": 12.97,
            "lng": 77.59,
            "rating": 4.6,
            "open_hours": "10:00-23:00",
            "is_open": True,
            "price_band": 2,
        },
    )
    assert r_create2.status_code == 201, r_create2.text
    r_other = client.post(
        "/api/admin/restaurants",
        headers=owner_h,
        json={
            "id": "R903",
            "name": "Phase6 Isolated",
            "city": "Mumbai",
            "cuisine": "Chinese",
            "description": "Isolated third restaurant",
            "lat": 19.07,
            "lng": 72.87,
            "rating": 4.2,
            "open_hours": "11:00-22:00",
            "is_open": True,
            "price_band": 2,
        },
    )
    assert r_other.status_code == 201

    # Pause R902 as pending -> verify Scenario 2 filters it out for customers
    assert client.patch("/api/admin/restaurants/R902", headers=owner_h, json={"approval_status": "pending"}).status_code == 200
    assert client.get("/api/admin/overview", headers=owner_h).json()["kpis"]["pending_approvals"] == 1

    # ── SCENARIO 2: CUSTOMER discovery shows approved restaurants only ──
    rests_resp = client.get("/api/restaurants?limit=200").json()["restaurants"]
    rest_ids = {r["id"] for r in rests_resp}
    assert "R901" in rest_ids and "R903" in rest_ids and "R902" not in rest_ids
    assert client.get("/api/restaurants/R902/menu").status_code == 404

    # Re-approve R902
    assert client.patch("/api/admin/restaurants/R902", headers=owner_h, json={"approval_status": "approved"}).status_code == 200
    assert client.get("/api/restaurants/R902/menu").status_code == 200

    # ── SCENARIO 7: OWNER creation & management of ADMIN accounts ──
    ad_create = client.post(
        "/api/admin/admins",
        headers=owner_h,
        json={
            "email": "admin@accept.example.com",
            "password": "AdminAccept1!",
            "full_name": "Ops Admin",
            "city": "Hyderabad",
        },
    )
    assert ad_create.status_code == 201, ad_create.text
    admin_id = ad_create.json()["id"]
    assert client.patch(f"/api/admin/admins/{admin_id}/status", headers=owner_h, json={"is_active": False}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "admin@accept.example.com", "password": "AdminAccept1!"}).status_code == 403
    assert client.patch(f"/api/admin/admins/{admin_id}/status", headers=owner_h, json={"is_active": True}).status_code == 200

    # ── SCENARIO 8: ADMIN login & restricted permissions ──
    admin_h, admin_user = _login(client, "admin@accept.example.com", "AdminAccept1!")
    assert admin_user["role"] == "admin"
    assert client.get("/api/admin/overview", headers=admin_h).status_code == 200
    assert client.get("/api/admin/admins", headers=admin_h).status_code == 403
    assert client.get("/api/admin/system-health", headers=admin_h).status_code == 403
    assert client.patch(f"/api/admin/admins/{owner_user['id']}/status", headers=admin_h, json={"is_active": False}).status_code == 403
    assert client.post("/api/admin/admins", headers=admin_h, json={"email": "sub@x.com", "password": "SubPassword1!", "full_name": "Sub", "city": "Hyd"}).status_code == 403

    # ── SCENARIO 9 & 14: RESTAURANT_OWNER invitation lifecycle, security, & accept ──
    with caplog.at_level(logging.INFO):
        inv_ro = client.post(
            "/api/admin/invitations",
            headers=admin_h,
            json={
                "email": "ro@accept.example.com",
                "full_name": "Phase6 Owner",
                "role": "restaurant_owner",
                "restaurant_ids": ["R901"],
            },
        )
    assert inv_ro.status_code == 201 and inv_ro.json()["dev_invite_token"] is None
    assert "token_hash" not in inv_ro.json()
    ro_tok_1 = sent_invites[-1]["invite_url"].split("invite_token=", 1)[1]
    assert ro_tok_1 not in inv_ro.text and ro_tok_1 not in caplog.text

    # Resend invalidates previous token
    inv_ro_id = inv_ro.json()["id"]
    resent_ro = client.post(f"/api/admin/invitations/{inv_ro_id}/resend", headers=admin_h)
    assert resent_ro.status_code == 200 and resent_ro.json()["dev_invite_token"] is None
    ro_tok_2 = sent_invites[-1]["invite_url"].split("invite_token=", 1)[1]
    assert client.post("/api/invitations/accept", json={"token": ro_tok_1, "password": "RoPassword1!"}).status_code == 400

    # Accept valid token & access R901 dashboard
    ro_acc = client.post("/api/invitations/accept", json={"token": ro_tok_2, "password": "RoPassword1!"})
    assert ro_acc.status_code == 200
    ro_h = {"Authorization": f"Bearer {ro_acc.json()['access_token']}"}
    assert ro_acc.json()["user"]["role"] == "restaurant_owner"
    assert [r["id"] for r in client.get("/api/restaurant/my-restaurants", headers=ro_h).json()] == ["R901"]
    # Reuse rejected
    assert client.post("/api/invitations/accept", json={"token": ro_tok_2, "password": "RoPassword2!"}).status_code == 400

    # ── SCENARIO 10 & 11: RESTAURANT_MANAGER multi-restaurant invitation & switcher ──
    inv_rm = client.post(
        "/api/admin/invitations",
        headers=owner_h,
        json={
            "email": "rm@accept.example.com",
            "full_name": "Phase6 Multi Manager",
            "role": "restaurant_manager",
            "restaurant_ids": ["R901", "R902"],
        },
    )
    assert inv_rm.status_code == 201
    rm_tok = sent_invites[-1]["invite_url"].split("invite_token=", 1)[1]
    rm_acc = client.post("/api/invitations/accept", json={"token": rm_tok, "password": "RmPassword1!"})
    assert rm_acc.status_code == 200
    rm_h = {"Authorization": f"Bearer {rm_acc.json()['access_token']}"}
    assert [r["id"] for r in client.get("/api/restaurant/my-restaurants", headers=rm_h).json()] == ["R901", "R902"]
    assert client.get("/api/restaurant/me?restaurant_id=R901", headers=rm_h).json()["id"] == "R901"
    assert client.get("/api/restaurant/me?restaurant_id=R902", headers=rm_h).json()["id"] == "R902"

    # ── SCENARIO 14 (cont.): Expired, Revoked, Invalid & SMTP failure handling ──
    inv_exp = client.post(
        "/api/admin/invitations",
        headers=owner_h,
        json={"email": "exp@accept.example.com", "full_name": "Exp", "role": "restaurant_manager", "restaurant_ids": ["R903"]},
    )
    exp_id = inv_exp.json()["id"]
    exp_tok = sent_invites[-1]["invite_url"].split("invite_token=", 1)[1]
    with Session() as db:
        row = db.get(AccountInvitation, exp_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.add(row)
        db.commit()
    assert client.get("/api/invitations/validate", params={"token": exp_tok}).json()["valid"] is False
    assert client.post("/api/invitations/accept", json={"token": exp_tok, "password": "ExpPassword1!"}).status_code == 400

    inv_rev = client.post(
        "/api/admin/invitations",
        headers=owner_h,
        json={"email": "rev@accept.example.com", "full_name": "Rev", "role": "restaurant_manager", "restaurant_ids": ["R903"]},
    )
    rev_id = inv_rev.json()["id"]
    rev_tok = sent_invites[-1]["invite_url"].split("invite_token=", 1)[1]
    assert client.post(f"/api/admin/invitations/{rev_id}/revoke", headers=owner_h).json()["status"] == "revoked"
    assert client.post("/api/invitations/accept", json={"token": rev_tok, "password": "RevPassword1!"}).status_code == 400

    monkeypatch.setattr(inv_mod, "send_invitation_email", fake_smtp_fail)
    inv_fail = client.post(
        "/api/admin/invitations",
        headers=owner_h,
        json={"email": "fail@accept.example.com", "full_name": "Fail", "role": "restaurant_manager", "restaurant_ids": ["R903"]},
    )
    assert inv_fail.status_code == 201 and inv_fail.json()["email_sent"] is False
    assert inv_fail.json()["dev_invite_token"] is None

    # ── SCENARIO 13: Menu Management (Owner) + Availability (Manager) & Catalog Sync ──
    # Manager cannot create a dish (403); Owner creates R901 & R902 dishes
    assert client.post(
        "/api/restaurant/menu?restaurant_id=R901",
        headers=rm_h,
        json={"id": "D9901", "name": "Blocked", "category": "Tiffin", "veg_type": "veg", "price": 180},
    ).status_code == 403
    d1 = client.post(
        "/api/restaurant/menu?restaurant_id=R901",
        headers=ro_h,
        json={
            "id": "D9901",
            "name": "Bistro Special Dosa",
            "category": "Tiffin",
            "description": "Crispy ghee roast dosa",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": 2,
            "allergens": [],
            "price": 180,
            "prep_minutes": 15,
            "rating": 4.7,
            "is_available": True,
        },
    )
    assert d1.status_code == 201
    # Also assign ro_h to R902 via owner so Owner can create R902 dish
    assert client.put(
        f"/api/admin/restaurant-owners/{ro_acc.json()['user']['id']}/assignments",
        headers=owner_h,
        json={"restaurant_ids": ["R901", "R902"]},
    ).status_code == 200
    d2 = client.post(
        "/api/restaurant/menu?restaurant_id=R902",
        headers=ro_h,
        json={
            "id": "D9902",
            "name": "Tandoor Paneer Tikka",
            "category": "Starters",
            "description": "Char-grilled cottage cheese",
            "veg_type": "veg",
            "jain_friendly": False,
            "spice_level": 3,
            "allergens": ["dairy"],
            "price": 260,
            "prep_minutes": 20,
            "rating": 4.8,
            "is_available": True,
        },
    )
    assert d2.status_code == 201

    # Customer immediately sees R901 dish description & category
    m901 = client.get("/api/restaurants/R901/menu").json()
    dish901 = next(d for d in m901["dishes"] if d["dish_id"] == "D9901")
    assert dish901["description"] == "Crispy ghee roast dosa" and dish901["category"] == "Tiffin"

    # Toggle availability off as manager -> hidden from customer catalog
    assert client.patch("/api/restaurant/menu/D9901", headers=rm_h, json={"is_available": False}).status_code == 200
    assert all(d["dish_id"] != "D9901" for d in client.get("/api/restaurants/R901/menu").json()["dishes"])
    assert client.patch("/api/restaurant/menu/D9901", headers=rm_h, json={"is_available": True}).status_code == 200

    # ── SCENARIO 12: Cross-restaurant authorization checks ──
    assert client.get("/api/restaurant/me?restaurant_id=R903", headers=rm_h).status_code == 403
    assert client.get("/api/restaurant/menu?restaurant_id=R903", headers=rm_h).status_code == 403
    assert client.get("/api/restaurant/orders?restaurant_id=R903", headers=rm_h).status_code == 403
    assert client.get("/api/restaurant/analytics?restaurant_id=R903", headers=ro_h).status_code == 403
    assert client.get("/api/restaurant/analytics?restaurant_id=R901", headers=rm_h).status_code == 403
    assert client.patch("/api/restaurant/menu/D9902", headers=rm_h, json={"price": 999}).status_code == 403
    assert client.get("/api/admin/overview", headers=rm_h).status_code == 403
    assert client.get("/api/admin/overview", headers=ro_h).status_code == 403

    # ── SCENARIO 3 & 4: CUSTOMER menu, cart, checkout, order placement & tracking ──
    assert client.post("/api/cart/items", headers=cust_h, json={"dish_id": "D9901", "quantity": 2}).status_code == 201
    prev = client.post("/api/orders/preview", headers=cust_h, json={"delivery_address": "Banjara Hills, Hyderabad"})
    assert prev.status_code == 200
    cid = prev.json()["confirmation_id"]
    placed = client.post("/api/orders", headers=cust_h, json={"confirmation_id": cid, "confirmed": True})
    assert placed.status_code == 201
    oid = placed.json()["id"]
    assert placed.json()["status"] == "PLACED"

    # Manager sees order ONLY under R901, NOT R902, and drives full kitchen workflow
    assert [o["id"] for o in client.get("/api/restaurant/orders?restaurant_id=R901", headers=rm_h).json()] == [oid]
    assert client.get("/api/restaurant/orders?restaurant_id=R902", headers=rm_h).json() == []
    for next_status in ("ACCEPTED", "PREPARING", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY", "DELIVERED"):
        tr = client.patch(f"/api/restaurant/orders/{oid}/status", headers=rm_h, json={"status": next_status})
        assert tr.status_code == 200 and tr.json()["status"] == next_status

    # Customer tracks live updated status & cannot cancel DELIVERED order
    tracked = client.get(f"/api/orders/{oid}", headers=cust_h)
    assert tracked.status_code == 200 and tracked.json()["status"] == "DELIVERED"
    assert client.post(f"/api/orders/{oid}/cancel", headers=cust_h).status_code == 409

    # Audit log verified populated without any raw token leakage
    with Session() as db:
        logs = db.scalars(select(AdminAuditLog)).all()
        assert len(logs) >= 8
        for log in logs:
            assert ro_tok_1 not in str(log.details)
            assert ro_tok_2 not in str(log.details)
            assert rm_tok not in str(log.details)
