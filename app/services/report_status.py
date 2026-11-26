import logging
from datetime import date, datetime, timezone
from math import ceil

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.report_status import (
    EmployeeReportStatusOut,
    ReportingStatus,
)
from model import (
    DailyReport,
    ReportRequirement,
    ReportRevision,
    RequirementState,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# MANAGER'S REPORTING STATUS LIST
#
# Reads existing requirements for one reporting date.
# Does not create requirements or expose draft text.
#
# Status precedence:
# submitted -> exempt -> overdue/pending.
# ============================================================

def list_employee_report_statuses(
    db: Session,
    on_date: date,
    current_manager: User,
    employee_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[EmployeeReportStatusOut]:

    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can view reporting statuses",
        )

    if employee_id is not None and employee_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Employee ID must be greater than zero",
        )

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        submitted_revision = aliased(ReportRevision)
        draft_revision = aliased(ReportRevision)
        correction_revision = aliased(ReportRevision)

        # Locate each report's latest submitted revision.
        # A newer draft does not replace its submission.
        latest_submitted_id = (
            select(ReportRevision.id)
            .where(
                ReportRevision.report_id == DailyReport.id,
                ReportRevision.submitted_at.is_not(None),
            )
            .order_by(ReportRevision.version_number.desc())
            .limit(1)
            .correlate(DailyReport)
            .scalar_subquery()
        )

        has_draft = (
            select(draft_revision.id)
            .where(
                draft_revision.report_id == DailyReport.id,
                draft_revision.submitted_at.is_(None),
            )
            .correlate(DailyReport)
            .exists()
        )

        has_correction = (
            select(correction_revision.id)
            .where(
                correction_revision.report_id == DailyReport.id,
                correction_revision.submitted_at.is_(None),
                correction_revision.version_number
                > submitted_revision.version_number,
            )
            .correlate(DailyReport, submitted_revision)
            .exists()
        )

        statement = (
            select(
                ReportRequirement.id.label("requirement_id"),
                User.id.label("employee_id"),
                User.full_name.label("employee_name"),
                ReportRequirement.work_date,
                ReportRequirement.due_at,
                ReportRequirement.requirement_state,
                ReportRequirement.exemption_reason,
                DailyReport.id.label("report_id"),
                submitted_revision.id.label("submitted_revision_id"),
                submitted_revision.submitted_at,
                has_draft.label("has_draft"),
                has_correction.label("correction_in_progress"),
            )
            .select_from(ReportRequirement)
            .join(
                User,
                User.id == ReportRequirement.user_id,
            )
            .outerjoin(
                DailyReport,
                DailyReport.requirement_id == ReportRequirement.id,
            )
            .outerjoin(
                submitted_revision,
                submitted_revision.id == latest_submitted_id,
            )
            .where(ReportRequirement.work_date == on_date)
        )

        if employee_id is not None:
            statement = statement.where(User.id == employee_id)

        # Do not filter out deactivated employees:
        # their existing historical requirements remain readable.
        statement = (
            statement
            .order_by(
                User.id.asc(),
                ReportRequirement.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        rows = db.execute(statement).mappings().all()

        # Use one time value for every overdue calculation.
        now = datetime.now(timezone.utc)

        results = []

        for row in rows:
            submitted_at = row["submitted_at"]

            is_late = None
            delay_seconds = 0
            exemption_reason = None

            if submitted_at is not None:
                status = ReportingStatus.submitted

                delay = (
                    submitted_at - row["due_at"]
                ).total_seconds()

                is_late = delay > 0
                delay_seconds = max(0, ceil(delay))

            elif row["requirement_state"] == RequirementState.exempt:
                status = ReportingStatus.exempt

                # This requirement stores a generic explanation,
                # not the employee's private leave-request reason.
                exemption_reason = row["exemption_reason"]

            elif now > row["due_at"]:
                status = ReportingStatus.overdue

                delay_seconds = max(
                    0,
                    ceil(
                        (now - row["due_at"]).total_seconds()
                    ),
                )

            else:
                status = ReportingStatus.pending

            results.append(
                EmployeeReportStatusOut(
                    requirement_id=row["requirement_id"],
                    employee_id=row["employee_id"],
                    employee_name=row["employee_name"],
                    work_date=row["work_date"],
                    due_at=row["due_at"],
                    status=status,
                    exemption_reason=exemption_reason,
                    report_id=row["report_id"],
                    submitted_revision_id=row[
                        "submitted_revision_id"
                    ],
                    submitted_at=submitted_at,
                    has_draft=row["has_draft"],
                    correction_in_progress=row[
                        "correction_in_progress"
                    ],
                    is_late=is_late,
                    delay_seconds=delay_seconds,
                )
            )

        return results

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing reporting statuses"
        )

        raise HTTPException(
            status_code=503,
            detail="Reporting statuses are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None