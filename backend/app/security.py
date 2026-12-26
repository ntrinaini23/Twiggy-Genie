import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import bcrypt
import jwt

from app.config import get_settings

logger = logging.getLogger(__name__)

_PLACEHOLDER_SECRETS = {"", "CHANGE_ME_TO_A_STRONG_RANDOM_SECRET"}
_EPHEMERAL_DEV_SECRET: str | None = None


def get_jwt_secret() -> str:
    """Return the configured JWT signing secret.

    - Production MUST provide a strong non-placeholder JWT_SECRET_KEY.
    - Development/test environments without a configured secret receive a
      process-ephemeral random secret (never a hardcoded string).
    """
    global _EPHEMERAL_DEV_SECRET
    settings = get_settings()
    configured = settings.jwt_secret_key.strip()

    if configured not in _PLACEHOLDER_SECRETS:
        return configured

    if settings.app_env.strip().lower() == "production":
        raise RuntimeError(
            "JWT_SECRET_KEY must be set to a strong random value in production."
        )

    if _EPHEMERAL_DEV_SECRET is None:
        _EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)
        logger.warning(
            "JWT_SECRET_KEY is not set; using an ephemeral random secret for this process. "
            "Set JWT_SECRET_KEY in .env for persistent tokens across restarts."
        )
    return _EPHEMERAL_DEV_SECRET


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    password_bytes = password.encode("utf-8")
    if len(password_bytes) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes.")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def hash_unusable_password() -> str:
    """Generate a random bcrypt hash for non-interactive evaluation accounts."""
    return hash_password(secrets.token_urlsafe(32))


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        password_bytes = plain_password.encode("utf-8")
        if len(password_bytes) > 72:
            return False
        return bcrypt.checkpw(password_bytes, password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(
    subject: str,
    extra_claims: dict[str, Any] | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )

    payload: dict[str, Any] = {
        "sub": subject,
        "type": "access",
        "jti": str(uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if extra_claims:
        for key, value in extra_claims.items():
            if key not in {"sub", "type", "jti", "iat", "exp"}:
                payload[key] = value

    return jwt.encode(payload, get_jwt_secret(), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate JWT signature, expiration, and required claims."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        get_jwt_secret(),
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "exp", "iat"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type.")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise jwt.InvalidTokenError("Token subject is missing.")
    return payload
