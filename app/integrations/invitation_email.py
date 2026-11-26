import re
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from app.integrations.email import EmailSendError, send_email
from config import settings


# ============================================================
# BUILD THE INVITATION LINK
#
# The destination comes from server configuration.
# Never accept the destination from an invitation request.
#
# The token is placed in the URL fragment.
# The future frontend will read it and submit it to
# POST /auth/accept-invitation.
#
# URL fragments are not included in the HTTP request URL.
# Never log or store the generated link in audit records.
# ============================================================

def build_invitation_link(raw_token: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", raw_token) is None:
        raise EmailSendError(
            "Invitation token has an invalid format"
        )

    configured_url = settings.invitation_accept_url.strip()

    if (
        not configured_url
        or any(character.isspace() for character in configured_url)
        or "\\" in configured_url
    ):
        raise EmailSendError(
            "Invitation acceptance URL is invalid"
        )

    try:
        parsed = urlsplit(configured_url)

        # Accessing port also validates malformed port values.
        port = parsed.port
        hostname = parsed.hostname

    except ValueError:
        raise EmailSendError(
            "Invitation acceptance URL is invalid"
        ) from None

    if (
        not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or port == 0
    ):
        raise EmailSendError(
            "Invitation acceptance URL must not contain "
            "credentials, query parameters, or a fragment"
        )

    is_local_development = (
        parsed.scheme == "http"
        and hostname in {"localhost", "127.0.0.1", "::1"}
    )

    if parsed.scheme != "https" and not is_local_development:
        raise EmailSendError(
            "Invitation acceptance URL must use HTTPS, "
            "except for local development"
        )

    return urlunsplit((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        "",
        urlencode({"token": raw_token}),
    ))


# ============================================================
# SEND ONE ACCOUNT INVITATION
#
# No database writes and no automatic retry.
#
# Returns the Message-ID after SMTP acceptance.
# SMTP acceptance does not guarantee inbox delivery.
# ============================================================

def send_account_invitation_email(
    *,
    recipient_email: str,
    recipient_name: str,
    raw_token: str,
    expires_at: datetime,
) -> str:
    if expires_at.tzinfo is None or expires_at.utcoffset() is None:
        raise ValueError(
            "Invitation expiry must include timezone information"
        )

    if expires_at <= datetime.now(timezone.utc):
        raise EmailSendError(
            "The invitation has expired and cannot be emailed"
        )

    invitation_link = build_invitation_link(raw_token)

    # Keep the greeting on one line.
    display_name = " ".join(recipient_name.split()) or "colleague"

    office_timezone = ZoneInfo(settings.app_timezone)

    expiry_text = expires_at.astimezone(
        office_timezone
    ).strftime("%d %B %Y at %I:%M %p")

    subject = "Your Office Project Management System invitation"

    body = (
        f"Hello {display_name},\n\n"
        "You have been invited to the Office Project "
        "Management System.\n\n"
        "Open this link to set your password and activate "
        "your account:\n\n"
        f"{invitation_link}\n\n"
        f"This invitation expires on {expiry_text} "
        f"({settings.app_timezone}).\n\n"
        "This link is private and can only be used once. "
        "Do not forward it to another person.\n\n"
        "If you were not expecting this invitation, "
        "contact your office manager.\n"
    )

    return send_email(
        to_email=recipient_email,
        subject=subject,
        body=body,
    )