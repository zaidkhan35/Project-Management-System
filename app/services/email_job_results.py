import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.integrations.email import EmailSendError
from app.services.email_job_preparation import PreparedReminderEmail
from config import settings
from model import (
    AuditEvent,
    BackgroundJob,
    DeliveryStatus,
    JobStatus,
    NotificationChannel,
    NotificationDelivery,
)


logger = logging.getLogger(__name__)


# ============================================================
# RECORD ONE EMAIL ATTEMPT'S RESULT
#
# Provide exactly one:
# - message_id: SMTP accepted the message.
# - error: sending raised EmailSendError.
#
# Never sends an email.
# Use a fresh database session after the SMTP call.
#
# Returns:
# sent, retry_scheduled, failed, or delivery_unknown.
# ============================================================

def record_email_job_result(
    db: Session,
    prepared: PreparedReminderEmail,
    *,
    message_id: str | None = None,
    error: EmailSendError | None = None,
) -> str:
    if (message_id is None) == (error is None):
        raise ValueError(
            "Provide either message_id or error, but not both"
        )

    if error is not None and not isinstance(error, EmailSendError):
        raise ValueError("error must be an EmailSendError")

    if message_id is not None and message_id != prepared.message_id:
        raise ValueError(
            "The accepted Message-ID does not match the prepared email"
        )

    try:
        # Shared lock with manager resolution.
        # Whichever operation acquires this lock first is processed first.
        job = db.scalar(
            select(BackgroundJob)
            .where(BackgroundJob.id == prepared.job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            job is None
            or job.job_type != "daily_report_reminder_email"
            or job.attempts != prepared.attempt_number
        ):
            raise HTTPException(
                status_code=409,
                detail="The email job no longer matches this attempt",
            )

        payload = job.payload

        if (
            not isinstance(payload, dict)
            or payload.get("notification_id")
            != prepared.notification_id
            or payload.get("email_message_id")
            != prepared.message_id
        ):
            raise HTTPException(
                status_code=409,
                detail="The email job tracking information changed",
            )

        # ----------------------------------------------------
        # MANAGER CLOSURE TAKES PRECEDENCE
        #
        # Check before accepting repeated results.
        # Do not change delivery records, recovery flags,
        # resolution notes, or audit history after closure.
        # ----------------------------------------------------

        resolution = payload.get("email_resolution")

        if (
            job.status == JobStatus.cancelled
            or (
                isinstance(resolution, dict)
                and resolution.get("action")
                == "closed_without_resend"
            )
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "The email job was closed or cancelled. "
                    "This delayed result cannot overwrite its closure. "
                    "Do not resend the email."
                ),
            )

        delivery = db.scalar(
            select(NotificationDelivery)
            .where(
                NotificationDelivery.id == prepared.delivery_id,
                NotificationDelivery.notification_id
                == prepared.notification_id,
                NotificationDelivery.channel
                == NotificationChannel.email,
                NotificationDelivery.attempt_number
                == prepared.attempt_number,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if delivery is None:
            raise HTTPException(
                status_code=409,
                detail="The email delivery attempt was not found",
            )

        # ----------------------------------------------------
        # IDEMPOTENT RESULT RECORDING
        # Do not duplicate audits or reschedule an existing retry.
        # ----------------------------------------------------

        previous_result = payload.get("email_last_result")
        previous_attempt = payload.get("email_last_result_attempt")

        if (
            previous_attempt == prepared.attempt_number
            and previous_result in (
                "sent",
                "retry_scheduled",
                "failed",
                "delivery_unknown",
            )
            and delivery.status != DeliveryStatus.pending
        ):
            if (
                (message_id is not None)
                != (previous_result == "sent")
            ):
                raise HTTPException(
                    status_code=409,
                    detail="A conflicting email result is already recorded",
                )

            db.commit()
            return previous_result

        if (
            job.status != JobStatus.running
            or job.locked_until != prepared.lease_expires_at
            or delivery.status != DeliveryStatus.pending
        ):
            raise HTTPException(
                status_code=409,
                detail="The email attempt is no longer awaiting this result",
            )

        # Lease expiry alone does not invalidate a known result.
        # A slow worker may record it if its claim is unchanged
        # and the manager has not closed the job.
        finished_at = datetime.now(timezone.utc)

        job.locked_until = None
        job.next_attempt_at = None
        job.completed_at = None

        # ----------------------------------------------------
        # SMTP ACCEPTED THE MESSAGE
        # Acceptance does not confirm inbox delivery.
        # ----------------------------------------------------

        if message_id is not None:
            delivery.status = DeliveryStatus.sent
            delivery.provider_reference = message_id
            delivery.error_summary = None

            job.status = JobStatus.completed
            job.completed_at = finished_at

            outcome = "sent"

        else:
            delivery.status = DeliveryStatus.failed
            delivery.error_summary = str(error)[:1000]

            if error.delivery_unknown:
                # Do not retry when SMTP acceptance is uncertain.
                job.status = JobStatus.failed

                delivery.error_summary = (
                    "Delivery outcome unknown; manual review required. "
                    + str(error)
                )[:1000]

                outcome = "delivery_unknown"

            else:
                retry_delay = (
                    settings.email_retry_base_seconds
                    * (2 ** (prepared.attempt_number - 1))
                )

                retry_at = finished_at + timedelta(
                    seconds=retry_delay
                )

                can_retry = (
                    settings.email_enabled
                    and error.retryable
                    and prepared.attempt_number
                    < settings.email_max_attempts
                    and retry_at < prepared.deadline_at
                )

                if can_retry:
                    job.status = JobStatus.pending
                    job.next_attempt_at = retry_at
                    outcome = "retry_scheduled"

                else:
                    job.status = JobStatus.failed
                    outcome = "failed"

        # ----------------------------------------------------
        # SAVE OUTCOME
        # ----------------------------------------------------

        job.payload = {
            **payload,
            "email_last_result": outcome,
            "email_last_result_attempt": prepared.attempt_number,
            "email_recovery_needed": outcome == "delivery_unknown",
        }

        db.add(
            AuditEvent(
                actor_id=None,
                action="email_delivery_result_recorded",
                record_type="background_job",
                record_id=job.id,
                change_summary={
                    "notification_id": prepared.notification_id,
                    "delivery_id": delivery.id,
                    "attempt_number": prepared.attempt_number,
                    "outcome": outcome,
                    "finished_at": finished_at.isoformat(),
                    "next_attempt_at": (
                        job.next_attempt_at.isoformat()
                        if job.next_attempt_at is not None
                        else None
                    ),
                },
            )
        )

        db.flush()
        db.commit()

        return outcome

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while recording an email result"
        )

        raise HTTPException(
            status_code=503,
            detail="Email result recording is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None