import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from model import AccountInvitation, User, UserRole
from schemas import InvitationOut


logger = logging.getLogger(__name__)


# ============================================================
# LIST AN ACCOUNT'S INVITATION HISTORY
#
# Manager only.
# Newest invitation first.
# Read-only: does not issue, revoke, or send invitations.
# ============================================================

def list_account_invitations(
    db: Session,
    user_id: int,
    current_manager: User,
    limit: int = 20,
    offset: int = 0,
) -> list[InvitationOut]:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can view invitation history",
        )

    if user_id < 1:
        raise HTTPException(
            status_code=422,
            detail="User ID must be greater than zero",
        )

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        existing_user_id = db.scalar(
            select(User.id).where(User.id == user_id)
        )

        if existing_user_id is None:
            raise HTTPException(
                status_code=404,
                detail="User not found",
            )

        invitations = db.scalars(
            select(AccountInvitation)
            .where(AccountInvitation.user_id == user_id)
            .order_by(AccountInvitation.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()

        # InvitationOut excludes token_hash and raw tokens.
        return [
            InvitationOut.model_validate(invitation)
            for invitation in invitations
        ]

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing invitations"
        )

        raise HTTPException(
            status_code=503,
            detail="Invitation history is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None