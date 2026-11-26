"""User listing, employee deactivation, and reactivation."""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, Response
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.core.users import UserOut
from model import AuditEvent, AuthSession, User, UserRole


logger = logging.getLogger(__name__)


# ============================================================
# SHARED CHECKS
# Authentication is performed by the router dependency.
# ============================================================

def _error(status_code: int, detail: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers={"Cache-Control": "no-store"},
    )


def _require_active_manager(user: User) -> None:
    if (
        not user.is_active
        or user.role != UserRole.admin_manager
    ):
        raise _error(
            403,
            "Only an active Admin/Manager can perform this action",
        )


def _require_manager_write(
    user: User,
    x_requested_with: str,
) -> None:
    _require_active_manager(user)

    if x_requested_with != "office-pms":
        raise _error(
            403,
            "Required request header is missing or invalid",
        )


def _validate_user_id(user_id: int) -> None:
    if user_id < 1:
        raise _error(422, "User ID must be greater than zero")


# ============================================================
# LIST USERS — MANAGER ONLY
# ============================================================

def list_users(
    *,
    response: Response,
    is_active: bool | None,
    role: UserRole | None,
    limit: int,
    offset: int,
    current_manager: User,
    db: Session,
):
    _require_active_manager(current_manager)

    if not 1 <= limit <= 100 or offset < 0:
        raise _error(
            422,
            "Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        statement = select(User)

        if is_active is not None:
            statement = statement.where(
                User.is_active == is_active
            )

        if role is not None:
            statement = statement.where(User.role == role)

        statement = (
            statement
            .order_by(User.id)
            .offset(offset)
            .limit(limit)
        )

        users = db.scalars(statement).all()

        # Password hashes and authentication secrets are excluded.
        result = [
            UserOut.model_validate(user)
            for user in users
        ]

    except SQLAlchemyError:
        db.rollback()
        logger.error("Database operation failed listing users")

        raise _error(
            503,
            "User listing is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# DEACTIVATE EMPLOYEE
#
# Disable access immediately and revoke all sessions.
# Preserve assignments, memberships, reports, and history.
# Outstanding work does not prevent disabling an account.
# ============================================================

def deactivate_employee(
    *,
    user_id: int,
    response: Response,
    current_manager: User,
    db: Session,
    x_requested_with: str,
):
    _require_manager_write(current_manager, x_requested_with)
    _validate_user_id(user_id)

    try:
        # Login and password-reset operations must coordinate
        # through the same account lock.
        user = db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if user is None:
            raise _error(404, "User not found")

        if user.role != UserRole.employee:
            raise _error(
                403,
                "This endpoint can only deactivate employees",
            )

        # Unaccepted invitations have their own management flow.
        if not user.password_hash:
            raise _error(
                409,
                "This account has not completed invitation acceptance",
            )

        was_active = user.is_active
        user.is_active = False

        now = datetime.now(timezone.utc)

        # Repeat this even when the account is already inactive,
        # so any remaining unrevoked sessions are invalidated.
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

        # Repeated requests do not create duplicate audit events.
        if was_active:
            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="employee_deactivated",
                    record_type="user",
                    record_id=user.id,
                    change_summary={
                        "is_active": False,
                    },
                )
            )

        db.flush()
        result = UserOut.model_validate(user)
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()
        logger.error(
            "Database operation failed deactivating employee"
        )

        raise _error(
            503,
            "Account deactivation is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result


# ============================================================
# REACTIVATE EMPLOYEE
#
# Previously revoked sessions remain revoked.
# The employee must log in again after reactivation.
# ============================================================

def reactivate_employee(
    *,
    user_id: int,
    response: Response,
    current_manager: User,
    db: Session,
    x_requested_with: str,
):
    _require_manager_write(current_manager, x_requested_with)
    _validate_user_id(user_id)

    try:
        user = db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if user is None:
            raise _error(404, "User not found")

        if user.role != UserRole.employee:
            raise _error(
                403,
                "This endpoint can only reactivate employees",
            )

        if not user.password_hash:
            raise _error(
                409,
                "This account must complete invitation acceptance first",
            )

        if not user.is_active:
            now = datetime.now(timezone.utc)

            # Invalidate any remaining old sessions before enabling.
            # Never clear revoked_at on an existing session.
            db.execute(
                update(AuthSession)
                .where(
                    AuthSession.user_id == user.id,
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )

            user.is_active = True

            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="employee_reactivated",
                    record_type="user",
                    record_id=user.id,
                    change_summary={
                        "is_active": True,
                    },
                )
            )

        # Calling this for an already-active employee is a no-op.
        db.flush()
        result = UserOut.model_validate(user)
        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()
        logger.error(
            "Database operation failed reactivating employee"
        )

        raise _error(
            503,
            "Account reactivation is temporarily unavailable",
        ) from None

    response.headers["Cache-Control"] = "no-store"
    return result