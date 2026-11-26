import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.integrations.email import EmailSendError
from app.integrations.invitation_email import (
    build_invitation_link,
    send_account_invitation_email,
)
from config import settings
from model import AccountInvitation, AuditEvent, User, UserRole
from schemas import InvitationCreateOut
from security import generate_session_token, hash_session_token


logger = logging.getLogger(__name__)


# ============================================================
# REISSUE AN ACCOUNT INVITATION
#
# Manager-only operation.
# Reuses an existing account that has never been activated.
#
# Lock order matches invitation acceptance:
# 1. User account.
# 2. Invitation.
#
# expected_invitation_id identifies the invitation the manager
# reviewed. A stale request cannot invalidate a newer invitation.
#
# No automatic email retry occurs.
# ============================================================

def reissue_account_invitation(
    db: Session,
    user_id: int,
    expected_invitation_id: int,
    current_manager: User,
) -> InvitationCreateOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can reissue invitations",
        )

    if user_id < 1 or expected_invitation_id < 1:
        raise HTTPException(
            status_code=422,
            detail="User and invitation IDs must be greater than zero",
        )

    send_email_enabled = settings.email_enabled
    local_testing = settings.invitation_local_testing

    if not send_email_enabled and not local_testing:
        raise HTTPException(
            status_code=503,
            detail="Invitation email delivery is disabled",
        )

    raw_token = generate_session_token()

    # Validate the configured link before changing invitations.
    if send_email_enabled:
        try:
            build_invitation_link(raw_token)

        except EmailSendError:
            raise HTTPException(
                status_code=503,
                detail=(
                    "The invitation acceptance URL is not "
                    "configured correctly"
                ),
            ) from None

    manager_id = current_manager.id

    try:
        # ----------------------------------------------------
        # Lock the account first.
        # ----------------------------------------------------

        user = db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if user is None:
            raise HTTPException(
                status_code=404,
                detail="User not found",
            )

        # Do not use invitations to reset a password or
        # reactivate an account that was previously configured.
        if user.is_active or user.password_hash is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Invitations can only be reissued for accounts "
                    "that have not completed activation"
                ),
            )

        latest_invitation = db.scalar(
            select(AccountInvitation)
            .where(AccountInvitation.user_id == user.id)
            .order_by(AccountInvitation.id.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if latest_invitation is None:
            raise HTTPException(
                status_code=409,
                detail="This account has no invitation to reissue",
            )

        if latest_invitation.id != expected_invitation_id:
            raise HTTPException(
                status_code=409,
                detail=(
                    "A newer invitation already exists. "
                    "Refresh the invitation details before continuing."
                ),
            )

        if latest_invitation.accepted_at is not None:
            raise HTTPException(
                status_code=409,
                detail="The latest invitation has already been accepted",
            )

        previous_invitation_id = latest_invitation.id
        recipient_email = user.email
        recipient_name = user.full_name

        now = datetime.now(timezone.utc)

        # ----------------------------------------------------
        # Revoke previous unused invitations.
        #
        # Already revoked or accepted records remain unchanged.
        # Old tokens become invalid when this transaction commits.
        # ----------------------------------------------------

        db.execute(
            update(AccountInvitation)
            .where(
                AccountInvitation.user_id == user.id,
                AccountInvitation.accepted_at.is_(None),
                AccountInvitation.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

        invitation = AccountInvitation(
            user_id=user.id,
            invited_by=manager_id,
            token_hash=hash_session_token(raw_token),
            created_at=now,
            expires_at=now + timedelta(
                hours=settings.invitation_expire_hours
            ),
            accepted_at=None,
            revoked_at=None,
        )

        db.add(invitation)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=manager_id,
                action="account_invitation_reissued",
                record_type="user",
                record_id=user.id,
                change_summary={
                    "previous_invitation_id": previous_invitation_id,
                    "new_invitation_id": invitation.id,
                    "email_delivery_planned": send_email_enabled,
                },
            )
        )

        result = InvitationCreateOut(
            id=invitation.id,
            user_id=invitation.user_id,
            invited_by=invitation.invited_by,
            created_at=invitation.created_at,
            expires_at=invitation.expires_at,
            accepted_at=invitation.accepted_at,
            revoked_at=invitation.revoked_at,
            token=raw_token if local_testing else None,
            email_delivery="not_attempted",
            email_delivery_detail=(
                "A new invitation was created. "
                "Previous unused invitations are revoked."
            ),
        )

        # New invitation, revocations, and audit commit together.
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while reissuing invitation"
        )

        raise HTTPException(
            status_code=503,
            detail="Invitation reissue is temporarily unavailable",
        ) from None

    # --------------------------------------------------------
    # Local testing without email
    # --------------------------------------------------------

    if not send_email_enabled:
        result.email_delivery_detail = (
            "A new invitation was created for local testing. "
            "Previous unused invitations are revoked. "
            "Email delivery is disabled."
        )

        return result

    # --------------------------------------------------------
    # Send after commit, without holding a database transaction.
    # --------------------------------------------------------

    message_id = None

    try:
        message_id = send_account_invitation_email(
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            raw_token=raw_token,
            expires_at=result.expires_at,
        )

        result.email_delivery = "sent"
        result.email_delivery_detail = (
            "The replacement invitation email was accepted by SMTP. "
            "Use the new link; previous links are invalid. "
            "Inbox delivery is not confirmed."
        )

    except EmailSendError as exc:
        if exc.delivery_unknown:
            result.email_delivery = "delivery_unknown"
            result.email_delivery_detail = (
                "The replacement invitation was created, "
                "but email delivery is uncertain. "
                "Check with the recipient before reissuing again. "
                "Previous links are invalid."
            )

        else:
            result.email_delivery = "failed"
            result.email_delivery_detail = (
                "The replacement invitation was created, "
                "but email sending failed. "
                "The account remains inactive and previous links "
                "are invalid."
            )

    except Exception:
        result.email_delivery = "delivery_unknown"
        result.email_delivery_detail = (
            "The replacement invitation was created, "
            "but an unexpected sending error left delivery uncertain. "
            "Check with the recipient before reissuing again. "
            "Previous links are invalid."
        )

        logger.error(
            "Unexpected reissued invitation email failure: "
            "invitation_id=%s",
            result.id,
        )

    # --------------------------------------------------------
    # Save the delivery outcome without recording secrets.
    # Failure here must not trigger another email send.
    # --------------------------------------------------------

    try:
        db.add(
            AuditEvent(
                actor_id=manager_id,
                action="invitation_email_result_recorded",
                record_type="account_invitation",
                record_id=result.id,
                change_summary={
                    "user_id": result.user_id,
                    "outcome": result.email_delivery,
                    "message_id": message_id,
                    "recorded_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                },
            )
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Could not record reissued invitation email outcome: "
            "invitation_id=%s outcome=%s",
            result.id,
            result.email_delivery,
        )

        result.email_delivery_detail += (
            " The delivery audit could not be saved; "
            "retain this response for investigation."
        )

    return result