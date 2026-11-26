import argparse
import logging
from threading import Event

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.services.report_reminders import create_daily_report_reminder
from app.services.report_requirements import (
    ensure_today_report_requirement_automatically,
)
from database import SessionLocal
from model import User, UserRole


logger = logging.getLogger(__name__)


# ============================================================
# PROCESS ONE EMPLOYEE
#
# Refresh today's requirement before checking reminders.
# Each service manages its own commit.
#
# A separate session isolates this employee's work.
# ============================================================

def process_employee(user_id: int) -> str:
    try:
        with SessionLocal() as db:
            ensure_today_report_requirement_automatically(
                db=db,
                user_id=user_id,
            )

            created = create_daily_report_reminder(
                db=db,
                user_id=user_id,
            )

            return "created" if created else "skipped"

    except HTTPException as exc:
        # Do not log private report text or account details.
        logger.warning(
            "Reminder processing failed for user_id=%s; status=%s",
            user_id,
            exc.status_code,
        )

        return "failed"

    except Exception:
        # Closing the session releases connections and rolls
        # back any unfinished transaction.
        logger.error(
            "Unexpected reminder processing failure for user_id=%s",
            user_id,
        )

        return "failed"


# ============================================================
# RUN ONE PASS
#
# Discover active employees, then close the discovery session.
# Process each employee independently.
#
# True means the pass finished without processing failures.
# Skipped reminders are normal, not failures.
# ============================================================

def run_once() -> bool:
    try:
        with SessionLocal() as db:
            employee_ids = list(
                db.scalars(
                    select(User.id)
                    .where(
                        User.is_active.is_(True),
                        User.role == UserRole.employee,
                    )
                    .order_by(User.id)
                ).all()
            )

    except SQLAlchemyError:
        logger.error(
            "Could not load employees for the reminder worker"
        )
        return False

    counts = {
        "created": 0,
        "skipped": 0,
        "failed": 0,
    }

    for user_id in employee_ids:
        outcome = process_employee(user_id)
        counts[outcome] += 1

    logger.info(
        "Reminder pass finished: employees=%s created=%s skipped=%s failed=%s",
        len(employee_ids),
        counts["created"],
        counts["skipped"],
        counts["failed"],
    )

    return counts["failed"] == 0


# ============================================================
# COMMAND-LINE ENTRY POINT
#
# Default: run once.
# --loop: keep checking at the selected interval.
# ============================================================

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create daily report reminders for eligible employees."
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
        help="Seconds between passes in loop mode; minimum 10.",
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
            "Reminder worker started; interval=%s seconds",
            args.interval,
        )

        wait_event = Event()

        while True:
            # Failed passes are logged. The next pass retries.
            run_once()
            wait_event.wait(args.interval)

    except KeyboardInterrupt:
        logger.info("Reminder worker stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())