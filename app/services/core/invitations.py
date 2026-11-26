"""Invitations operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AccountInvitation, AuditEvent, User
from app.schemas.core.invitations import InvitationAccept
from app.schemas.core.users import UserInvite
from security import hash_password, hash_session_token
from app.services.account_invitations import create_account_invitation as create_account_invitation_service
import logging

logger = logging.getLogger(__name__)


def create_account_invitation(*, data: UserInvite, response: Response, current_manager: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
            headers={"Cache-Control": "no-store"},
        )

    result = create_account_invitation_service(
        db=db,
        data=data,
        current_manager=current_manager,
    )

    response.headers["Cache-Control"] = "no-store"

    return result


def accept_invitation(*, data: InvitationAccept, response: Response, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
            headers={"Cache-Control": "no-store"},
        )

    invalid_invitation = HTTPException(
        status_code=400,
        detail="Invitation is invalid, expired, or already used",
        headers={"Cache-Control": "no-store"},
    )

    token_hash = hash_session_token(data.token)

    try:
        # ----------------------------------------------------
        # Find the account ID without locking the invitation.
        #
        # This lookup only identifies the account.
        # The invitation is validated again after locking.
        # ----------------------------------------------------

        invited_user_id = db.scalar(
            select(AccountInvitation.user_id)
            .where(
                AccountInvitation.token_hash == token_hash
            )
        )

        if invited_user_id is None:
            raise invalid_invitation

        # ----------------------------------------------------
        # Lock the account first.
        #
        # Reissuing an invitation for this account must acquire
        # this same lock before changing its invitations.
        # ----------------------------------------------------

        user = db.scalar(
            select(User)
            .where(User.id == invited_user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        # Invitation acceptance must not reset an existing
        # password or reactivate an already configured account.
        if (
            user is None
            or user.is_active
            or user.password_hash is not None
        ):
            raise invalid_invitation

        # ----------------------------------------------------
        # Lock and reload the matching invitation.
        #
        # A manager may have revoked it while this request
        # was waiting for the account lock.
        # ----------------------------------------------------

        invitation = db.scalar(
            select(AccountInvitation)
            .where(
                AccountInvitation.user_id == user.id,
                AccountInvitation.token_hash == token_hash,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if invitation is None:
            raise invalid_invitation

        now = datetime.now(timezone.utc)

        if (
            invitation.accepted_at is not None
            or invitation.revoked_at is not None
            or invitation.expires_at <= now
        ):
            raise invalid_invitation

        # Hash without changing the account yet.
        password_hash = hash_password(data.password)

        # Password hashing takes time, so check expiry again.
        accepted_at = datetime.now(timezone.utc)

        if invitation.expires_at <= accepted_at:
            raise invalid_invitation

        # ----------------------------------------------------
        # Activate the account and consume the invitation.
        # ----------------------------------------------------

        user.password_hash = password_hash
        user.is_active = True
        invitation.accepted_at = accepted_at

        # Invalidate other unused invitations for this account.
        db.execute(
            update(AccountInvitation)
            .where(
                AccountInvitation.user_id == user.id,
                AccountInvitation.id != invitation.id,
                AccountInvitation.accepted_at.is_(None),
                AccountInvitation.revoked_at.is_(None),
            )
            .values(revoked_at=accepted_at)
        )

        db.add(
            AuditEvent(
                actor_id=user.id,
                action="invitation_accepted",
                record_type="user",
                record_id=user.id,
                change_summary={
                    "invitation_id": invitation.id,
                },
            )
        )

        # Activation, token consumption, and audit are atomic.
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed accepting invitation"
        )

        raise HTTPException(
            status_code=503,
            detail="Invitation acceptance is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return {
        "message": (
            "Account activated successfully. You can now log in."
        ),
    }
