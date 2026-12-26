"""Isolated unit & safety tests for backend/app/update_owner_email.py.

Uses temporary SQLite databases in tmp_path exclusively — NEVER touches backend/twiggy_genie.db.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

from app.database import create_db_engine, init_db
from app.models import User
from app.security import hash_password
from app.update_owner_email import (
    CONFIRM_PHRASE,
    OwnerEmailUpdateError,
    main as cli_main,
    update_owner_email,
)


def _make_temp_db(tmp_path: Path, *, owner_count: int = 1) -> tuple[Path, dict[str, str]]:
    db_path = tmp_path / "temp_owner_test.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    ids: dict[str, str] = {}
    with Session() as db:
        for i in range(owner_count):
            owner = User(
                email=f"placeholder-owner-{i}@example.com" if i else "placeholder-owner@example.com",
                password_hash=hash_password("TempOwnerPass1!"),
                full_name=f"Owner {i}",
                city="Bengaluru",
                diet="veg",
                allergens=[],
                role="owner",
                is_active=True,
                is_eval_user=False,
            )
            db.add(owner)
            db.flush()
            ids[f"owner_{i}"] = owner.id

        cust = User(
            email="existing-customer@example.com",
            password_hash=hash_password("TempCustPass1!"),
            full_name="Existing Customer",
            city="Hyderabad",
            diet="veg",
            allergens=[],
            role="customer",
            is_active=True,
        )
        admin = User(
            email="existing-admin@example.com",
            password_hash=hash_password("TempAdminPass1!"),
            full_name="Existing Admin",
            city="Hyderabad",
            diet="veg",
            allergens=[],
            role="admin",
            is_active=True,
        )
        mgr = User(
            email="existing-mgr@example.com",
            password_hash=hash_password("TempMgrPass1!"),
            full_name="Existing Manager",
            city="Hyderabad",
            diet="veg",
            allergens=[],
            role="restaurant_manager",
            is_active=True,
        )
        db.add_all([cust, admin, mgr])
        db.flush()
        ids["customer"] = cust.id
        ids["admin"] = admin.id
        ids["manager"] = mgr.id
        db.commit()

    engine.dispose()
    return db_path, ids


def _read_users(db_path: Path) -> dict[str, tuple]:
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT id, email, role, is_active, password_hash FROM users ORDER BY id"
    ).fetchall()
    conn.close()
    return {r[0]: r for r in rows}


def test_invalid_email_rejected(tmp_path: Path):
    db_path, _ = _make_temp_db(tmp_path)
    for bad in ("", "not-an-email", "missing@domain", "two words@example.com", "a..b@example.com"):
        with pytest.raises(OwnerEmailUpdateError):
            update_owner_email(db_path=db_path, new_email=bad, dry_run=True)
    assert not list(tmp_path.glob("*.bak"))


def test_duplicate_email_rejected_without_modifying_accounts(tmp_path: Path):
    db_path, _ = _make_temp_db(tmp_path)
    before = _read_users(db_path)
    for taken in ("existing-customer@example.com", "EXISTING-ADMIN@example.com", "existing-mgr@example.com"):
        with pytest.raises(OwnerEmailUpdateError, match="already assigned"):
            update_owner_email(db_path=db_path, new_email=taken, assume_yes=True)
    assert _read_users(db_path) == before
    assert not list(tmp_path.glob("*.bak"))


def test_missing_owner_and_multiple_owners_rejected(tmp_path: Path):
    db_no_owner, _ = _make_temp_db(tmp_path / "none", owner_count=0)
    with pytest.raises(OwnerEmailUpdateError, match="No OWNER account"):
        update_owner_email(db_path=db_no_owner, new_email="fresh@example.com", dry_run=True)

    db_two_owners, _ = _make_temp_db(tmp_path / "multi", owner_count=2)
    with pytest.raises(OwnerEmailUpdateError, match="found 2"):
        update_owner_email(db_path=db_two_owners, new_email="fresh@example.com", dry_run=True)


def test_dry_run_and_declined_confirmation_make_zero_changes(tmp_path: Path, capsys):
    db_path, ids = _make_temp_db(tmp_path)
    before = _read_users(db_path)

    res = update_owner_email(db_path=db_path, new_email="new-owner+ops@gmail.com", dry_run=True)
    assert res.status == "dry_run"
    assert res.backup_path is None
    assert res.owner_id == ids["owner_0"]
    assert res.new_email == "new-owner+ops@gmail.com"
    assert _read_users(db_path) == before
    assert not list(tmp_path.glob("*.bak"))

    # Declined confirmation aborts cleanly with no backup or DB change
    with pytest.raises(OwnerEmailUpdateError, match="cancelled"):
        update_owner_email(
            db_path=db_path,
            new_email="new-owner+ops@gmail.com",
            confirm_fn=lambda _prompt: "NO",
        )
    assert _read_users(db_path) == before
    assert not list(tmp_path.glob("*.bak"))

    # CLI dry-run via env var never prints password hash
    exit_code = cli_main(["--db-path", str(db_path), "--new-email", "new-owner+ops@gmail.com", "--dry-run"])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "STATUS: DRY_RUN" in out
    assert "password_hash" not in out.lower()
    assert "$2b$" not in out


def test_successful_update_creates_unique_backup_and_preserves_everything_else(tmp_path: Path):
    db_path, ids = _make_temp_db(tmp_path)
    before = _read_users(db_path)

    res = update_owner_email(
        db_path=db_path,
        new_email="  RealOwner+Admin@Gmail.com  ",
        confirm_fn=lambda _prompt: CONFIRM_PHRASE,
    )
    assert res.status == "updated"
    assert res.backup_path is not None and Path(res.backup_path).exists()
    assert res.new_email == "realowner+admin@gmail.com"
    assert res.other_accounts_count == 3
    assert res.other_accounts_unchanged is True
    assert res.fk_violations == 0

    after = _read_users(db_path)
    # OWNER: ONLY email changed; id, role, is_active, and password_hash are identical
    oid = ids["owner_0"]
    assert after[oid][0] == before[oid][0]
    assert after[oid][1] == "realowner+admin@gmail.com"
    assert after[oid][2] == before[oid][2] == "owner"
    assert after[oid][3] == before[oid][3] == 1
    assert after[oid][4] == before[oid][4]

    # All non-OWNER accounts completely untouched
    for k in ("customer", "admin", "manager"):
        uid = ids[k]
        assert after[uid] == before[uid]

    # Running again with same email is a safe no-op without overwriting prior backup
    first_backup = res.backup_path
    res2 = update_owner_email(db_path=db_path, new_email="realowner+admin@gmail.com", assume_yes=True)
    assert res2.status == "unchanged"
    assert Path(first_backup).exists()

    # A subsequent real update creates a SECOND timestamped backup (never overwrites first)
    res3 = update_owner_email(db_path=db_path, new_email="realowner+v2@gmail.com", assume_yes=True)
    assert res3.status == "updated"
    assert res3.backup_path != first_backup
    assert Path(first_backup).exists() and Path(res3.backup_path).exists()


def test_rollback_on_failure_leaves_database_unchanged(tmp_path: Path):
    db_path, _ = _make_temp_db(tmp_path)
    before = _read_users(db_path)

    def boom(_cur: sqlite3.Cursor) -> None:
        raise RuntimeError("Simulated mid-transaction failure")

    with pytest.raises(RuntimeError, match="Simulated mid-transaction failure"):
        update_owner_email(
            db_path=db_path,
            new_email="rollback-test@example.com",
            assume_yes=True,
            post_update_hook=boom,
        )

    assert _read_users(db_path) == before
    # Backup still exists safely
    assert len(list(tmp_path.glob("*.bak"))) == 1
