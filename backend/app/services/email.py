"""Email delivery helper for password reset and restaurant invitation emails via stdlib smtplib."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr

from app.config import get_settings

logger = logging.getLogger(__name__)


def _format_sender() -> str:
    settings = get_settings()
    name = (settings.smtp_from_name or settings.app_name or "Twiggy Genie").strip()
    return formataddr((name, settings.smtp_from_email))


def _send_email(msg: EmailMessage, *, purpose: str, to_email: str) -> bool:
    settings = get_settings()
    host = (settings.smtp_host or "").strip()
    if not host:
        logger.info(
            "SMTP_HOST is not configured; %s email skipped for recipient=%s",
            purpose,
            to_email,
        )
        return False

    try:
        with smtplib.SMTP(host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
        return True
    except Exception:
        # Never log raw invitation/reset links, tokens, or SMTP credentials.
        logger.exception("Failed to send %s email via SMTP host=%s", purpose, host)
        return False


def send_password_reset_email(
    *,
    to_email: str,
    reset_url: str,
    expires_minutes: int,
) -> bool:
    """Send a password reset link if SMTP_HOST is configured.

    Returns True if delivered via SMTP, False if SMTP is not configured or delivery failed.
    """
    settings = get_settings()
    msg = EmailMessage()
    msg["Subject"] = f"{settings.app_name} — Password Reset Request"
    msg["From"] = _format_sender()
    msg["To"] = to_email
    msg.set_content(
        f"You requested a password reset for your {settings.app_name} account.\n\n"
        f"Reset link (expires in {expires_minutes} minutes, single-use):\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email."
    )
    return _send_email(msg, purpose="password_reset", to_email=to_email)


def send_invitation_email(
    *,
    to_email: str,
    full_name: str,
    role_label: str,
    restaurant_names: list[str],
    invite_url: str,
    expires_hours: int,
) -> bool:
    """Send a restaurant owner/manager invitation email (never includes plaintext passwords).

    Returns True if delivered via SMTP, False if SMTP is not configured or delivery failed.
    """
    settings = get_settings()
    greeting_name = full_name.strip() or "Partner"
    rest_text = ", ".join(restaurant_names) if restaurant_names else "your assigned restaurant"

    msg = EmailMessage()
    msg["Subject"] = f"You're invited to manage {rest_text} on {settings.smtp_from_name}"
    msg["From"] = _format_sender()
    msg["To"] = to_email
    msg.set_content(
        f"Hello {greeting_name},\n\n"
        f"You have been invited to join {settings.smtp_from_name} as a {role_label} "
        f"for: {rest_text}.\n\n"
        "To activate your account and set your password, open the secure single-use link below:\n"
        f"{invite_url}\n\n"
        f"Important:\n"
        f"- This invitation link expires in {expires_hours} hour(s) and can be used only once.\n"
        "- For your security, no temporary password is sent by email.\n"
        "- After setting your password, you will be redirected to your Restaurant Dashboard.\n\n"
        "If you were not expecting this invitation, you can safely ignore this email."
    )
    return _send_email(msg, purpose="invitation", to_email=to_email)
