import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from model import AuditEvent, BackgroundJob, JobStatus


logger = logging.getLogger(__name__)


# ============================================================
# FLAG EXPIRED RUNNING EMAIL JOBS
#
# An expired lease does not prove that sending failed.
# Gmail may have accepted the email before the worker stopped.
#
# Therefore:
# - Never automatically requeue these jobs.
# - Never change delivery-attempt records here.
# - Preserve the claim so a slow worker can save its result.
#
# Returns the number of jobs flagged during this pass.
# ============================================================

def flag_expired_email_jobs(
    db: Session,
) -> int:
    try:
        now = datetime.now(timezone.utc)

        jobs = db.scalars(
            select(BackgroundJob)
            .where(
                BackgroundJob.job_type
                == "daily_report_reminder_email",
                BackgroundJob.status == JobStatus.running,
                BackgroundJob.locked_until.is_not(None),
                BackgroundJob.locked_until <= now,

                # Do not flag or audit the same unresolved job
                # repeatedly on every worker pass.
                ~BackgroundJob.payload.contains({
                    "email_recovery_needed": True,
                }),
            )
            .order_by(
                BackgroundJob.locked_until.asc(),
                BackgroundJob.id.asc(),
            )
            .limit(settings.email_worker_batch_size)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        ).all()

        flagged_job_ids = []

        for job in jobs:
            if not isinstance(job.payload, dict):
                # Invalid routing data cannot be safely used.
                # Preserve the original payload for investigation.
                job.status = JobStatus.failed

                db.add(
                    AuditEvent(
                        actor_id=None,
                        action="email_job_recovery_required",
                        record_type="background_job",
                        record_id=job.id,
                        change_summary={
                            "reason": "expired_job_invalid_payload",
                            "attempt_number": job.attempts,
                            "detected_at": now.isoformat(),
                        },
                    )
                )

                flagged_job_ids.append(job.id)
                continue

            job.payload = {
                **job.payload,
                "email_recovery_needed": True,
                "email_recovery_reason": "worker_lease_expired",
                "email_recovery_detected_at": now.isoformat(),
            }

            # Keep status=running and preserve locked_until.
            # The result-recording service can still verify
            # this exact attempt if the original worker returns.
            db.add(
                AuditEvent(
                    actor_id=None,
                    action="email_job_recovery_required",
                    record_type="background_job",
                    record_id=job.id,
                    change_summary={
                        "reason": "worker_lease_expired",
                        "attempt_number": job.attempts,
                        "lease_expired_at": job.locked_until.isoformat(),
                        "detected_at": now.isoformat(),
                    },
                )
            )

            flagged_job_ids.append(job.id)

        db.flush()
        db.commit()

        for job_id in flagged_job_ids:
            logger.warning(
                "Email job needs investigation: job_id=%s. "
                "Automatic resending is disabled for this job.",
                job_id,
            )

        return len(flagged_job_ids)

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while checking expired email jobs"
        )

        raise HTTPException(
            status_code=503,
            detail="Expired email job checking is temporarily unavailable",
        ) from None