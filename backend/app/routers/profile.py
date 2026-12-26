from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.auth import ProfileUpdateRequest
from app.schemas.user import UserRead

router = APIRouter(prefix="/api/profile", tags=["profile"])

_ALLOWED_PROFILE_FIELDS = {
    "full_name",
    "address",
    "city",
    "diet",
    "allergens",
    "default_budget",
    "lat",
    "lng",
}


@router.get("", response_model=UserRead, status_code=status.HTTP_200_OK)
def get_profile(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserRead:
    """Return the authenticated user's dietary profile."""
    return UserRead.model_validate(current_user)


@router.put("", response_model=UserRead, status_code=status.HTTP_200_OK)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> UserRead:
    """Update only allowlisted dietary profile fields for the authenticated user."""
    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        if field_name not in _ALLOWED_PROFILE_FIELDS:
            continue
        # Do not overwrite non-nullable columns with None if sent explicitly.
        if field_name in {"full_name", "city", "diet", "allergens"} and value is None:
            continue
        setattr(current_user, field_name, value)

    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return UserRead.model_validate(current_user)
