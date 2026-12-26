"""Create or promote an admin user safely using environment variables.

Usage (PowerShell):
  $env:ADMIN_EMAIL="admin@example.com"
  $env:ADMIN_PASSWORD="your-strong-password"
  python -m app.init_admin
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import select

from app.database import SessionLocal, init_db
from app.models.user import User
from app.security import hash_password


def main() -> None:
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
    full_name = os.environ.get("ADMIN_NAME", "Twiggy Admin").strip() or "Twiggy Admin"
    city = os.environ.get("ADMIN_CITY", "Bengaluru").strip() or "Bengaluru"

    if not email:
        print("Error: ADMIN_EMAIL environment variable is required.", file=sys.stderr)
        sys.exit(1)

    init_db()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            if user.role == "owner":
                print(
                    f"Refusing to demote existing OWNER account '{email}' to admin.",
                    file=sys.stderr,
                )
                sys.exit(1)
            user.role = "admin"
            if password:
                if len(password) < 8:
                    print("Error: ADMIN_PASSWORD must be at least 8 characters.", file=sys.stderr)
                    sys.exit(1)
                user.password_hash = hash_password(password)
            db.add(user)
            db.commit()
            print(f"Promoted existing user '{email}' to role='admin'.")
            return

        if len(password) < 8:
            print("Error: ADMIN_PASSWORD (min 8 chars) is required to create a new admin.", file=sys.stderr)
            sys.exit(1)

        admin = User(
            email=email,
            password_hash=hash_password(password),
            full_name=full_name,
            city=city,
            diet="veg",
            allergens=[],
            role="admin",
            is_eval_user=False,
        )
        db.add(admin)
        db.commit()
        print(f"Created admin user '{email}' with role='admin'.")


if __name__ == "__main__":
    main()
