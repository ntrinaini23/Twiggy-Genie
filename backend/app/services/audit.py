"""Helper to record immutable administrative audit log entries."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.governance import AdminAuditLog
from app.models.user import User


def record_audit_log(
    db: Session,
    *,
    actor: User | None,
    action: str,
    target_type: str,
    target_id: str,
    details: dict[str, Any] | None = None,
) -> AdminAuditLog:
    """Append an audit log row in the caller's active DB transaction."""
    entry = AdminAuditLog(
        actor_user_id=actor.id if actor is not None else None,
        actor_email=actor.email if actor is not None else None,
        actor_role=actor.role if actor is not None else "system",
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        details=details or {},
    )
    db.add(entry)
    return entry
