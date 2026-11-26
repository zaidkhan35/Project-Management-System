import argparse
import logging
from datetime import datetime, timezone
from threading import Event

from fastapi import HTTPException

from app.integrations.email import EmailSendError, send_email
from app.services.email_job_claims import (
    EmailJobClaim,
    claim_next_email_job,
)
from app.services.email_job_preparation import (
    prepare_claimed_reminder_email,
)
from app.services.email_job_recovery import flag_expired_email_jobs
from app.services.email_job_results import record_email_job_result
from config import settings
from database import SessionLocal


logger = logging.getLogger(__name__)


# ============================================================
# PROCESS ONE CLAIMED JOB
#
# Database sessions close before contacting SMTP.
# Sending is attempted at most once by this function.
#
# If result recording fails, never immediately resend.
# The unresolved running job remains for recovery.
# ============================================================

def process_claim(claim: EmailJobClaim) -> str:
    try:
        with SessionLocal() as db:
            prepared = prepare_claimed_reminder_email(
                db=db,
                claim=claim,
            )

    except HTTPException as exc:
        logger.error(
            "Email preparation failed: job_id=%s status=%s",
            claim.job_id,
            exc.status_code,
        )
        return "unresolved"

    except Exception:
        logger.error(
            "Unexpected email preparation failure: job_id=%s",
            claim.job_id,
        )
        return "unresolved"

    if prepared is None:
        return "skipped"

    message_id = None
    send_error = None

    now = datetime.now(timezone.utc)

    # Check again immediately before starting SMTP.
    if now >= prepared.deadline_at:
        send_error = EmailSendError(
            "Email was not sent because the reminder deadline passed"
        )

    elif now >= prepared.lease_expires_at:
        send_error = EmailSendError(
            "Email was not sent because its worker lease expired"
        )

    else:
        try:
            # No database transaction is held during SMTP.
            message_id = send_email(
                to_email=prepared.recipient_email,
                subject=prepared.subject,
                body=prepared.body,
                message_id=prepared.message_id,
            )

        except EmailSendError as exc:
            send_error = exc

        except Exception:
            # Conservatively treat unexpected sending failures
            # as uncertain. Do not log raw exception details.
            send_error = EmailSendError(
                "Unexpected sending failure; delivery status is unknown",
                delivery_unknown=True,
            )

    # --------------------------------------------------------
    # Persist the outcome using a fresh session.
    # Never resend merely because result recording failed.
    # --------------------------------------------------------

    try:
        with SessionLocal() as db:
            outcome = record_email_job_result(
                db=db,
                prepared=prepared,
                message_id=message_id,
                error=send_error,
            )

        logger.info(
            "Email job processed: job_id=%s attempt=%s outcome=%s",
            prepared.job_id,
            prepared.attempt_number,
            outcome,
        )

        return outcome

    except HTTPException as exc:
        logger.error(
            "Email result could not be recorded: "
            "job_id=%s attempt=%s status=%s. "
            "Do not automatically resend this attempt.",
            prepared.job_id,
            prepared.attempt_number,
            exc.status_code,
        )

        return "unresolved"

    except Exception:
        logger.error(
            "Unexpected email result-recording failure: "
            "job_id=%s attempt=%s. "
            "Do not automatically resend this attempt.",
            prepared.job_id,
            prepared.attempt_number,
        )

        return "unresolved"


# ============================================================
# RUN ONE BOUNDED PASS
#
# Check expired jobs first, even when email sending is disabled.
# Then claim and process due jobs one at a time.
# ============================================================

def run_once() -> bool:
    # --------------------------------------------------------
    # Flag interrupted/expired jobs without resending.
    # --------------------------------------------------------

    try:
        with SessionLocal() as db:
            flagged_count = flag_expired_email_jobs(db=db)

        if flagged_count:
            logger.warning(
                "Flagged %s expired email jobs for investigation",
                flagged_count,
            )

    except HTTPException as exc:
        logger.error(
            "Expired email job checking failed; status=%s",
            exc.status_code,
        )
        return False

    except Exception:
        logger.error(
            "Unexpected failure while checking expired email jobs"
        )
        return False

    if not settings.email_enabled:
        logger.info("Email worker skipped: email delivery is disabled")
        return True

    counts = {
        "sent": 0,
        "retry_scheduled": 0,
        "failed": 0,
        "delivery_unknown": 0,
        "skipped": 0,
        "unresolved": 0,
    }

    for _ in range(settings.email_worker_batch_size):
        try:
            with SessionLocal() as db:
                claim = claim_next_email_job(db=db)

        except HTTPException as exc:
            logger.error(
                "Email job claiming failed; status=%s",
                exc.status_code,
            )
            counts["unresolved"] += 1
            break

        except Exception:
            logger.error("Unexpected email job claiming failure")
            counts["unresolved"] += 1
            break

        if claim is None:
            break

        try:
            outcome = process_claim(claim)

        except Exception:
            logger.error(
                "Unexpected email processing failure: job_id=%s",
                claim.job_id,
            )
            outcome = "unresolved"

        if outcome not in counts:
            logger.error(
                "Unexpected processing outcome: job_id=%s",
                claim.job_id,
            )
            outcome = "unresolved"

        counts[outcome] += 1

    logger.info(
        "Email pass finished: sent=%s retry_scheduled=%s "
        "failed=%s delivery_unknown=%s skipped=%s unresolved=%s",
        counts["sent"],
        counts["retry_scheduled"],
        counts["failed"],
        counts["delivery_unknown"],
        counts["skipped"],
        counts["unresolved"],
    )

    return (
        counts["failed"] == 0
        and counts["delivery_unknown"] == 0
        and counts["unresolved"] == 0
    )


# ============================================================
# COMMAND-LINE ENTRY POINT
#
# Default: one pass.
# --loop: run repeatedly until stopped with Ctrl+C.
# ============================================================

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deliver queued daily report reminder emails."
    )

    parser.add_argument(
        "--loop",
        action="store_true",
        help="Keep running until stopped with Ctrl+C.",
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Seconds between passes; minimum 10.",
    )

    args = parser.parse_args()

    if args.interval < 10:
        parser.error("--interval must be at least 10 seconds")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        if not args.loop:
            return 0 if run_once() else 1

        logger.info(
            "Email worker started; interval=%s seconds",
            args.interval,
        )

        wait_event = Event()

        while True:
            run_once()
            wait_event.wait(args.interval)

    except KeyboardInterrupt:
        logger.info(
            "Email worker stopped. Interrupted jobs must be "
            "checked before any manual resend."
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())