import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from model import AuditEvent, BackgroundJob, JobStatus


logger = logging.getLogger(__name__)


# ============================================================
# CLAIM RESULT
#
# A small immutable result, not a database model.
# The sending service will verify these values again.
# ============================================================

@dataclass(frozen=True)
class EmailJobClaim:
    job_id: int
    attempt_number: int
    lease_expires_at: datetime


# ============================================================
# CLAIM ONE DUE EMAIL JOB
#
# Internal worker operation. Use a fresh session per call.
#
# Only pending jobs are eligible.
# Running jobs are never automatically reclaimed here,
# even if their lease expired.
#
# Returns a claim, or None if this call claimed no job.
# ============================================================

def claim_next_email_job(
    db: Session,
) -> EmailJobClaim | None:

    if not settings.email_enabled:
        return None

    try:
        # Bound the amount of cleanup done in one call.
        # Normally the first eligible job is claimed immediately.
        for _ in range(settings.email_worker_batch_size):
            now = datetime.now(timezone.utc)

            job = db.scalar(
                select(BackgroundJob)
                .where(
                    BackgroundJob.job_type
                    == "daily_report_reminder_email",
                    BackgroundJob.status == JobStatus.pending,
                    BackgroundJob.scheduled_at <= now,
                    or_(
                        BackgroundJob.next_attempt_at.is_(None),
                        BackgroundJob.next_attempt_at <= now,
                    ),
                )
                .order_by(
                    BackgroundJob.scheduled_at.asc(),
                    BackgroundJob.id.asc(),
                )
                .limit(1)
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
            )

            if job is None:
                db.commit()
                return None

            # ------------------------------------------------
            # Handle exhausted pending jobs, including when
            # the configured attempt limit was lowered.
            # ------------------------------------------------

            if job.attempts >= settings.email_max_attempts:
                job.status = JobStatus.failed
                job.locked_until = None
                job.next_attempt_at = None

                db.add(
                    AuditEvent(
                        actor_id=None,
                        action="email_job_attempt_limit_reached",
                        record_type="background_job",
                        record_id=job.id,
                        change_summary={
                            "attempts": job.attempts,
                            "maximum_attempts": settings.email_max_attempts,
                        },
                    )
                )

                # Autoflush is disabled in our SessionLocal.
                # Flush so the next query does not select
                # this same pending job again.
                db.flush()
                continue

            # ------------------------------------------------
            # Reserve the next processing attempt.
            #
            # A claim is not proof that an email was sent.
            # NotificationDelivery will record actual attempts.
            # ------------------------------------------------

            claimed_at = datetime.now(timezone.utc)

            lease_expires_at = claimed_at + timedelta(
                seconds=settings.email_job_lease_seconds
            )

            job.status = JobStatus.running
            job.attempts += 1
            job.locked_until = lease_expires_at
            job.next_attempt_at = None
            job.completed_at = None

            db.flush()

            claim = EmailJobClaim(
                job_id=job.id,
                attempt_number=job.attempts,
                lease_expires_at=lease_expires_at,
            )

            # Persist the reservation before returning it.
            # Other workers now see this job as running.
            db.commit()

            return claim

        # The bounded scan processed only exhausted jobs.
        # A later worker pass can continue scanning.
        db.commit()
        return None

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while claiming an email job"
        )

        raise HTTPException(
            status_code=503,
            detail="Email job claiming is temporarily unavailable",
        ) from None