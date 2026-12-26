"""Reusable, guarded CLI helper to safely update the single platform OWNER email.

Usage (PowerShell):
  # 1. Dry-run (validates only; no backup or database write):
  Set-Location backend
  python -m app.update_owner_email --new-email "owner+admin@gmail.com" --dry-run

  # 2. Apply interactively (prompts for explicit confirmation):
  python -m app.update_owner_email --new-email "owner+admin@gmail.com"

  # Or pass the email via environment variable:
  $env:NEW_OWNER_EMAIL="owner+admin@gmail.com"
  python -m app.update_owner_email --dry-run
  python -m app.update_owner_email
  Remove-Item Env:NEW_OWNER_EMAIL

Safety guarantees:
- Never hardcodes any email address.
- Never modifies CUSTOMER, ADMIN, restaurant_owner, or restaurant_manager accounts.
- Never changes passwords, password hashes, roles, permissions, or account IDs.
- Creates a unique timestamped SQLite backup before any write (never overwrites).
- Updates strictly users.email and users.updated_at in a single atomic transaction
  with rollback on any failure.
- Never prints passwords, password hashes, or secrets.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings

CONFIRM_PHRASE = "UPDATE OWNER EMAIL"
_EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")


class OwnerEmailUpdateError(RuntimeError):
    """Raised when validation or safety checks fail without corrupting data."""


@dataclass(frozen=True)
class UpdateResult:
    status: str  # "dry_run" | "unchanged" | "updated"
    owner_id: str
    old_email: str
    new_email: str
    role: str
    is_active: bool
    other_accounts_count: int
    other_accounts_unchanged: bool
    fk_violations: int
    backup_path: str | None = None


def validate_email_format(raw_email: str) -> str:
    """Normalize and validate an email address."""
    cleaned = (raw_email or "").strip().lower()
    if not cleaned:
        raise OwnerEmailUpdateError("New OWNER email is required (--new-email or NEW_OWNER_EMAIL).")
    if len(cleaned) > 255 or " " in cleaned or ".." in cleaned or not _EMAIL_RE.match(cleaned):
        raise OwnerEmailUpdateError(f"Invalid email format: '{cleaned}'.")
    local, domain = cleaned.split("@", 1)
    if not local or domain.startswith(".") or domain.endswith(".") or "." not in domain:
        raise OwnerEmailUpdateError(f"Invalid email format: '{cleaned}'.")
    return cleaned


def resolve_default_sqlite_path() -> Path:
    """Resolve the configured SQLite database file path from application settings."""
    url = get_settings().resolved_database_url
    prefix = "sqlite:///"
    if not url.startswith(prefix) or url == "sqlite:///:memory:":
        raise OwnerEmailUpdateError(
            "Configured DATABASE_URL is not a file-backed SQLite database; specify --db-path."
        )
    return Path(url[len(prefix) :]).resolve()


def create_timestamped_backup(db_path: Path, backup_dir: Path | None = None) -> Path:
    """Create a unique timestamped copy of db_path without ever overwriting an existing file."""
    target_dir = (backup_dir or db_path.parent).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    candidate = target_dir / f"{db_path.name}.pre_owner_email_{ts}.bak"
    counter = 1
    while candidate.exists():
        candidate = target_dir / f"{db_path.name}.pre_owner_email_{ts}_{counter}.bak"
        counter += 1
    shutil.copy2(db_path, candidate)
    if not candidate.exists() or candidate.stat().st_size != db_path.stat().st_size:
        raise OwnerEmailUpdateError("Backup verification failed; aborting before any database write.")
    return candidate


def _other_accounts_digest(cur: sqlite3.Cursor, owner_id: str) -> tuple[int, str]:
    rows = cur.execute(
        """
        SELECT id, email, password_hash, full_name, diet, allergens, city,
               default_budget, address, lat, lng, role, is_active, is_eval_user,
               created_at, updated_at
        FROM users
        WHERE id != ?
        ORDER BY id ASC
        """,
        (owner_id,),
    ).fetchall()
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    return len(rows), digest


def _inspect_owner_and_collision(
    cur: sqlite3.Cursor,
    new_email: str,
) -> tuple[tuple[str, str, str, int, str], int]:
    """Validate single OWNER existence and email uniqueness.

    Returns ((id, email, role, is_active, password_hash), other_accounts_count).
    Note: password_hash is kept strictly in memory for equality assertion only and never printed.
    """
    tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "users" not in tables:
        raise OwnerEmailUpdateError("Database does not contain a 'users' table.")

    owners = cur.execute(
        "SELECT id, email, role, is_active, password_hash FROM users WHERE role = 'owner'"
    ).fetchall()
    if len(owners) == 0:
        raise OwnerEmailUpdateError("No OWNER account (role='owner') was found in the database.")
    if len(owners) > 1:
        raise OwnerEmailUpdateError(
            f"Expected exactly 1 OWNER account, found {len(owners)}. Aborting safely."
        )

    owner_row = owners[0]
    owner_id, current_email, _role, _is_active, _pw_hash = owner_row

    collision = cur.execute(
        "SELECT role FROM users WHERE lower(email) = ? AND id != ?",
        (new_email, owner_id),
    ).fetchone()
    if collision is not None:
        raise OwnerEmailUpdateError(
            f"Email '{new_email}' is already assigned to another account (role='{collision[0]}'). "
            "Existing accounts will not be modified."
        )

    other_count = cur.execute("SELECT COUNT(*) FROM users WHERE id != ?", (owner_id,)).fetchone()[0]
    return owner_row, int(other_count)


def update_owner_email(
    *,
    db_path: Path,
    new_email: str,
    dry_run: bool = False,
    assume_yes: bool = False,
    backup_dir: Path | None = None,
    confirm_fn: Callable[[str], str] | None = None,
    post_update_hook: Callable[[sqlite3.Cursor], None] | None = None,
) -> UpdateResult:
    """Safely inspect or update the single platform OWNER email.

    `post_update_hook` exists solely so automated tests can inject a failure
    inside the transaction to verify rollback behavior.
    """
    normalized_email = validate_email_format(new_email)
    resolved_db = Path(db_path).resolve()
    if not resolved_db.exists() or not resolved_db.is_file():
        raise OwnerEmailUpdateError(f"SQLite database file not found: '{resolved_db}'.")

    # Phase 1: strictly read-only inspection & validation.
    ro_conn = sqlite3.connect(f"file:{resolved_db.as_posix()}?mode=ro", uri=True)
    try:
        ro_cur = ro_conn.cursor()
        (owner_id, current_email, role, is_active, _pw_hash), other_count = (
            _inspect_owner_and_collision(ro_cur, normalized_email)
        )
        fk_violations_ro = len(ro_cur.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        ro_conn.close()

    if (current_email or "").strip().lower() == normalized_email:
        return UpdateResult(
            status="unchanged",
            owner_id=owner_id,
            old_email=current_email,
            new_email=normalized_email,
            role=role,
            is_active=bool(is_active),
            other_accounts_count=other_count,
            other_accounts_unchanged=True,
            fk_violations=fk_violations_ro,
            backup_path=None,
        )

    if dry_run:
        return UpdateResult(
            status="dry_run",
            owner_id=owner_id,
            old_email=current_email,
            new_email=normalized_email,
            role=role,
            is_active=bool(is_active),
            other_accounts_count=other_count,
            other_accounts_unchanged=True,
            fk_violations=fk_violations_ro,
            backup_path=None,
        )

    # Phase 2: explicit confirmation required before backup or write.
    if not assume_yes:
        if confirm_fn is None:
            if not sys.stdin.isatty():
                raise OwnerEmailUpdateError(
                    f"Confirmation required. Re-run interactively or pass --yes after reviewing --dry-run."
                )
            confirm_fn = input
        answer = confirm_fn(
            f"Type '{CONFIRM_PHRASE}' to change OWNER ({owner_id}) email "
            f"from '{current_email}' to '{normalized_email}': "
        ).strip()
        if answer != CONFIRM_PHRASE:
            raise OwnerEmailUpdateError("Confirmation cancelled. No backup or database changes were made.")

    # Phase 3: timestamped non-overwriting backup before any DB modification.
    backup_path = create_timestamped_backup(resolved_db, backup_dir=backup_dir)

    # Phase 4: single atomic transaction with full pre/post invariant checks.
    conn = sqlite3.connect(str(resolved_db), isolation_level=None)
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("BEGIN IMMEDIATE")

        (pre_id, _pre_email, pre_role, pre_active, pre_pw_hash), _ = _inspect_owner_and_collision(
            cur, normalized_email
        )
        pre_other_count, pre_other_digest = _other_accounts_digest(cur, pre_id)

        updated_at = datetime.now(timezone.utc).isoformat()
        cur.execute(
            "UPDATE users SET email = ?, updated_at = ? WHERE id = ? AND role = 'owner'",
            (normalized_email, updated_at, pre_id),
        )
        if cur.rowcount != 1:
            raise OwnerEmailUpdateError(f"Expected to update exactly 1 OWNER row, updated {cur.rowcount}.")

        if post_update_hook is not None:
            post_update_hook(cur)

        # In-transaction verification before COMMIT.
        owners_after = cur.execute(
            "SELECT id, email, role, is_active, password_hash FROM users WHERE role = 'owner'"
        ).fetchall()
        if len(owners_after) != 1:
            raise OwnerEmailUpdateError(
                f"Post-update check failed: found {len(owners_after)} OWNER accounts."
            )
        post_id, post_email, post_role, post_active, post_pw_hash = owners_after[0]
        if (
            post_id != pre_id
            or post_email != normalized_email
            or post_role != pre_role
            or post_active != pre_active
            or post_pw_hash != pre_pw_hash
        ):
            raise OwnerEmailUpdateError("Post-update OWNER integrity check failed; rolling back.")

        post_other_count, post_other_digest = _other_accounts_digest(cur, post_id)
        if post_other_count != pre_other_count or post_other_digest != pre_other_digest:
            raise OwnerEmailUpdateError("Non-OWNER account modification detected; rolling back.")

        fk_violations = len(cur.execute("PRAGMA foreign_key_check").fetchall())
        if fk_violations != 0:
            raise OwnerEmailUpdateError(f"Foreign key violations detected ({fk_violations}); rolling back.")

        cur.execute("COMMIT")
        return UpdateResult(
            status="updated",
            owner_id=post_id,
            old_email=current_email,
            new_email=post_email,
            role=post_role,
            is_active=bool(post_active),
            other_accounts_count=post_other_count,
            other_accounts_unchanged=True,
            fk_violations=fk_violations,
            backup_path=str(backup_path),
        )
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def _format_report(res: UpdateResult) -> str:
    lines = [
        f"STATUS: {res.status.upper()}",
        f"OWNER_ID: {res.owner_id}",
        f"OLD_EMAIL: {res.old_email}",
        f"NEW_EMAIL: {res.new_email}",
        f"ROLE: {res.role}",
        f"IS_ACTIVE: {res.is_active}",
        f"OWNER_COUNT: 1",
        f"OTHER_ACCOUNTS_COUNT: {res.other_accounts_count}",
        f"OTHER_ACCOUNTS_UNCHANGED: {res.other_accounts_unchanged}",
        f"FK_CHECK_VIOLATIONS: {res.fk_violations}",
    ]
    if res.backup_path:
        lines.insert(1, f"BACKUP_FILE: {res.backup_path}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safely update the single platform OWNER account email."
    )
    parser.add_argument(
        "--new-email",
        default=None,
        help="New globally unique OWNER email (or set NEW_OWNER_EMAIL env var).",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="Optional explicit SQLite database path (defaults to DATABASE_URL setting).",
    )
    parser.add_argument(
        "--backup-dir",
        default=None,
        help="Optional directory for the timestamped backup file.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and report planned changes without creating a backup or writing to the DB.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip interactive confirmation prompt.",
    )
    args = parser.parse_args(argv)

    new_email = args.new_email if args.new_email is not None else os.environ.get("NEW_OWNER_EMAIL", "")
    try:
        db_path = Path(args.db_path) if args.db_path else resolve_default_sqlite_path()
        backup_dir = Path(args.backup_dir) if args.backup_dir else None
        result = update_owner_email(
            db_path=db_path,
            new_email=new_email,
            dry_run=args.dry_run,
            assume_yes=args.yes,
            backup_dir=backup_dir,
        )
    except OwnerEmailUpdateError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: Unexpected failure ({type(exc).__name__}). Database rolled back.", file=sys.stderr)
        return 1

    print(_format_report(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
