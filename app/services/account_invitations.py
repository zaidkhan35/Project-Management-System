import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.integrations.email import EmailSendError
from app.integrations.invitation_email import (
    build_invitation_link,
    send_account_invitation_email,
)
from config import settings
from model import (
    AccountInvitation,
    AuditEvent,
    Specialty,
    User,
    UserRole,
)
from schemas import InvitationCreateOut, UserInvite
from security import generate_session_token, hash_session_token


logger = logging.getLogger(__name__)


# ============================================================
# CREATE AN ACCOUNT AND DELIVER ITS INVITATION
#
# The account, invitation, and creation audit are committed
# together before SMTP is contacted.
#
# Email failure does not undo a successfully created account.
# No automatic resend occurs.
# ============================================================

def create_account_invitation(
    db: Session,
    data: UserInvite,
    current_manager: User,
) -> InvitationCreateOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can invite users",
        )

    send_email_enabled = settings.email_enabled
    local_testing = settings.invitation_local_testing

    if not send_email_enabled and not local_testing:
        raise HTTPException(
            status_code=503,
            detail="Invitation email delivery is disabled",
        )

    raw_token = generate_session_token()

    # Validate the configured link before creating an account.
    # This does not contact SMTP or send an email.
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

    # Capture plain values before commit expires ORM objects.
    manager_id = current_manager.id
    recipient_email = str(data.email)
    recipient_name = data.full_name

    try:
        existing_user_id = db.scalar(
            select(User.id).where(
                User.email == recipient_email
            )
        )

        if existing_user_id is not None:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists",
            )

        if data.specialty_id is not None:
            specialty = db.scalar(
                select(Specialty)
                .where(Specialty.id == data.specialty_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            if specialty is None:
                raise HTTPException(
                    status_code=404,
                    detail="Specialty not found",
                )

            if not specialty.is_active:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot invite a user with an inactive specialty",
                )

        # The employee chooses their password during acceptance.
        user = User(
            full_name=recipient_name,
            email=recipient_email,
            role=data.role,
            seniority=data.seniority,
            specialty_id=data.specialty_id,
            password_hash=None,
            is_active=False,
        )

        db.add(user)
        db.flush()

        now = datetime.now(timezone.utc)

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
                action="account_invited",
                record_type="user",
                record_id=user.id,
                change_summary={
                    "invitation_id": invitation.id,
                    "role": user.role.value,
                    "email_delivery_planned": send_email_enabled,
                },
            )
        )

        # Snapshot the response before commit.
        # The raw token is returned only in local testing mode.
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
                "Invitation created. Email delivery has not been attempted."
            ),
        )

        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()

        if getattr(exc.orig, "pgcode", None) == "23505":
            raise HTTPException(
                status_code=409,
                detail=(
                    "An account or invitation already exists. "
                    "Check before retrying."
                ),
            ) from None

        logger.error(
            "Database constraint failed while creating invitation"
        )

        raise HTTPException(
            status_code=503,
            detail="Invitation creation is temporarily unavailable",
        ) from None

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while creating invitation"
        )

        raise HTTPException(
            status_code=503,
            detail="Invitation creation is temporarily unavailable",
        ) from None

    # --------------------------------------------------------
    # Local testing without email
    # --------------------------------------------------------

    if not send_email_enabled:
        result.email_delivery_detail = (
            "Invitation created for local testing. "
            "Email delivery is disabled."
        )

        return result

    # --------------------------------------------------------
    # Send only after the account and invitation are committed.
    # No database transaction is held during SMTP.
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
            "Invitation created and email accepted by SMTP. "
            "Inbox delivery is not confirmed."
        )

    except EmailSendError as exc:
        if exc.delivery_unknown:
            result.email_delivery = "delivery_unknown"
            result.email_delivery_detail = (
                "Invitation created, but email delivery is uncertain. "
                "Check with the recipient before requesting another "
                "invitation."
            )

        else:
            result.email_delivery = "failed"
            result.email_delivery_detail = (
                "Invitation created, but email sending failed. "
                "The account remains inactive. "
                "Do not create the same account again."
            )

    except Exception:
        # An unexpected exception may occur after SMTP acceptance.
        # Do not expose exception details or immediately resend.
        result.email_delivery = "delivery_unknown"
        result.email_delivery_detail = (
            "Invitation created, but an unexpected sending error "
            "left delivery uncertain. Check with the recipient "
            "before requesting another invitation."
        )

        logger.error(
            "Unexpected invitation email failure: invitation_id=%s",
            result.id,
        )

    # --------------------------------------------------------
    # Record the delivery outcome without storing the token,
    # invitation link, email body, or SMTP credentials.
    #
    # If this audit fails, preserve the actual SMTP outcome
    # in the response. Never turn it into a creation failure.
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
            "Could not record invitation email outcome: "
            "invitation_id=%s outcome=%s",
            result.id,
            result.email_delivery,
        )

        result.email_delivery_detail += (
            " The delivery audit could not be saved; "
            "retain this response for investigation."
        )

    return result