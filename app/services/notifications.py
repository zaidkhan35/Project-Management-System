import logging
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.schemas.notifications import (
    NotificationOut,
    NotificationUnreadCountOut,
)
from model import Notification, User, UserRole


logger = logging.getLogger(__name__)


# ============================================================
# LIST MY NOTIFICATIONS
#
# Recipient identity comes from the authenticated session.
# There is no recipient_id parameter to access another inbox.
#
# Reading this list does not mark notifications as read.
# ============================================================

def list_my_notifications(
    db: Session,
    current_user: User,
    unread_only: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> list[NotificationOut]:

    if (
        not current_user.is_active
        or current_user.role not in (
            UserRole.employee,
            UserRole.admin_manager,
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="Your account cannot access notifications",
        )

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        statement = select(Notification).where(
            Notification.recipient_id == current_user.id
        )

        if unread_only:
            statement = statement.where(
                Notification.read_at.is_(None)
            )

        # Newest notifications first.
        # ID provides stable ordering when timestamps match.
        statement = (
            statement
            .order_by(
                Notification.created_at.desc(),
                Notification.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )

        notifications = db.scalars(statement).all()

        return [
            NotificationOut.model_validate(notification)
            for notification in notifications
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing notifications"
        )

        raise HTTPException(
            status_code=503,
            detail="Notifications are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None
# ============================================================
# COUNT MY UNREAD NOTIFICATIONS
#
# Counts the entire inbox, not just one page of results.
# Does not mark notifications as read.
# ============================================================

def count_my_unread_notifications(
    db: Session,
    current_user: User,
) -> NotificationUnreadCountOut:

    if (
        not current_user.is_active
        or current_user.role not in (
            UserRole.employee,
            UserRole.admin_manager,
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="Your account cannot access notifications",
        )

    try:
        unread_count = db.scalar(
            select(func.count(Notification.id))
            .where(
                Notification.recipient_id == current_user.id,
                Notification.read_at.is_(None),
            )
        )

        return NotificationUnreadCountOut(
            unread_count=unread_count or 0,
        )

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while counting unread notifications"
        )

        raise HTTPException(
            status_code=503,
            detail="Unread notification count is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# MARK MY NOTIFICATION AS READ
#
# Locks the notification to handle simultaneous requests.
# Repeated requests preserve the original read_at timestamp.
# ============================================================

def mark_my_notification_read(
    db: Session,
    notification_id: int,
    current_user: User,
) -> NotificationOut:

    if (
        not current_user.is_active
        or current_user.role not in (
            UserRole.employee,
            UserRole.admin_manager,
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="Your account cannot access notifications",
        )

    if notification_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Notification ID must be greater than zero",
        )

    try:
        notification = db.scalar(
            select(Notification)
            .where(
                Notification.id == notification_id,
                Notification.recipient_id == current_user.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        # Return the same response for nonexistent notifications
        # and notifications belonging to someone else.
        if notification is None:
            raise HTTPException(
                status_code=404,
                detail="Notification not found",
            )

        if notification.read_at is None:
            notification.read_at = datetime.now(timezone.utc)

        db.flush()

        # Build the response before commit expires ORM objects.
        result = NotificationOut.model_validate(notification)

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while marking a notification as read"
        )

        raise HTTPException(
            status_code=503,
            detail="Updating notifications is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


