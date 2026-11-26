from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from config import settings
from model import (
    BackgroundJob,
    JobStatus,
    Notification,
    ReportRequirement,
)


# ============================================================
# QUEUE A DAILY REPORT REMINDER EMAIL
#
# Internal service, not a public API endpoint.
#
# The caller must:
# - Check reminder eligibility.
# - Hold the employee/requirement locks.
# - Commit or roll back the surrounding transaction.
#
# Returns:
# - Job ID when queued or already present.
# - None when email delivery is disabled.
#
# This function never sends email or commits.
# ============================================================

def queue_daily_report_email(
    db: Session,
    notification_id: int,
    requirement_id: int,
    now: datetime | None = None,
) -> int | None:

    if not settings.email_enabled:
        return None

    if notification_id < 1 or requirement_id < 1:
        raise ValueError(
            "Notification and requirement IDs must be greater than zero"
        )

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must include timezone information")

    now = now.astimezone(timezone.utc)

    # --------------------------------------------------------
    # Verify that the notification and requirement belong
    # to the same employee and reporting date.
    # --------------------------------------------------------

    target = db.execute(
        select(
            Notification.recipient_id,
            Notification.event_type,
            Notification.deduplication_key,
            ReportRequirement.work_date,
        )
        .select_from(Notification)
        .join(
            ReportRequirement,
            ReportRequirement.user_id == Notification.recipient_id,
        )
        .where(
            Notification.id == notification_id,
            ReportRequirement.id == requirement_id,
        )
    ).first()

    if target is None:
        raise HTTPException(
            status_code=409,
            detail="The reminder and reporting requirement do not match",
        )

    expected_notification_key = (
        f"daily-report-reminder:"
        f"{target.recipient_id}:{target.work_date.isoformat()}"
    )

    if (
        target.event_type != "daily_report_reminder"
        or target.deduplication_key != expected_notification_key
    ):
        raise HTTPException(
            status_code=409,
            detail="This notification is not the expected daily reminder",
        )

    # --------------------------------------------------------
    # One email job per notification.
    #
    # Store identifiers only. The sending worker will reload
    # the recipient, requirement, and notification, then
    # recheck eligibility before attempting delivery.
    # --------------------------------------------------------

    job_key = f"email:daily-report-reminder:{notification_id}"

    job_id = db.scalar(
        insert(BackgroundJob)
        .values(
            job_type="daily_report_reminder_email",
            payload={
                "notification_id": notification_id,
                "requirement_id": requirement_id,
            },
            scheduled_at=now,
            status=JobStatus.pending,
            attempts=0,
            next_attempt_at=None,
            locked_until=None,
            deduplication_key=job_key,
            completed_at=None,
        )
        .on_conflict_do_nothing(
            index_elements=[BackgroundJob.deduplication_key]
        )
        .returning(BackgroundJob.id)
    )

    if job_id is not None:
        return job_id

    # Already queued: return the original job.
    # Never reset completed, failed, or cancelled jobs here.
    existing_job_id = db.scalar(
        select(BackgroundJob.id)
        .where(BackgroundJob.deduplication_key == job_key)
    )

    if existing_job_id is None:
        raise HTTPException(
            status_code=409,
            detail="The email job changed; retry the reminder operation",
        )

    return existing_job_id