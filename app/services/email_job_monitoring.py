import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.email_jobs import EmailJobSummaryOut
from model import (
    BackgroundJob,
    JobStatus,
    Notification,
    NotificationChannel,
    NotificationDelivery,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# READ A VALID SAVED RESOLUTION
#
# Never return arbitrary payload contents.
# Invalid resolution data must not break the entire list.
# ============================================================

def _read_resolution(
    job: BackgroundJob,
) -> dict | None:
    if job.status != JobStatus.cancelled:
        return None

    if not isinstance(job.payload, dict):
        return None

    saved = job.payload.get("email_resolution")

    if not isinstance(saved, dict):
        return None

    if saved.get("action") != "closed_without_resend":
        return None

    manager_id = saved.get("manager_id")
    attempt_number = saved.get("attempt_number")
    note = saved.get("note")
    resolved_at_text = saved.get("resolved_at")

    if type(manager_id) is not int or manager_id < 1:
        return None

    if (
        type(attempt_number) is not int
        or attempt_number < 1
        or attempt_number != job.attempts
    ):
        return None

    if (
        not isinstance(note, str)
        or not 10 <= len(note.strip()) <= 1000
    ):
        return None

    if (
        not isinstance(resolved_at_text, str)
        or len(resolved_at_text) > 100
    ):
        return None

    try:
        resolved_at = datetime.fromisoformat(resolved_at_text)
    except ValueError:
        return None

    if (
        resolved_at.tzinfo is None
        or resolved_at.utcoffset() is None
    ):
        return None

    return {
        "manager_id": manager_id,
        "note": note.strip(),
        "resolved_at": resolved_at.astimezone(timezone.utc),
    }


# ============================================================
# MANAGER'S EMAIL JOB LIST
#
# Only daily report reminder email jobs are included.
# Read-only: never retries, cancels, or changes a job.
# ============================================================

def list_email_jobs(
    db: Session,
    current_manager: User,
    job_status: JobStatus | None = None,
    needs_investigation: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> list[EmailJobSummaryOut]:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can view email jobs",
        )

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        now = datetime.now(timezone.utc)

        expired_running_job = and_(
            BackgroundJob.status == JobStatus.running,
            BackgroundJob.locked_until.is_not(None),
            BackgroundJob.locked_until <= now,
        )

        statement = select(BackgroundJob).where(
            BackgroundJob.job_type == "daily_report_reminder_email"
        )

        if job_status is not None:
            statement = statement.where(
                BackgroundJob.status == job_status
            )

        if needs_investigation:
            statement = statement.where(
                or_(
                    BackgroundJob.payload.contains({
                        "email_recovery_needed": True,
                    }),
                    expired_running_job,
                )
            )

        statement = (
            statement
            .order_by(
                BackgroundJob.scheduled_at.desc(),
                BackgroundJob.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )

        jobs = db.scalars(statement).all()

        if not jobs:
            return []

        # ----------------------------------------------------
        # Extract valid notification IDs and saved resolutions.
        # ----------------------------------------------------

        notification_ids = set()
        resolutions = {}
        resolver_ids = set()

        for job in jobs:
            if isinstance(job.payload, dict):
                notification_id = job.payload.get("notification_id")

                if (
                    type(notification_id) is int
                    and notification_id > 0
                ):
                    notification_ids.add(notification_id)

            saved_resolution = _read_resolution(job)

            if saved_resolution is not None:
                resolutions[job.id] = saved_resolution
                resolver_ids.add(saved_resolution["manager_id"])

        recipients = {}
        latest_deliveries = {}
        resolver_names = {}

        # ----------------------------------------------------
        # Fetch resolution authors in one query.
        #
        # Include inactive accounts: their historical actions
        # must remain attributable.
        # ----------------------------------------------------

        if resolver_ids:
            resolver_rows = db.execute(
                select(
                    User.id.label("manager_id"),
                    User.full_name.label("manager_name"),
                )
                .where(User.id.in_(resolver_ids))
            ).mappings().all()

            resolver_names = {
                row["manager_id"]: row["manager_name"]
                for row in resolver_rows
            }

        if notification_ids:
            # Fetch recipient metadata in one query.
            recipient_rows = db.execute(
                select(
                    Notification.id.label("notification_id"),
                    Notification.recipient_id.label("employee_id"),
                    User.full_name.label("employee_name"),
                )
                .select_from(Notification)
                .outerjoin(
                    User,
                    User.id == Notification.recipient_id,
                )
                .where(Notification.id.in_(notification_ids))
            ).mappings().all()

            recipients = {
                row["notification_id"]: row
                for row in recipient_rows
            }

            # Find the latest email attempt per notification.
            # In-app delivery records are excluded.
            newer_delivery = aliased(NotificationDelivery)

            has_newer_attempt = (
                select(newer_delivery.id)
                .where(
                    newer_delivery.notification_id
                    == NotificationDelivery.notification_id,
                    newer_delivery.channel
                    == NotificationChannel.email,
                    newer_delivery.attempt_number
                    > NotificationDelivery.attempt_number,
                )
                .correlate(NotificationDelivery)
                .exists()
            )

            delivery_rows = db.execute(
                select(
                    NotificationDelivery.notification_id,
                    NotificationDelivery.status,
                    NotificationDelivery.attempted_at,
                    NotificationDelivery.error_summary,
                )
                .where(
                    NotificationDelivery.notification_id.in_(
                        notification_ids
                    ),
                    NotificationDelivery.channel
                    == NotificationChannel.email,
                    ~has_newer_attempt,
                )
            ).mappings().all()

            latest_deliveries = {
                row["notification_id"]: row
                for row in delivery_rows
            }

        # ----------------------------------------------------
        # Build safe operational summaries.
        # ----------------------------------------------------

        results = []

        allowed_results = {
            "sent",
            "retry_scheduled",
            "failed",
            "delivery_unknown",
        }

        for job in jobs:
            payload_valid = isinstance(job.payload, dict)
            payload = job.payload if payload_valid else {}

            notification_id = payload.get("notification_id")

            if (
                type(notification_id) is not int
                or notification_id < 1
            ):
                notification_id = None

            recipient = recipients.get(notification_id)
            delivery = latest_deliveries.get(notification_id)
            saved_resolution = resolutions.get(job.id)

            lease_expired = (
                job.status == JobStatus.running
                and job.locked_until is not None
                and job.locked_until <= now
            )

            recovery_needed = (
                payload.get("email_recovery_needed") is True
                or lease_expired
            )

            last_result = payload.get("email_last_result")

            if (
                not isinstance(last_result, str)
                or last_result not in allowed_results
            ):
                last_result = None

            if not payload_valid:
                error_summary = "The job payload is invalid."

            elif notification_id is None:
                error_summary = (
                    "The notification reference is missing or invalid."
                )

            elif recipient is None:
                error_summary = (
                    "The referenced notification was not found."
                )

            elif delivery is not None:
                # Delivery services store sanitized messages.
                error_summary = delivery["error_summary"]

                if error_summary is not None:
                    error_summary = error_summary[:1000]

            else:
                error_summary = None

            # Surface malformed resolution metadata without
            # treating it as a valid completed investigation.
            if (
                "email_resolution" in payload
                and saved_resolution is None
            ):
                resolution_error = (
                    "The saved resolution metadata is invalid "
                    "or inconsistent with the job."
                )

                error_summary = (
                    f"{resolution_error} {error_summary}"
                    if error_summary
                    else resolution_error
                )[:1000]

            resolved_by_id = (
                saved_resolution["manager_id"]
                if saved_resolution is not None
                else None
            )

            results.append(
                EmailJobSummaryOut(
                    job_id=job.id,
                    status=job.status,
                    attempts=job.attempts,
                    scheduled_at=job.scheduled_at,
                    next_attempt_at=job.next_attempt_at,
                    locked_until=job.locked_until,
                    completed_at=job.completed_at,
                    notification_id=notification_id,
                    employee_id=(
                        recipient["employee_id"]
                        if recipient is not None
                        else None
                    ),
                    employee_name=(
                        recipient["employee_name"]
                        if recipient is not None
                        else None
                    ),
                    recovery_needed=recovery_needed,
                    lease_expired=lease_expired,
                    last_result=last_result,
                    latest_delivery_status=(
                        delivery["status"]
                        if delivery is not None
                        else None
                    ),
                    latest_attempted_at=(
                        delivery["attempted_at"]
                        if delivery is not None
                        else None
                    ),
                    error_summary=error_summary,
                    resolved=saved_resolution is not None,
                    resolved_by_id=resolved_by_id,
                    resolved_by_name=resolver_names.get(
                        resolved_by_id
                    ),
                    resolved_at=(
                        saved_resolution["resolved_at"]
                        if saved_resolution is not None
                        else None
                    ),
                    resolution_note=(
                        saved_resolution["note"]
                        if saved_resolution is not None
                        else None
                    ),
                )
            )

        return results

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing email jobs"
        )

        raise HTTPException(
            status_code=503,
            detail="Email job monitoring is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None