import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.integrations.email import EmailSendError
from app.integrations.password_reset_email import (
    build_password_reset_link,
    send_password_reset_email,
)
from app.schemas.password_reset import PasswordResetRequest
from config import settings
from database import SessionLocal
from model import AuditEvent, PasswordResetToken, User
from security import (
    generate_password_reset_token,
    hash_password_reset_token,
)


logger = logging.getLogger(__name__)


# ============================================================
# PROCESS A PASSWORD RESET REQUEST
#
# Internal background function, not a public endpoint.
#
# The router will schedule this for every valid email address
# and return the same public response immediately.
#
# Uses its own database sessions.
# Never receives a request-scoped database session.
# Never returns or logs a raw token.
# ============================================================

def process_password_reset_request(email: str) -> None:
    if not settings.email_enabled:
        logger.warning(
            "Password reset email processing is disabled"
        )
        return

    # Normalize using the same schema as the public endpoint.
    recipient_email = str(
        PasswordResetRequest(email=email).email
    )

    raw_token = generate_password_reset_token()

    # Check configuration before writing a reset token.
    try:
        build_password_reset_link(raw_token)

    except EmailSendError:
        logger.error(
            "Password reset URL configuration is invalid"
        )
        return

    try:
        with SessionLocal() as db:
            # Same lock order as reset confirmation: user first.
            user = db.scalar(
                select(User)
                .where(User.email == recipient_email)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            # Do not reset disabled accounts or unaccepted invitations.
            if (
                user is None
                or not user.is_active
                or not user.password_hash
            ):
                db.commit()
                return

            now = datetime.now(timezone.utc)

            # Count all issued tokens, including used tokens,
            # so successful resets do not bypass the limits.
            latest_created_at = db.scalar(
                select(PasswordResetToken.created_at)
                .where(PasswordResetToken.user_id == user.id)
                .order_by(
                    PasswordResetToken.created_at.desc(),
                    PasswordResetToken.id.desc(),
                )
                .limit(1)
            )

            if (
                latest_created_at is not None
                and latest_created_at > now - timedelta(minutes=1)
            ):
                db.commit()
                return

            issued_in_last_hour = db.scalar(
                select(func.count())
                .select_from(PasswordResetToken)
                .where(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.created_at
                    > now - timedelta(hours=1),
                )
            )

            if issued_in_last_hour >= 5:
                db.commit()
                return

            expires_at = now + timedelta(
                minutes=settings.password_reset_expire_minutes
            )

            reset_token = PasswordResetToken(
                user_id=user.id,
                token_hash=hash_password_reset_token(raw_token),
                created_at=now,
                expires_at=expires_at,
                used_at=None,
            )

            db.add(reset_token)
            db.flush()

            # Capture plain values before commit expires ORM objects.
            user_id = user.id
            reset_token_id = reset_token.id
            recipient_email = user.email

            db.add(
                AuditEvent(
                    # Request is anonymous; do not attribute it
                    # to the employee merely because the email matches.
                    actor_id=None,
                    action="password_reset_requested",
                    record_type="user",
                    record_id=user_id,
                    change_summary={
                        "reset_token_id": reset_token_id,
                        "expires_at": expires_at.isoformat(),
                    },
                )
            )

            # Keep earlier unused links valid until expiry or a
            # successful reset. Repeated requests must not invalidate
            # a link the employee is already using.
            db.commit()

    except SQLAlchemyError:
        logger.error(
            "Database operation failed preparing password reset"
        )
        return

    # --------------------------------------------------------
    # SEND AFTER THE DATABASE SESSION CLOSES
    # No database locks are held during SMTP.
    # --------------------------------------------------------

    message_id = None

    try:
        message_id = send_password_reset_email(
            recipient_email=recipient_email,
            raw_token=raw_token,
            expires_at=expires_at,
        )
        outcome = "sent"

    except EmailSendError as exc:
        outcome = (
            "delivery_unknown"
            if exc.delivery_unknown
            else "failed"
        )

        logger.warning(
            "Password reset email was not confirmed: "
            "reset_token_id=%s outcome=%s",
            reset_token_id,
            outcome,
        )

    except Exception:
        # SMTP may already have accepted the email.
        # Do not automatically retry or log raw exception details.
        outcome = "delivery_unknown"

        logger.error(
            "Unexpected password reset email failure: "
            "reset_token_id=%s",
            reset_token_id,
        )

    # --------------------------------------------------------
    # RECORD DELIVERY OUTCOME
    #
    # "sent" means SMTP accepted the email, not inbox delivery.
    # An audit failure must not trigger another email.
    # --------------------------------------------------------

    try:
        with SessionLocal() as db:
            db.add(
                AuditEvent(
                    actor_id=None,
                    action="password_reset_email_result_recorded",
                    record_type="password_reset_token",
                    record_id=reset_token_id,
                    change_summary={
                        "user_id": user_id,
                        "outcome": outcome,
                        "message_id": message_id,
                        "recorded_at": datetime.now(
                            timezone.utc
                        ).isoformat(),
                    },
                )
            )

            db.commit()

    except SQLAlchemyError:
        logger.error(
            "Could not record password reset email outcome: "
            "reset_token_id=%s outcome=%s",
            reset_token_id,
            outcome,
        )