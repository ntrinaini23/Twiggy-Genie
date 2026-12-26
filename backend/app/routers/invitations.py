"""Secure restaurant account invitation endpoints (Phase 5).

Admin routes require OWNER/ADMIN authentication; public validate/accept routes verify
cryptographically random SHA-256-hashed single-use expiring tokens.
Raw tokens are NEVER stored in the DB, logged, or returned in production responses.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import require_admin
from app.models.catalog import Restaurant
from app.models.governance import AccountInvitation, RestaurantAssignment
from app.models.user import User
from app.schemas.auth import AuthTokenResponse
from app.schemas.user import UserRead
from app.security import create_access_token, hash_password
from app.services.audit import record_audit_log
from app.services.email import send_invitation_email
from app.services.orders import as_utc

router = APIRouter(tags=["invitations"])

_ALLOWED_INVITE_ROLES = {"restaurant_owner", "restaurant_manager"}
_ROLE_LABELS = {
    "restaurant_owner": "Restaurant Owner",
    "restaurant_manager": "Restaurant Manager",
}


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _is_dev_env() -> bool:
    return get_settings().app_env.strip().lower() in {"development", "dev"}


def _validate_strong_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes.")
    if not re.search(r"[A-Z]", value):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", value):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", value):
        raise ValueError("Password must contain at least one digit.")
    return value


def _expire_if_overdue(db: Session, inv: AccountInvitation) -> AccountInvitation:
    if inv.status == "pending" and as_utc(inv.expires_at) < datetime.now(timezone.utc):
        inv.status = "expired"
        db.add(inv)
        db.commit()
        db.refresh(inv)
    return inv


def _restaurant_names_map(db: Session, restaurant_ids: list[str]) -> dict[str, str]:
    if not restaurant_ids:
        return {}
    rows = db.scalars(select(Restaurant).where(Restaurant.id.in_(restaurant_ids))).all()
    return {r.id: r.name for r in rows}


def _serialize_invitation(
    inv: AccountInvitation,
    name_map: dict[str, str],
    *,
    email_sent: bool | None = None,
    dev_invite_token: str | None = None,
) -> "InvitationRead":
    rids = list(inv.restaurant_ids) if isinstance(inv.restaurant_ids, list) else []
    return InvitationRead(
        id=inv.id,
        email=inv.email,
        full_name=inv.full_name,
        role=inv.role,
        restaurant_ids=rids,
        restaurant_names=[name_map.get(rid, rid) for rid in rids],
        status=inv.status,
        expires_at=as_utc(inv.expires_at),
        accepted_at=as_utc(inv.accepted_at) if inv.accepted_at else None,
        revoked_at=as_utc(inv.revoked_at) if inv.revoked_at else None,
        invited_by_user_id=inv.invited_by_user_id,
        created_at=as_utc(inv.created_at),
        email_sent=email_sent,
        dev_invite_token=dev_invite_token if _is_dev_env() else None,
    )


class InvitationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=120)
    role: str = Field(default="restaurant_manager")
    restaurant_ids: list[str] = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("role")
    @classmethod
    def check_role(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in _ALLOWED_INVITE_ROLES:
            raise ValueError("role must be 'restaurant_owner' or 'restaurant_manager'.")
        return cleaned

    @field_validator("restaurant_ids")
    @classmethod
    def clean_rids(cls, values: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(v.strip().upper() for v in values if isinstance(v, str) and v.strip()))
        if not cleaned:
            raise ValueError("Select at least one restaurant to assign.")
        return cleaned


class InvitationRead(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    restaurant_ids: list[str]
    restaurant_names: list[str]
    status: str
    expires_at: datetime
    accepted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    invited_by_user_id: Optional[str] = None
    created_at: datetime
    email_sent: Optional[bool] = None
    dev_invite_token: Optional[str] = None


class InvitationValidateResponse(BaseModel):
    valid: bool
    reason: Optional[str] = None
    email: Optional[str] = None
    full_name: Optional[str] = None
    role: Optional[str] = None
    role_label: Optional[str] = None
    restaurant_names: list[str] = Field(default_factory=list)
    expires_at: Optional[datetime] = None


class InvitationAcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=16, max_length=256)
    password: str = Field(..., min_length=8, max_length=72)
    full_name: Optional[str] = Field(default=None, max_length=120)

    @field_validator("password")
    @classmethod
    def check_strength(cls, value: str) -> str:
        return _validate_strong_password(value)


def _check_invitation_token(
    db: Session,
    raw_token: str,
) -> tuple[AccountInvitation | None, str | None]:
    token_hash = _hash_token(raw_token.strip())
    inv = db.scalar(select(AccountInvitation).where(AccountInvitation.token_hash == token_hash))
    if inv is None:
        return None, "This invitation link is invalid."
    inv = _expire_if_overdue(db, inv)
    if inv.status == "accepted":
        return None, "This invitation link has already been used."
    if inv.status == "revoked":
        return None, "This invitation link has been revoked by an administrator."
    if inv.status == "expired":
        return None, "This invitation link has expired. Ask an administrator to resend it."
    return inv, None


@router.get("/api/admin/invitations", response_model=list[InvitationRead])
def admin_list_invitations(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    role: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
) -> list[InvitationRead]:
    stmt = select(AccountInvitation).order_by(AccountInvitation.created_at.desc())
    if role and role.strip():
        cleaned_role = role.strip().lower()
        if cleaned_role not in _ALLOWED_INVITE_ROLES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="role filter must be 'restaurant_owner' or 'restaurant_manager'.",
            )
        stmt = stmt.where(AccountInvitation.role == cleaned_role)

    rows = db.scalars(stmt).all()
    now = datetime.now(timezone.utc)
    changed = False
    for inv in rows:
        if inv.status == "pending" and as_utc(inv.expires_at) < now:
            inv.status = "expired"
            db.add(inv)
            changed = True
    if changed:
        db.commit()

    if status_filter and status_filter.strip():
        sf = status_filter.strip().lower()
        rows = [inv for inv in rows if inv.status == sf]

    all_rids = sorted({rid for inv in rows for rid in (inv.restaurant_ids or [])})
    name_map = _restaurant_names_map(db, all_rids)
    return [_serialize_invitation(inv, name_map) for inv in rows]


@router.post("/api/admin/invitations", response_model=InvitationRead, status_code=status.HTTP_201_CREATED)
def admin_create_invitation(
    payload: InvitationCreateRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> InvitationRead:
    if db.scalar(select(User).where(User.email == payload.email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    existing_pending = db.scalars(
        select(AccountInvitation).where(
            AccountInvitation.email == payload.email,
            AccountInvitation.status == "pending",
        )
    ).all()
    now = datetime.now(timezone.utc)
    for p in existing_pending:
        if as_utc(p.expires_at) < now:
            p.status = "expired"
            db.add(p)
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active pending invitation already exists for this email. Use Resend or Revoke instead.",
            )

    found_rests = db.scalars(
        select(Restaurant).where(Restaurant.id.in_(payload.restaurant_ids))
    ).all()
    found_map = {r.id: r.name for r in found_rests}
    missing = [rid for rid in payload.restaurant_ids if rid not in found_map]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant(s) not found: {', '.join(missing)}",
        )

    settings = get_settings()
    raw_token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(hours=settings.invitation_ttl_hours)

    inv = AccountInvitation(
        email=payload.email,
        full_name=payload.full_name.strip(),
        role=payload.role,
        restaurant_ids=payload.restaurant_ids,
        token_hash=_hash_token(raw_token),
        status="pending",
        expires_at=expires_at,
        invited_by_user_id=admin.id,
    )
    db.add(inv)
    db.flush()
    record_audit_log(
        db,
        actor=admin,
        action="invitation.created",
        target_type="invitation",
        target_id=inv.id,
        details={
            "email": inv.email,
            "role": inv.role,
            "restaurant_ids": inv.restaurant_ids,
        },
    )
    db.commit()
    db.refresh(inv)

    invite_url = f"{settings.app_frontend_url.rstrip('/')}/restaurant/login?invite_token={raw_token}"
    email_sent = send_invitation_email(
        to_email=inv.email,
        full_name=inv.full_name,
        role_label=_ROLE_LABELS[inv.role],
        restaurant_names=[found_map[rid] for rid in inv.restaurant_ids],
        invite_url=invite_url,
        expires_hours=settings.invitation_ttl_hours,
    )

    return _serialize_invitation(
        inv,
        found_map,
        email_sent=email_sent,
        dev_invite_token=raw_token,
    )


@router.post("/api/admin/invitations/{invitation_id}/resend", response_model=InvitationRead)
def admin_resend_invitation(
    invitation_id: str,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> InvitationRead:
    inv = db.get(AccountInvitation, invitation_id.strip())
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    if inv.status == "accepted":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot resend an invitation that has already been accepted.",
        )
    if inv.status == "revoked":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot resend a revoked invitation. Create a new invitation instead.",
        )

    settings = get_settings()
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    # Replacing token_hash immediately invalidates the previous token.
    inv.token_hash = _hash_token(raw_token)
    inv.status = "pending"
    inv.expires_at = now + timedelta(hours=settings.invitation_ttl_hours)
    db.add(inv)
    record_audit_log(
        db,
        actor=admin,
        action="invitation.resent",
        target_type="invitation",
        target_id=inv.id,
        details={"email": inv.email, "role": inv.role, "restaurant_ids": inv.restaurant_ids},
    )
    db.commit()
    db.refresh(inv)

    name_map = _restaurant_names_map(db, list(inv.restaurant_ids or []))
    invite_url = f"{settings.app_frontend_url.rstrip('/')}/restaurant/login?invite_token={raw_token}"
    email_sent = send_invitation_email(
        to_email=inv.email,
        full_name=inv.full_name,
        role_label=_ROLE_LABELS[inv.role],
        restaurant_names=[name_map.get(rid, rid) for rid in (inv.restaurant_ids or [])],
        invite_url=invite_url,
        expires_hours=settings.invitation_ttl_hours,
    )

    return _serialize_invitation(
        inv,
        name_map,
        email_sent=email_sent,
        dev_invite_token=raw_token,
    )


@router.post("/api/admin/invitations/{invitation_id}/revoke", response_model=InvitationRead)
def admin_revoke_invitation(
    invitation_id: str,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> InvitationRead:
    inv = db.get(AccountInvitation, invitation_id.strip())
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    if inv.status == "accepted":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot revoke an invitation that has already been accepted.",
        )

    inv.status = "revoked"
    inv.revoked_at = datetime.now(timezone.utc)
    db.add(inv)
    record_audit_log(
        db,
        actor=admin,
        action="invitation.revoked",
        target_type="invitation",
        target_id=inv.id,
        details={"email": inv.email, "role": inv.role},
    )
    db.commit()
    db.refresh(inv)

    name_map = _restaurant_names_map(db, list(inv.restaurant_ids or []))
    return _serialize_invitation(inv, name_map)


@router.get("/api/invitations/validate", response_model=InvitationValidateResponse)
def validate_invitation_token(
    db: Annotated[Session, Depends(get_db)],
    token: str = Query(..., min_length=16, max_length=256),
) -> InvitationValidateResponse:
    """Validate an invitation token without echoing raw tokens in responses."""
    inv, reason = _check_invitation_token(db, token)
    if inv is None or reason is not None:
        return InvitationValidateResponse(valid=False, reason=reason)
    name_map = _restaurant_names_map(db, list(inv.restaurant_ids or []))
    return InvitationValidateResponse(
        valid=True,
        email=inv.email,
        full_name=inv.full_name,
        role=inv.role,
        role_label=_ROLE_LABELS.get(inv.role, inv.role),
        restaurant_names=[name_map.get(rid, rid) for rid in (inv.restaurant_ids or [])],
        expires_at=as_utc(inv.expires_at),
    )


@router.post("/api/invitations/accept", response_model=AuthTokenResponse)
def accept_invitation(
    payload: InvitationAcceptRequest,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    """Accept a valid single-use invitation, create the active account & assignments, and sign in."""
    inv, reason = _check_invitation_token(db, payload.token)
    if inv is None or reason is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=reason or "This invitation link is invalid.",
        )

    if db.scalar(select(User).where(User.email == inv.email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    rids = list(inv.restaurant_ids or [])
    rests = db.scalars(select(Restaurant).where(Restaurant.id.in_(rids))).all()
    if len(rests) != len(rids):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="One or more assigned restaurants are no longer available. Contact an administrator.",
        )

    primary_city = rests[0].city if rests else "Hyderabad"
    final_name = (payload.full_name.strip() if payload.full_name and payload.full_name.strip() else inv.full_name)

    user = User(
        email=inv.email,
        password_hash=hash_password(payload.password),
        full_name=final_name,
        city=primary_city,
        diet="veg",
        allergens=[],
        role=inv.role,
        is_active=True,
        is_eval_user=False,
    )
    db.add(user)
    db.flush()

    for rest in rests:
        db.add(
            RestaurantAssignment(
                user_id=user.id,
                restaurant_id=rest.id,
                assignment_role=inv.role,
                assigned_by_user_id=inv.invited_by_user_id,
            )
        )
        if rest.owner_user_id is None:
            rest.owner_user_id = user.id
            db.add(rest)

    inv.status = "accepted"
    inv.accepted_at = datetime.now(timezone.utc)
    inv.accepted_user_id = user.id
    db.add(inv)
    record_audit_log(
        db,
        actor=user,
        action="invitation.accepted",
        target_type="invitation",
        target_id=inv.id,
        details={"email": inv.email, "role": inv.role, "restaurant_ids": rids},
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(
        subject=user.id,
        extra_claims={"is_eval_user": False, "role": user.role},
    )
    return AuthTokenResponse(access_token=token, user=UserRead.model_validate(user))
