import logging
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.email_queue import queue_daily_report_email
from config import settings
from model import (
    DailyReport,
    DeliveryStatus,
    LeaveRequest,
    LeaveStatus,
    Notification,
    NotificationChannel,
    NotificationDelivery,
    OfficeHoliday,
    ReportRequirement,
    ReportRevision,
    RequirementState,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# INTERNAL REMINDER CREATION
#
# Does not commit.
# The public wrapper commits the notification, in-app delivery,
# and email job together, or rolls back the transaction.
# ============================================================

def _create_daily_report_reminder(
    db: Session,
    user_id: int,
    now: datetime | None,
) -> bool:
    # Submission and leave workflows also lock the employee.
    # This coordinates reminders with those operations.
    employee = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if (
        employee is None
        or not employee.is_active
        or employee.role != UserRole.employee
    ):
        return False

    office_timezone = ZoneInfo(settings.app_timezone)

    checked_at = (
        now.astimezone(timezone.utc)
        if now is not None
        else datetime.now(timezone.utc)
    )

    office_today = checked_at.astimezone(office_timezone).date()

    # Saturday and Sunday do not require reminders.
    if office_today.weekday() >= 5:
        return False

    reminder_start = datetime.combine(
        office_today,
        time(hour=16, minute=10),
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    reminder_end = datetime.combine(
        office_today,
        time(hour=16, minute=30),
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    # Allow catch-up within the pre-deadline reminder window.
    if not reminder_start <= checked_at < reminder_end:
        return False

    requirement = db.scalar(
        select(ReportRequirement)
        .where(
            ReportRequirement.user_id == employee.id,
            ReportRequirement.work_date == office_today,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if requirement is None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Today's reporting requirement is missing; "
                "run the requirement worker first"
            ),
        )

    if requirement.requirement_state != RequirementState.required:
        return False

    # --------------------------------------------------------
    # Live exemption checks.
    # Do not rely only on a previously generated requirement.
    # --------------------------------------------------------

    holiday_id = db.scalar(
        select(OfficeHoliday.id)
        .where(OfficeHoliday.holiday_date == office_today)
        .limit(1)
    )

    if holiday_id is not None:
        return False

    leave_id = db.scalar(
        select(LeaveRequest.id)
        .where(
            LeaveRequest.user_id == employee.id,
            LeaveRequest.status == LeaveStatus.approved,
            LeaveRequest.start_date <= office_today,
            LeaveRequest.end_date >= office_today,
        )
        .limit(1)
    )

    # Both approved full-day and half-day leave are exempt.
    if leave_id is not None:
        return False

    # --------------------------------------------------------
    # A previous submission skips this reminder, even if
    # the employee currently has a correction draft.
    # --------------------------------------------------------

    report_id = db.scalar(
        select(DailyReport.id)
        .where(DailyReport.requirement_id == requirement.id)
    )

    if report_id is not None:
        submitted_revision_id = db.scalar(
            select(ReportRevision.id)
            .where(
                ReportRevision.report_id == report_id,
                ReportRevision.submitted_at.is_not(None),
            )
            .limit(1)
        )

        if submitted_revision_id is not None:
            return False

    # Recheck time after database work and lock waits.
    created_at = (
        now.astimezone(timezone.utc)
        if now is not None
        else datetime.now(timezone.utc)
    )

    effective_end = min(reminder_end, requirement.due_at)

    if not reminder_start <= created_at < effective_end:
        return False

    deadline_text = requirement.due_at.astimezone(
        office_timezone
    ).strftime("%I:%M %p").lstrip("0")

    message = (
        f"Please submit your daily report for "
        f"{office_today.isoformat()} by {deadline_text} "
        f"({settings.app_timezone})."
    )

    deduplication_key = (
        f"daily-report-reminder:"
        f"{employee.id}:{office_today.isoformat()}"
    )

    # --------------------------------------------------------
    # Insert once, protected by the database unique constraint.
    # Existing notification text and read status are preserved.
    # --------------------------------------------------------

    notification_id = db.scalar(
        insert(Notification)
        .values(
            recipient_id=employee.id,
            event_type="daily_report_reminder",
            message=message,
            report_id=report_id,
            created_at=created_at,
            read_at=None,
            deduplication_key=deduplication_key,
        )
        .on_conflict_do_nothing(
            index_elements=[Notification.deduplication_key]
        )
        .returning(Notification.id)
    )

    notification_created = notification_id is not None

    if notification_created:
        # "sent" means available in the in-app inbox.
        # It does not mean the employee has read it.
        db.add(
            NotificationDelivery(
                notification_id=notification_id,
                channel=NotificationChannel.in_app,
                attempt_number=1,
                status=DeliveryStatus.sent,
                attempted_at=created_at,
            )
        )

    else:
        # Retrieve the existing reminder so its email can be
        # queued if email was enabled after reminder creation.
        notification_id = db.scalar(
            select(Notification.id)
            .where(
                Notification.deduplication_key == deduplication_key,
                Notification.recipient_id == employee.id,
                Notification.event_type == "daily_report_reminder",
            )
        )

        if notification_id is None:
            raise HTTPException(
                status_code=409,
                detail="The reminder changed; retry the operation",
            )

    # --------------------------------------------------------
    # Queue email without sending it.
    #
    # The helper skips queueing when email is disabled and
    # returns the existing job if it was already queued.
    # It does not commit.
    # --------------------------------------------------------

    queue_daily_report_email(
        db=db,
        notification_id=notification_id,
        requirement_id=requirement.id,
        now=created_at,
    )

    db.flush()

    return notification_created


# ============================================================
# PUBLIC WORKER SERVICE
#
# Internal worker use only; not a public API endpoint.
# Use a separate database session per employee.
#
# True  -> a NEW in-app notification was created.
# False -> skipped or the in-app notification already existed.
#          An existing notification may still get an email job.
#
# Optional aware datetime is for controlled tests.
# Production workers should leave now unset.
# ============================================================

def create_daily_report_reminder(
    db: Session,
    user_id: int,
    now: datetime | None = None,
) -> bool:
    if user_id < 1:
        raise ValueError("user_id must be greater than zero")

    if now is not None:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must include timezone information")

    try:
        created = _create_daily_report_reminder(
            db=db,
            user_id=user_id,
            now=now,
        )

        # Commits all changes and releases locks.
        db.commit()

        return created

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while creating a daily report reminder"
        )

        raise HTTPException(
            status_code=503,
            detail="Daily report reminders are temporarily unavailable",
        ) from None