"""Create the initial OWNER account safely using environment variables.

Usage (PowerShell):
  $env:OWNER_EMAIL="owner@example.com"
  $env:OWNER_PASSWORD="YourStrongOwnerPassword1!"
  python -m app.init_owner

Security guarantees:
- Never hardcodes credentials.
- Hashes password securely using bcrypt.
- Never overwrites existing customer or admin accounts.
- Never exposed as a public HTTP endpoint.
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import select

from app.database import SessionLocal, init_db
from app.models.user import User
from app.security import hash_password


def main() -> None:
    email = os.environ.get("OWNER_EMAIL", "").strip().lower()
    password = os.environ.get("OWNER_PASSWORD", "")
    full_name = os.environ.get("OWNER_NAME", "Twiggy Owner").strip() or "Twiggy Owner"
    city = os.environ.get("OWNER_CITY", "Bengaluru").strip() or "Bengaluru"

    if not email:
        print("Error: OWNER_EMAIL environment variable is required.", file=sys.stderr)
        sys.exit(1)
    if "@" not in email or "." not in email.split("@", 1)[1]:
        print("Error: OWNER_EMAIL must be a valid email address.", file=sys.stderr)
        sys.exit(1)
    if len(password) < 10:
        print("Error: OWNER_PASSWORD (min 10 characters) is required.", file=sys.stderr)
        sys.exit(1)

    init_db()
    with SessionLocal() as db:
        existing_owner = db.scalar(select(User).where(User.role == "owner"))
        if existing_owner is not None:
            if existing_owner.email == email:
                print(
                    f"Owner account '{email}' already exists. No changes were made.",
                    file=sys.stderr,
                )
                sys.exit(0)
            print(
                f"Refusing to create a second OWNER account: an OWNER account "
                f"('{existing_owner.email}') already exists in this database.",
                file=sys.stderr,
            )
            sys.exit(1)

        existing = db.scalar(select(User).where(User.email == email))
        if existing is not None:
            print(
                f"Refusing to overwrite existing '{existing.role}' account '{email}'. "
                "Use a dedicated email for the OWNER account.",
                file=sys.stderr,
            )
            sys.exit(1)

        owner = User(
            email=email,
            password_hash=hash_password(password),
            full_name=full_name,
            city=city,
            diet="veg",
            allergens=[],
            role="owner",
            is_eval_user=False,
        )
        db.add(owner)
        db.commit()
        print(f"Created OWNER account '{email}' with role='owner'.")


if __name__ == "__main__":
    main()
