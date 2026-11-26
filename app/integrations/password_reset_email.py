import re
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit, urlunsplit

from app.integrations.email import EmailSendError, send_email
from config import settings


# ============================================================
# BUILD PASSWORD RESET LINK
#
# The destination comes only from trusted configuration.
# The token is placed in the URL fragment, not the query string.
# Browser fragments are not sent in HTTP requests.
#
# Never log this link or its token.
# ============================================================

def build_password_reset_link(raw_token: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", raw_token) is None:
        raise EmailSendError("Password reset token is invalid")

    configured_url = settings.password_reset_url.strip()

    if (
        not configured_url
        or "\\" in configured_url
        or any(
            character.isspace()
            or ord(character) < 32
            or ord(character) == 127
            for character in configured_url
        )
    ):
        raise EmailSendError(
            "Password reset URL is invalid"
        )

    try:
        parts = urlsplit(configured_url)

        # Accessing port also validates malformed port values.
        port = parts.port
        hostname = parts.hostname

    except ValueError:
        raise EmailSendError(
            "Password reset URL is invalid"
        ) from None

    if (
        not hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise EmailSendError(
            "Password reset URL is invalid"
        )

    local_http_allowed = (
        parts.scheme == "http"
        and hostname.lower() in {
            "localhost",
            "127.0.0.1",
            "::1",
        }
        and not settings.session_cookie_secure
    )

    if parts.scheme != "https" and not local_http_allowed:
        raise EmailSendError(
            "Password reset URL requires HTTPS; "
            "HTTP is allowed only for local development"
        )

    return urlunsplit((
        parts.scheme,
        parts.netloc,
        parts.path,
        "",
        urlencode({"token": raw_token}),
    ))


# ============================================================
# SEND PASSWORD RESET EMAIL
#
# Call only after saving the token hash and expiry.
# Never send while holding database locks.
#
# Returns the Message-ID after SMTP acceptance.
# Does not retry automatically.
# ============================================================

def send_password_reset_email(
    *,
    recipient_email: str,
    raw_token: str,
    expires_at: datetime,
) -> str:
    if (
        expires_at.tzinfo is None
        or expires_at.utcoffset() is None
    ):
        raise EmailSendError(
            "Password reset expiry must include a timezone"
        )

    if expires_at <= datetime.now(timezone.utc):
        raise EmailSendError(
            "Password reset link has already expired"
        )

    link = build_password_reset_link(raw_token)

    expiry_text = expires_at.astimezone(
        timezone.utc
    ).strftime("%Y-%m-%d %H:%M UTC")

    body = (
        "A password reset was requested for your "
        "Office Project Management System account.\n\n"
        "Open this link to choose a new password:\n"
        f"{link}\n\n"
        f"This link expires at {expiry_text}.\n"
        "It can be used only once.\n\n"
        "After a successful reset, you will need to log in "
        "again on all devices.\n\n"
        "If you did not request this reset, ignore this email. "
        "Your password has not been changed.\n\n"
        "Do not share this link with anyone."
    )

    return send_email(
        to_email=recipient_email,
        subject="Reset your Office PMS password",
        body=body,
    )