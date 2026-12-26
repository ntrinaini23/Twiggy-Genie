import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models.user import PasswordResetToken, User
from app.services.email import send_password_reset_email
from app.schemas.auth import (
    AuthTokenResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    SignupRequest,
)
from app.schemas.user import UserRead
from app.security import (
    create_access_token,
    hash_password,
    hash_unusable_password,
    verify_password,
)

router = APIRouter(tags=["auth"])


@router.post(
    "/api/auth/signup",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def signup(
    payload: SignupRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    """Register a new user with a securely hashed password and return a JWT."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        address=payload.address,
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.default_budget,
        lat=payload.lat,
        lng=payload.lng,
        role="customer",
        is_eval_user=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        subject=user.id,
        extra_claims={"is_eval_user": False, "role": user.role},
    )
    return AuthTokenResponse(access_token=token, user=UserRead.model_validate(user))


@router.post(
    "/api/auth/login",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_200_OK,
)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    """Authenticate an existing user by email and password and issue a JWT."""
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact a platform administrator.",
        )

    token = create_access_token(
        subject=user.id,
        extra_claims={"is_eval_user": user.is_eval_user, "role": user.role},
    )
    return AuthTokenResponse(access_token=token, user=UserRead.model_validate(user))


@router.get(
    "/api/auth/me",
    response_model=UserRead,
    status_code=status.HTTP_200_OK,
)
def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserRead:
    """Return the currently authenticated user's profile."""
    return UserRead.model_validate(current_user)


@router.post(
    "/api/eval/token",
    response_model=EvalTokenResponse,
    status_code=status.HTTP_200_OK,
)
def create_eval_token(
    payload: EvalTokenRequest,
    db: Annotated[Session, Depends(get_db)],
) -> EvalTokenResponse:
    """Mandatory evaluation endpoint.

    Creates a fresh isolated user for every valid request and returns a Bearer JWT.
    """
    unique_id = uuid4().hex
    user = User(
        email=f"eval-{unique_id}@twiggy-genie.local",
        password_hash=hash_unusable_password(),
        full_name="Evaluation User",
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        default_budget=payload.budget,
        role="customer",
        is_eval_user=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        subject=user.id,
        extra_claims={"is_eval_user": True, "role": "customer"},
    )
    return EvalTokenResponse(token=token)


class PasswordResetRequestBody(BaseModel):
    email: EmailStr
    portal: Literal["main", "restaurant"] = "main"

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class PasswordResetRequestResponse(BaseModel):
    message: str
    email_sent: bool = False
    dev_reset_token: str | None = None


class PasswordResetValidateResponse(BaseModel):
    valid: bool
    reason: str | None = None


class PasswordResetConfirmBody(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=72)


class PasswordResetConfirmResponse(BaseModel):
    message: str


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _check_reset_token_record(db: Session, raw_token: str) -> tuple[PasswordResetToken | None, str | None]:
    token_hash = _hash_reset_token(raw_token.strip())
    record = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
    )
    if record is None:
        return None, "Invalid password reset token."
    if record.used_at is not None:
        return None, "This password reset token has already been used."
    exp = record.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        return None, "This password reset token has expired."
    return record, None


@router.post("/api/auth/password-reset/request", response_model=PasswordResetRequestResponse)
def request_password_reset(
    payload: PasswordResetRequestBody,
    db: Annotated[Session, Depends(get_db)],
) -> PasswordResetRequestResponse:
    """Issue a short-lived single-use password reset token (hashed at rest).

    Never reveals whether an email exists. Sends a reset link via SMTP when configured,
    and only exposes dev_reset_token in explicit development mode.
    """
    generic_msg = "If an account exists for this email, password reset instructions have been sent."
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or user.is_eval_user:
        return PasswordResetRequestResponse(message=generic_msg, email_sent=False)

    now = datetime.now(timezone.utc)
    # Invalidate any previously issued unused reset tokens for this user.
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )

    raw_token = secrets.token_urlsafe(32)
    ttl_minutes = settings.password_reset_ttl_minutes
    expires_at = now + timedelta(minutes=ttl_minutes)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_hash_reset_token(raw_token),
            expires_at=expires_at,
        )
    )
    db.commit()

    base_url = settings.app_frontend_url.rstrip("/")
    reset_path = "/restaurant/login" if payload.portal == "restaurant" else "/login"
    reset_url = f"{base_url}{reset_path}?reset_token={raw_token}"
    email_sent = send_password_reset_email(
        to_email=user.email or payload.email,
        reset_url=reset_url,
        expires_minutes=ttl_minutes,
    )

    is_dev = settings.app_env.strip().lower() in {"development", "dev"}
    return PasswordResetRequestResponse(
        message=generic_msg,
        email_sent=email_sent,
        dev_reset_token=raw_token if is_dev else None,
    )


@router.get("/api/auth/password-reset/validate", response_model=PasswordResetValidateResponse)
def validate_password_reset_token(
    db: Annotated[Session, Depends(get_db)],
    token: str = Query(..., min_length=16, max_length=256),
) -> PasswordResetValidateResponse:
    """Validate whether a password reset token is active, unused, and unexpired."""
    _record, reason = _check_reset_token_record(db, token)
    if reason is not None:
        return PasswordResetValidateResponse(valid=False, reason=reason)
    return PasswordResetValidateResponse(valid=True)


@router.post("/api/auth/password-reset/confirm", response_model=PasswordResetConfirmResponse)
def confirm_password_reset(
    payload: PasswordResetConfirmBody,
    db: Annotated[Session, Depends(get_db)],
) -> PasswordResetConfirmResponse:
    """Reset password using a valid, unexpired, single-use reset token."""
    record, reason = _check_reset_token_record(db, payload.token)
    if record is None or reason is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=reason or "Invalid password reset token.",
        )

    user = db.get(User, record.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid password reset token.",
        )

    if len(payload.new_password.encode("utf-8")) > 72:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Password must not exceed 72 UTF-8 bytes.",
        )

    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(payload.new_password)
    record.used_at = now
    db.add(user)
    db.add(record)
    db.commit()
    return PasswordResetConfirmResponse(message="Password updated successfully. You can now sign in.")
