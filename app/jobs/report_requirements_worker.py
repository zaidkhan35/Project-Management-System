import argparse
import logging
from threading import Event

from fastapi import HTTPException
from sqlalchemy import select

from database import SessionLocal
from model import User, UserRole

from app.services.report_requirements import (
    ensure_today_report_requirement_automatically,
)


logger = logging.getLogger(__name__)


# ============================================================
# FIND ACTIVE EMPLOYEES
#
# Close the discovery session before processing employees.
# Each employee receives a separate transaction.
# ============================================================

def find_active_employee_ids() -> list[int]:
    with SessionLocal() as db:
        return list(
            db.scalars(
                select(User.id)
                .where(
                    User.is_active.is_(True),
                    User.role == UserRole.employee,
                )
                .order_by(User.id)
            ).all()
        )


# ============================================================
# PREPARE ONE EMPLOYEE'S REQUIREMENT
#
# The service calculates today's date, deadline, and exemption.
# It also commits successful changes and records system actions.
# ============================================================

def process_employee(user_id: int) -> bool:
    try:
        with SessionLocal() as db:
            try:
                ensure_today_report_requirement_automatically(
                    db=db,
                    user_id=user_id,
                )

            except Exception:
                db.rollback()
                raise

    except HTTPException as exc:
        # An employee may have been deactivated after discovery.
        # Continue processing the remaining employees.
        logger.warning(
            "Employee %s: requirement preparation failed "
            "(HTTP %s): %s",
            user_id,
            exc.status_code,
            exc.detail,
        )
        return False

    except Exception:
        # Avoid printing database parameters or personal data.
        logger.error(
            "Employee %s: unexpected error preparing requirement. "
            "Processing will continue for other employees.",
            user_id,
        )
        return False

    return True


# ============================================================
# ONE COMPLETE PASS
#
# Repeated passes reuse existing employee/date requirements.
# One failure does not stop processing other employees.
# ============================================================

def run_once() -> bool:
    try:
        employee_ids = find_active_employee_ids()

    except Exception:
        logger.error(
            "Unable to load active employees. "
            "Check the database connection and configuration."
        )
        return False

    succeeded = 0
    failed = 0

    for user_id in employee_ids:
        if process_employee(user_id):
            succeeded += 1
        else:
            failed += 1

    logger.info(
        "Requirement check finished: %s employees processed, "
        "%s succeeded, %s failed",
        len(employee_ids),
        succeeded,
        failed,
    )

    return failed == 0


# ============================================================
# COMMAND-LINE ENTRY POINT
#
# Default: run once.
# --loop: repeat until stopped.
# --interval: seconds between completed passes.
# ============================================================

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepare today's employee reporting requirements.",
    )

    parser.add_argument(
        "--loop",
        action="store_true",
        help="Keep running instead of processing once.",
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Seconds between checks in loop mode; default 60.",
    )

    args = parser.parse_args()

    if args.interval < 10:
        parser.error("--interval must be at least 10 seconds")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    stop_event = Event()

    logger.info("Reporting requirement worker started")

    try:
        while True:
            succeeded = run_once()

            if not args.loop:
                return 0 if succeeded else 1

            stop_event.wait(args.interval)

    except KeyboardInterrupt:
        logger.info("Reporting requirement worker stopped by user")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())