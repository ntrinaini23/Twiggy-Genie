"""Phase 5 tests: secure restaurant account invitations, SHA-256 token hashing,
expiry, single-use, revocation, resend invalidation, RBAC, duplicate handling,
SMTP failure honesty, and zero token leakage in production responses or logs.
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
from app.models import AccountInvitation, AdminAuditLog, Restaurant, RestaurantAssignment, User
from app.security import hash_password, verify_password
from app.seed.seed_db import seed_database


@pytest.fixture()
def inv_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_phase5_inv.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        db.add_all(
            [
                User(
                    email="p5-owner@example.com",
                    password_hash=hash_password("P5OwnerPass1!"),
                    full_name="P5 Owner",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="owner",
                ),
                User(
                    email="p5-admin@example.com",
                    password_hash=hash_password("P5AdminPass1!"),
                    full_name="P5 Admin",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="admin",
                ),
                User(
                    email="p5-cust@example.com",
                    password_hash=hash_password("P5Customer1!"),
                    full_name="P5 Customer",
                    city="Hyderabad",
                    diet="veg",
                    allergens=[],
                    role="customer",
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


def test_invitation_full_lifecycle_security_and_no_prod_leakage(inv_env, caplog):
    client, Session, monkeypatch = inv_env
    sent: list[dict] = []
    import app.routers.invitations as inv_mod

    def fake_send(**kwargs) -> bool:
        sent.append(kwargs)
        return True

    monkeypatch.setattr(inv_mod, "send_invitation_email", fake_send)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_FRONTEND_URL", "https://app.twiggy.example.com")
    get_settings.cache_clear()

    oh = _login(client, "p5-owner@example.com", "P5OwnerPass1!")
    ah = _login(client, "p5-admin@example.com", "P5AdminPass1!")
    ch = _login(client, "p5-cust@example.com", "P5Customer1!")

    # Unauthorized invitation creation
    assert client.post(
        "/api/admin/invitations",
        json={"email": "x@example.com", "full_name": "X", "role": "restaurant_manager", "restaurant_ids": ["R001"]},
    ).status_code == 401
    assert client.post(
        "/api/admin/invitations",
        headers=ch,
        json={"email": "x@example.com", "full_name": "X", "role": "restaurant_manager", "restaurant_ids": ["R001"]},
    ).status_code == 403

    # Reject invalid role, empty restaurants, unknown restaurant, existing email
    assert client.post(
        "/api/admin/invitations",
        headers=ah,
        json={"email": "bad@example.com", "full_name": "Bad", "role": "owner", "restaurant_ids": ["R001"]},
    ).status_code == 422
    assert client.post(
        "/api/admin/invitations",
        headers=ah,
        json={"email": "bad@example.com", "full_name": "Bad", "role": "restaurant_manager", "restaurant_ids": []},
    ).status_code == 422
    assert client.post(
        "/api/admin/invitations",
        headers=ah,
        json={"email": "bad@example.com", "full_name": "Bad", "role": "restaurant_manager", "restaurant_ids": ["R9999"]},
    ).status_code == 404
    assert client.post(
        "/api/admin/invitations",
        headers=ah,
        json={"email": "p5-cust@example.com", "full_name": "Dup", "role": "restaurant_manager", "restaurant_ids": ["R001"]},
    ).status_code == 409

    # Create valid multi-restaurant invitation in production mode -> NO token leakage!
    with caplog.at_level(logging.INFO):
        res = client.post(
            "/api/admin/invitations",
            headers=ah,
            json={
                "email": "newmgr@example.com",
                "full_name": "New Manager",
                "role": "restaurant_manager",
                "restaurant_ids": ["R001", "R010"],
            },
        )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["email_sent"] is True
    assert body["dev_invite_token"] is None
    assert "token_hash" not in body
    assert body["status"] == "pending"
    inv_id = body["id"]

    # Extract raw token from mocked email delivery; verify it never leaked in API/DB/logs/audit
    assert len(sent) == 1
    assert sent[0]["invite_url"].startswith("https://app.twiggy.example.com/restaurant/login?invite_token=")
    first_token = sent[0]["invite_url"].split("invite_token=", 1)[1]
    assert first_token not in res.text
    assert first_token not in caplog.text

    with Session() as db:
        inv_row = db.get(AccountInvitation, inv_id)
        assert inv_row is not None
        assert inv_row.token_hash != first_token
        assert len(inv_row.token_hash) == 64
        for log_row in db.scalars(select(AdminAuditLog)).all():
            assert first_token not in str(log_row.details)

    # Duplicate active pending invitation rejected (409)
    assert client.post(
        "/api/admin/invitations",
        headers=oh,
        json={
            "email": "newmgr@example.com",
            "full_name": "Dup Pending",
            "role": "restaurant_manager",
            "restaurant_ids": ["R001"],
        },
    ).status_code == 409

    # Resend immediately invalidates first token and issues a new token (still hidden in prod)
    resent = client.post(f"/api/admin/invitations/{inv_id}/resend", headers=oh)
    assert resent.status_code == 200 and resent.json()["dev_invite_token"] is None
    second_token = sent[-1]["invite_url"].split("invite_token=", 1)[1]
    assert second_token != first_token

    val_old = client.get("/api/invitations/validate", params={"token": first_token}).json()
    assert val_old["valid"] is False and first_token not in str(val_old)
    assert client.post(
        "/api/invitations/accept",
        json={"token": first_token, "password": "StrongPassword1!"},
    ).status_code == 400

    # Weak password rejected
    assert client.post(
        "/api/invitations/accept",
        json={"token": second_token, "password": "weak"},
    ).status_code == 422

    # Valid token validates and accepts cleanly -> active multi-restaurant account + JWT
    val_ok = client.get("/api/invitations/validate", params={"token": second_token}).json()
    assert val_ok["valid"] is True and val_ok["role"] == "restaurant_manager"
    assert len(val_ok["restaurant_names"]) == 2

    acc = client.post(
        "/api/invitations/accept",
        json={"token": second_token, "password": "StrongPassword1!"},
    )
    assert acc.status_code == 200, acc.text
    mgr_headers = {"Authorization": f"Bearer {acc.json()['access_token']}"}
    assert acc.json()["user"]["role"] == "restaurant_manager"
    assert [r["id"] for r in client.get("/api/restaurant/my-restaurants", headers=mgr_headers).json()] == ["R001", "R010"]

    with Session() as db:
        u = db.scalar(select(User).where(User.email == "newmgr@example.com"))
        assert u is not None and verify_password("StrongPassword1!", u.password_hash)
        assert len(db.scalars(select(RestaurantAssignment).where(RestaurantAssignment.user_id == u.id)).all()) == 2

    # Reuse rejected (400)
    assert client.get("/api/invitations/validate", params={"token": second_token}).json()["valid"] is False
    assert client.post(
        "/api/invitations/accept",
        json={"token": second_token, "password": "AnotherPassword1!"},
    ).status_code == 400


def test_expired_revoked_and_smtp_failure_handling(inv_env):
    client, Session, monkeypatch = inv_env
    captured: list[str] = []
    import app.routers.invitations as inv_mod

    def fake_send_ok(**kwargs) -> bool:
        captured.append(kwargs["invite_url"].split("invite_token=", 1)[1])
        return True

    def fake_send_fail(**kwargs) -> bool:
        captured.append(kwargs["invite_url"].split("invite_token=", 1)[1])
        return False

    monkeypatch.setattr(inv_mod, "send_invitation_email", fake_send_ok)
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    oh = _login(client, "p5-owner@example.com", "P5OwnerPass1!")

    # Expired invitation
    r_exp = client.post(
        "/api/admin/invitations",
        headers=oh,
        json={
            "email": "exp@example.com",
            "full_name": "Expired User",
            "role": "restaurant_owner",
            "restaurant_ids": ["R002"],
        },
    )
    assert r_exp.status_code == 201
    exp_id = r_exp.json()["id"]
    exp_tok = captured[-1]
    with Session() as db:
        row = db.get(AccountInvitation, exp_id)
        row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.add(row)
        db.commit()

    val_exp = client.get("/api/invitations/validate", params={"token": exp_tok}).json()
    assert val_exp["valid"] is False and "expired" in (val_exp["reason"] or "").lower()
    assert client.post(
        "/api/invitations/accept",
        json={"token": exp_tok, "password": "StrongPassword1!"},
    ).status_code == 400
    assert client.get("/api/admin/invitations?status=expired", headers=oh).json()[0]["id"] == exp_id

    # Revoked invitation
    r_rev = client.post(
        "/api/admin/invitations",
        headers=oh,
        json={
            "email": "rev@example.com",
            "full_name": "Revoked User",
            "role": "restaurant_manager",
            "restaurant_ids": ["R003"],
        },
    )
    assert r_rev.status_code == 201
    rev_id = r_rev.json()["id"]
    rev_tok = captured[-1]
    assert client.post(f"/api/admin/invitations/{rev_id}/revoke", headers=oh).json()["status"] == "revoked"
    assert client.post(f"/api/admin/invitations/{rev_id}/resend", headers=oh).status_code == 409
    assert client.post(
        "/api/invitations/accept",
        json={"token": rev_tok, "password": "StrongPassword1!"},
    ).status_code == 400

    # SMTP failure reports email_sent=False honestly (never fakes success)
    monkeypatch.setattr(inv_mod, "send_invitation_email", fake_send_fail)
    r_smtp = client.post(
        "/api/admin/invitations",
        headers=oh,
        json={
            "email": "smtpfail@example.com",
            "full_name": "SMTP Fail User",
            "role": "restaurant_manager",
            "restaurant_ids": ["R004"],
        },
    )
    assert r_smtp.status_code == 201
    assert r_smtp.json()["email_sent"] is False
    assert r_smtp.json()["dev_invite_token"] is None
