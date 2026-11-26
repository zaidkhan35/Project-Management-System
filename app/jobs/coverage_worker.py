import argparse
import logging
from datetime import datetime, timezone
from threading import Event

from fastapi import HTTPException
from sqlalchemy import select

from database import SessionLocal
from model import CoverageStatus, TaskCoverage

from app.services.coverage_activation import (
    activate_coverage_automatically,
)
from app.services.coverage_return import (
    return_coverage_automatically,
)


logger = logging.getLogger(__name__)


# ============================================================
# FIND COVERAGE READY FOR PROCESSING
#
# Read IDs only. Close this session before processing.
# Each coverage operation receives its own database session.
# ============================================================

def find_due_coverage() -> tuple[list[int], list[int]]:
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        return_ids = list(
            db.scalars(
                select(TaskCoverage.id)
                .where(
                    TaskCoverage.status == CoverageStatus.active,
                    TaskCoverage.scheduled_return_at <= now,
                )
                .order_by(
                    TaskCoverage.scheduled_return_at,
                    TaskCoverage.id,
                )
            ).all()
        )

        activation_ids = list(
            db.scalars(
                select(TaskCoverage.id)
                .where(
                    TaskCoverage.status == CoverageStatus.scheduled,
                    TaskCoverage.starts_at <= now,
                )
                .order_by(
                    TaskCoverage.starts_at,
                    TaskCoverage.id,
                )
            ).all()
        )

    return return_ids, activation_ids


# ============================================================
# PROCESS ONE COVERAGE
#
# Existing services perform validation, locking, auditing,
# and commit successful changes.
#
# A failure here must not prevent other coverage from running.
# ============================================================

def process_coverage(
    coverage_id: int,
    action: str,
) -> bool:
    try:
        with SessionLocal() as db:
            try:
                if action == "return":
                    result = return_coverage_automatically(
                        db=db,
                        coverage_id=coverage_id,
                    )

                elif action == "activate":
                    result = activate_coverage_automatically(
                        db=db,
                        coverage_id=coverage_id,
                    )

                else:
                    raise ValueError(
                        f"Unsupported coverage action: {action}"
                    )

                # Capture output before closing the session.
                resulting_status = result.status.value

            except Exception:
                db.rollback()
                raise

    except HTTPException as exc:
        # A business rule may temporarily prevent processing.
        # Leave the coverage unchanged for another check.
        logger.warning(
            "Coverage %s: %s blocked (HTTP %s): %s",
            coverage_id,
            action,
            exc.status_code,
            exc.detail,
        )
        return False

    except Exception:
        # Do not log database parameters or private leave details.
        logger.error(
            "Coverage %s: unexpected error during %s. "
            "The worker will continue with other records.",
            coverage_id,
            action,
        )
        return False

    logger.info(
        "Coverage %s: %s succeeded; status=%s",
        coverage_id,
        action,
        resulting_status,
    )
    return True


# ============================================================
# ONE COMPLETE CHECK
#
# Process returns first, then activations.
# All due IDs are considered so one blocked record cannot
# prevent later records from being processed.
# ============================================================

def run_once() -> None:
    try:
        return_ids, activation_ids = find_due_coverage()

    except Exception:
        logger.error(
            "Unable to load due coverage. "
            "Check the database connection and configuration."
        )
        return

    logger.info(
        "Coverage check: %s due returns, %s due activations",
        len(return_ids),
        len(activation_ids),
    )

    succeeded = 0
    blocked_or_failed = 0

    for coverage_id in return_ids:
        if process_coverage(coverage_id, action="return"):
            succeeded += 1
        else:
            blocked_or_failed += 1

    for coverage_id in activation_ids:
        if process_coverage(coverage_id, action="activate"):
            succeeded += 1
        else:
            blocked_or_failed += 1

    logger.info(
        "Coverage check finished: %s succeeded, "
        "%s blocked or failed",
        succeeded,
        blocked_or_failed,
    )


# ============================================================
# COMMAND-LINE ENTRY POINT
#
# Default: run one check and exit.
# --loop: keep checking until stopped.
# ============================================================

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Process automatic task coverage changes.",
    )

    parser.add_argument(
        "--loop",
        action="store_true",
        help="Keep checking instead of running only once.",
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

    logger.info("Coverage worker started")

    try:
        while True:
            run_once()

            if not args.loop:
                break

            stop_event.wait(args.interval)

    except KeyboardInterrupt:
        logger.info("Coverage worker stopped by user")


if __name__ == "__main__":
    main()