import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from email.utils import make_msgid
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.email_job_claims import EmailJobClaim
from app.services.email_reminder_eligibility import (
    get_reminder_email_skip_reason,
)
from config import settings
from model import (
    AuditEvent,
    BackgroundJob,
    DeliveryStatus,
    JobStatus,
    Notification,
    NotificationChannel,
    NotificationDelivery,
    ReportRequirement,
    User,
)


logger = logging.getLogger(__name__)


# ============================================================
# PREPARED EMAIL
#
# Internal worker data, not an API response.
# Disable automatic repr to avoid logging recipient/message.
# ============================================================

@dataclass(frozen=True, repr=False)
class PreparedReminderEmail:
    job_id: int
    attempt_number: int
    lease_expires_at: datetime

    notification_id: int
    delivery_id: int

    recipient_email: str
    subject: str
    body: str
    message_id: str

    deadline_at: datetime


# ============================================================
# LOCK AND VERIFY THE CLAIM
# Caller handles commit/rollback.
# ============================================================

def _lock_claimed_job(
    db: Session,
    claim: EmailJobClaim,
) -> BackgroundJob | None:
    job = db.scalar(
        select(BackgroundJob)
        .where(BackgroundJob.id == claim.job_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if (
        job is None
        or job.job_type != "daily_report_reminder_email"
        or job.status != JobStatus.running
        or job.attempts != claim.attempt_number
        or job.locked_until != claim.lease_expires_at
        or job.locked_until <= datetime.now(timezone.utc)
    ):
        return None

    return job


# ============================================================
# RECORD A TERMINAL JOB OUTCOME
# No private email text or addresses are included in the audit.
# ============================================================

def _finish_job(
    db: Session,
    job: BackgroundJob,
    status: JobStatus,
    reason: str,
) -> None:
    job.status = status
    job.locked_until = None
    job.next_attempt_at = None

    job.completed_at = (
        datetime.now(timezone.utc)
        if status == JobStatus.completed
        else None
    )

    db.add(
        AuditEvent(
            actor_id=None,
            action="email_job_preparation_finished",
            record_type="background_job",
            record_id=job.id,
            change_summary={
                "status": status.value,
                "reason": reason,
                "attempt_number": job.attempts,
            },
        )
    )


def _fail_invalid_claim_target(
    db: Session,
    claim: EmailJobClaim,
    reason: str,
) -> None:
    job = _lock_claimed_job(db, claim)

    if job is not None:
        _finish_job(
            db=db,
            job=job,
            status=JobStatus.failed,
            reason=reason,
        )

    db.commit()


# ============================================================
# PREPARE ONE CLAIMED REMINDER EMAIL
#
# Use a fresh database session.
#
# Lock order:
# employee -> requirement -> notification -> job -> deliveries.
#
# Returns a prepared email, or None when no email should
# be sent from this call.
# ============================================================

def prepare_claimed_reminder_email(
    db: Session,
    claim: EmailJobClaim,
) -> PreparedReminderEmail | None:
    try:
        # Read routing information before acquiring locks.
        initial_job = db.scalar(
            select(BackgroundJob)
            .where(
                BackgroundJob.id == claim.job_id,
                BackgroundJob.job_type
                == "daily_report_reminder_email",
                BackgroundJob.status == JobStatus.running,
                BackgroundJob.attempts == claim.attempt_number,
            )
            .execution_options(populate_existing=True)
        )

        if initial_job is None:
            db.commit()
            return None

        payload = initial_job.payload

        if not isinstance(payload, dict):
            _fail_invalid_claim_target(
                db, claim, "invalid_job_payload"
            )
            return None

        notification_id = payload.get("notification_id")
        requirement_id = payload.get("requirement_id")

        # Reject booleans and strings as identifiers.
        if (
            type(notification_id) is not int
            or type(requirement_id) is not int
            or notification_id < 1
            or requirement_id < 1
        ):
            _fail_invalid_claim_target(
                db, claim, "invalid_job_identifiers"
            )
            return None

        recipient_id = db.scalar(
            select(Notification.recipient_id)
            .where(Notification.id == notification_id)
        )

        if recipient_id is None:
            _fail_invalid_claim_target(
                db, claim, "notification_missing"
            )
            return None

        employee = db.scalar(
            select(User)
            .where(User.id == recipient_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        requirement = db.scalar(
            select(ReportRequirement)
            .where(ReportRequirement.id == requirement_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        notification = db.scalar(
            select(Notification)
            .where(Notification.id == notification_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        job = _lock_claimed_job(db, claim)

        if job is None:
            db.commit()
            return None

        # Recheck payload after locking the job.
        locked_payload = job.payload

        if (
            not isinstance(locked_payload, dict)
            or type(locked_payload.get("notification_id")) is not int
            or type(locked_payload.get("requirement_id")) is not int
            or locked_payload["notification_id"] != notification_id
            or locked_payload["requirement_id"] != requirement_id
        ):
            _finish_job(
                db, job, JobStatus.failed, "job_payload_changed"
            )
            db.commit()
            return None

        if (
            employee is None
            or requirement is None
            or notification is None
        ):
            _finish_job(
                db, job, JobStatus.failed, "reminder_target_missing"
            )
            db.commit()
            return None

        # ----------------------------------------------------
        # Recheck date, deadline, leave, holiday, and submission.
        # ----------------------------------------------------

        skip_reason = get_reminder_email_skip_reason(
            db=db,
            employee=employee,
            requirement=requirement,
            notification=notification,
        )

        if skip_reason == "before_reminder_window":
            # Preserve the job for the proper sending time.
            next_attempt_at = datetime.combine(
                requirement.work_date,
                time(hour=16, minute=10),
                tzinfo=ZoneInfo(settings.app_timezone),
            ).astimezone(timezone.utc)

            job.status = JobStatus.pending
            job.next_attempt_at = next_attempt_at
            job.locked_until = None
            job.completed_at = None

            db.add(
                AuditEvent(
                    actor_id=None,
                    action="email_job_postponed",
                    record_type="background_job",
                    record_id=job.id,
                    change_summary={
                        "reason": skip_reason,
                        "next_attempt_at": next_attempt_at.isoformat(),
                    },
                )
            )

            db.commit()
            return None

        if skip_reason is not None:
            _finish_job(
                db, job, JobStatus.cancelled, skip_reason
            )
            db.commit()
            return None

        # ----------------------------------------------------
        # Inspect previous email attempts.
        # Never prepare another send after recorded acceptance.
        # ----------------------------------------------------

        deliveries = db.scalars(
            select(NotificationDelivery)
            .where(
                NotificationDelivery.notification_id
                == notification.id,
                NotificationDelivery.channel
                == NotificationChannel.email,
            )
            .order_by(NotificationDelivery.attempt_number)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        if any(
            delivery.status == DeliveryStatus.sent
            for delivery in deliveries
        ):
            _finish_job(
                db, job, JobStatus.completed, "email_already_accepted"
            )
            db.commit()
            return None

        # A repeated preparation call must not return another
        # sendable message for the same processing attempt.
        if any(
            delivery.attempt_number == claim.attempt_number
            and delivery.status == DeliveryStatus.pending
            for delivery in deliveries
        ):
            db.commit()
            return None

        # A previous pending attempt has an unresolved outcome.
        # Do not assume it is safe to resend.
        if any(
            delivery.status == DeliveryStatus.pending
            for delivery in deliveries
        ):
            _finish_job(
                db, job, JobStatus.failed, "previous_delivery_unresolved"
            )
            db.commit()
            return None

        if any(
            delivery.attempt_number >= claim.attempt_number
            for delivery in deliveries
        ):
            _finish_job(
                db, job, JobStatus.failed, "delivery_attempt_conflict"
            )
            db.commit()
            return None

        # ----------------------------------------------------
        # Persist the pending attempt BEFORE contacting SMTP.
        # ----------------------------------------------------

        prepared_at = datetime.now(timezone.utc)

        reminder_end = datetime.combine(
            requirement.work_date,
            time(hour=16, minute=30),
            tzinfo=ZoneInfo(settings.app_timezone),
        ).astimezone(timezone.utc)

        deadline_at = min(reminder_end, requirement.due_at)

        if prepared_at >= deadline_at:
            _finish_job(
                db, job, JobStatus.cancelled, "reminder_deadline_passed"
            )
            db.commit()
            return None

        # Refresh the lease after preparation and lock waits.
        job.locked_until = prepared_at + timedelta(
            seconds=settings.email_job_lease_seconds
        )

        message_id = make_msgid(domain="office-pms.local")

        delivery = NotificationDelivery(
            notification_id=notification.id,
            channel=NotificationChannel.email,
            attempt_number=claim.attempt_number,
            status=DeliveryStatus.pending,
            attempted_at=prepared_at,
            error_summary=None,
        )

        db.add(delivery)
        db.flush()

        # Store operational tracking information in the job.
        # This is our Message-ID, not a Gmail delivery receipt.
        job.payload = {
            **job.payload,
            "email_message_id": message_id,
        }

        prepared = PreparedReminderEmail(
            job_id=job.id,
            attempt_number=claim.attempt_number,
            lease_expires_at=job.locked_until,
            notification_id=notification.id,
            delivery_id=delivery.id,
            recipient_email=employee.email,
            subject=(
                "Daily report reminder — "
                f"{requirement.work_date.isoformat()}"
            ),
            body=notification.message,
            message_id=message_id,
            deadline_at=deadline_at,
        )

        db.commit()

        return prepared

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while preparing a reminder email"
        )

        raise HTTPException(
            status_code=503,
            detail="Email preparation is temporarily unavailable",
        ) from None