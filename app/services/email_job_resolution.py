import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from model import (
    AuditEvent,
    BackgroundJob,
    JobStatus,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# CLOSE AN UNCERTAIN EMAIL DELIVERY
#
# Eligible jobs:
# 1. Failed jobs with a recorded delivery_unknown outcome.
# 2. Running jobs with an expired lease, after the manager
#    explicitly confirms that the worker has stopped.
#
# This function never sends or requeues an email.
# Existing delivery-attempt records remain unchanged.
#
# Confirmation is an operational statement by the manager;
# this function cannot stop or inspect the worker process.
# ============================================================

def resolve_email_job(
    db: Session,
    job_id: int,
    expected_attempt_number: int,
    resolution_note: str,
    current_manager: User,
    *,
    worker_stopped_confirmed: bool = False,
) -> dict:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Manager permission is required",
        )

    if job_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Job ID must be greater than zero",
        )

    if expected_attempt_number < 1:
        raise HTTPException(
            status_code=422,
            detail="Attempt number must be greater than zero",
        )

    if type(worker_stopped_confirmed) is not bool:
        raise HTTPException(
            status_code=422,
            detail="Worker confirmation must be true or false",
        )

    note = resolution_note.strip()

    if not 10 <= len(note) <= 1000:
        raise HTTPException(
            status_code=422,
            detail=(
                "Resolution note must contain "
                "between 10 and 1000 characters"
            ),
        )

    try:
        # Result recording and manual resolution lock the same job.
        job = db.scalar(
            select(BackgroundJob)
            .where(
                BackgroundJob.id == job_id,
                BackgroundJob.job_type
                == "daily_report_reminder_email",
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if job is None:
            raise HTTPException(
                status_code=404,
                detail="Email job was not found",
            )

        if job.attempts != expected_attempt_number:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The email attempt changed; "
                    "refresh the job before resolving it"
                ),
            )

        payload = job.payload

        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=409,
                detail=(
                    "The email job has invalid tracking data "
                    "and requires technical investigation"
                ),
            )

        existing_resolution = payload.get("email_resolution")

        # ----------------------------------------------------
        # IDEMPOTENT REPEAT
        # Preserve the original resolution and audit event.
        # ----------------------------------------------------

        if (
            job.status == JobStatus.cancelled
            and isinstance(existing_resolution, dict)
            and existing_resolution.get("action")
            == "closed_without_resend"
        ):
            if (
                existing_resolution.get("manager_id")
                != current_manager.id
                or existing_resolution.get("note") != note
                or existing_resolution.get("attempt_number")
                != expected_attempt_number
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "This email job already has a different "
                        "resolution; its original record is preserved"
                    ),
                )

            result = {
                "job_id": job.id,
                "status": job.status,
                "resolution": dict(existing_resolution),
            }

            db.commit()
            return result

        # Read time after acquiring the lock.
        resolved_at = datetime.now(timezone.utc)

        previous_status = job.status
        previous_lease = job.locked_until
        closing_expired_running = False

        # ----------------------------------------------------
        # RUNNING ATTEMPT
        # Expiry alone does not prove that the worker stopped.
        # ----------------------------------------------------

        if job.status == JobStatus.running:
            if (
                job.locked_until is None
                or job.locked_until > resolved_at
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "A running attempt can only be closed after "
                        "its recorded worker lease expires"
                    ),
                )

            if not worker_stopped_confirmed:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Confirm that the worker processing this attempt "
                        "has stopped before closing it. "
                        "Lease expiry alone is not sufficient."
                    ),
                )

            closing_expired_running = True

        # ----------------------------------------------------
        # FAILED ATTEMPT
        # Keep the existing delivery_unknown closure workflow.
        # ----------------------------------------------------

        elif (
            job.status != JobStatus.failed
            or payload.get("email_last_result")
            != "delivery_unknown"
            or payload.get("email_last_result_attempt")
            != job.attempts
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Only an uncertain failed delivery or an expired "
                    "running attempt with worker-stop confirmation "
                    "can be closed through this action"
                ),
            )

        # ----------------------------------------------------
        # RECORD RESOLUTION
        # ----------------------------------------------------

        resolution = {
            "action": "closed_without_resend",
            "manager_id": current_manager.id,
            "attempt_number": job.attempts,
            "note": note,
            "resolved_at": resolved_at.isoformat(),
            "previous_status": previous_status.value,
            "previous_lease_expires_at": (
                previous_lease.isoformat()
                if previous_lease is not None
                else None
            ),
            "worker_stopped_confirmed": (
                worker_stopped_confirmed
                if closing_expired_running
                else False
            ),
        }

        updated_payload = {
            **payload,
            "email_recovery_needed": False,
            "email_resolution": resolution,
        }

        if closing_expired_running:
            # No trustworthy result was recorded for this attempt.
            # Preserve older outcome metadata in the resolution
            # before identifying the current outcome as unknown.
            resolution["previous_email_last_result"] = payload.get(
                "email_last_result"
            )
            resolution["previous_email_last_result_attempt"] = (
                payload.get("email_last_result_attempt")
            )

            updated_payload.update({
                "email_last_result": "delivery_unknown",
                "email_last_result_attempt": job.attempts,
            })

        # Terminal closure prevents the normal worker from claiming
        # this job again. Clearing the lease also invalidates its claim.
        job.status = JobStatus.cancelled
        job.locked_until = None
        job.next_attempt_at = None
        job.completed_at = None
        job.payload = updated_payload

        # Do not change NotificationDelivery records:
        # manager closure is not an SMTP result.
        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="email_job_resolved_without_resend",
                record_type="background_job",
                record_id=job.id,
                change_summary=dict(resolution),
            )
        )

        db.flush()

        result = {
            "job_id": job.id,
            "status": job.status,
            "resolution": dict(resolution),
        }

        db.commit()
        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while resolving an email job"
        )

        raise HTTPException(
            status_code=503,
            detail="Email job resolution is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None