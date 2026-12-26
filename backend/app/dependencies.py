from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)

VALID_USER_ROLES = frozenset(
    {"customer", "owner", "admin", "restaurant_owner", "restaurant_manager"}
)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Authenticate request via Bearer JWT and return the corresponding User.

    Never trusts any client-supplied user_id.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Missing or invalid Authorization Bearer header.")

    token = credentials.credentials.strip()
    if not token:
        raise _unauthorized("Empty Bearer token.")

    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Access token has expired.")
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid access token.")

    user_id = payload["sub"]
    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized("Authenticated user not found.")
    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact a platform administrator.",
        )
    # Authoritative check against the live DB role (never trust JWT role claims).
    if user.role not in VALID_USER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account role is invalid or unauthorized.",
        )

    return user


def require_customer(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated user whose live DB role is strictly 'customer'."""
    if current_user.role != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer access is required for this operation.",
        )
    return current_user


def require_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated user whose live DB role is 'admin' or 'owner'."""
    if current_user.role not in {"admin", "owner"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator or owner access is required.",
        )
    return current_user


def require_owner(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated user whose live DB role is strictly 'owner'."""
    if current_user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner access is required for this operation.",
        )
    return current_user


def require_restaurant_owner(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated user whose live DB role is 'restaurant_manager' or 'restaurant_owner'."""
    if current_user.role not in {"restaurant_owner", "restaurant_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Restaurant manager or owner access is required for this operation.",
        )
    return current_user


def require_restaurant_owner_only(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated user whose live DB role is strictly 'restaurant_owner'."""
    if current_user.role != "restaurant_owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Restaurant Owner access is required for this operation.",
        )
    return current_user


require_restaurant_staff = require_restaurant_owner


def get_optional_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User | None:
    """Return authenticated User if a Bearer token is sent, otherwise None.

    If an Authorization header IS provided, it must still be valid (returns 401 otherwise).
    """
    if credentials is None:
        return None
    return get_current_user(credentials, db)
