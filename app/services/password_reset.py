import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.password_reset import PasswordResetConfirm
from model import (
    AuditEvent,
    AuthSession,
    PasswordResetToken,
    User,
)
from security import (
    hash_password,
    hash_password_reset_token,
)


logger = logging.getLogger(__name__)


# ============================================================
# CONFIRM PASSWORD RESET
#
# - Requires a valid, unused, unexpired token.
# - Does not activate disabled or unconfigured accounts.
# - Changes the password and consumes outstanding reset tokens.
# - Revokes all existing login sessions.
# - Saves everything in one transaction.
#
# Lock order: user -> reset token.
# Reset-token creation must follow the same user-first order.
# ============================================================

def confirm_password_reset(
    db: Session,
    data: PasswordResetConfirm,
) -> dict:
    invalid_reset = HTTPException(
        status_code=400,
        detail="Reset link is invalid, expired, or already used",
        headers={"Cache-Control": "no-store"},
    )

    token_hash = hash_password_reset_token(data.token)

    try:
        # Identify the account without locking the token first.
        user_id = db.scalar(
            select(PasswordResetToken.user_id)
            .where(
                PasswordResetToken.token_hash == token_hash
            )
        )

        if user_id is None:
            raise invalid_reset

        user = db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        # A reset must not bypass deactivation or invitation acceptance.
        if (
            user is None
            or not user.is_active
            or not user.password_hash
        ):
            raise invalid_reset

        reset_token = db.scalar(
            select(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.token_hash == token_hash,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if reset_token is None:
            raise invalid_reset

        now = datetime.now(timezone.utc)

        if (
            reset_token.used_at is not None
            or reset_token.expires_at <= now
        ):
            raise invalid_reset

        # Preserve the exact password supplied by the employee.
        new_password_hash = hash_password(data.new_password)

        # Hashing takes time; recheck expiry before changing anything.
        changed_at = datetime.now(timezone.utc)

        if reset_token.expires_at <= changed_at:
            raise invalid_reset

        user.password_hash = new_password_hash
        reset_token.used_at = changed_at

        # Invalidate every other outstanding reset link.
        # With the existing model, used_at also marks tokens consumed
        # by invalidation; it does not mean each link was submitted.
        db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.id != reset_token.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=changed_at)
        )

        # Require a fresh login on every device.
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=changed_at)
        )

        # Never put passwords, raw tokens, or hashes in the audit.
        db.add(
            AuditEvent(
                actor_id=user.id,
                action="password_reset_completed",
                record_type="user",
                record_id=user.id,
                change_summary={
                    "reset_token_id": reset_token.id,
                    "existing_sessions_revoked": True,
                    "other_reset_tokens_invalidated": True,
                    "changed_at": changed_at.isoformat(),
                },
            )
        )

        db.commit()

        return {
            "message": (
                "Password reset successfully. "
                "Please log in with your new password."
            ),
        }

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed confirming password reset"
        )

        raise HTTPException(
            status_code=503,
            detail="Password reset is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    except Exception:
        # Release locks if password hashing or another unexpected
        # operation fails. Preserve the original exception.
        db.rollback()
        raise