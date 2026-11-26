import logging
from datetime import date
from math import ceil

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.report_feed import SubmittedReportSummaryOut
from model import (
    DailyReport,
    ReportRequirement,
    ReportRevision,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# SHARED SUBMITTED-REPORT LIST
#
# Employees and managers can view submitted report summaries.
#
# Each daily report appears once:
# - Show its latest submitted revision.
# - Keep showing that revision during a correction draft.
# - Never expose draft text or private review feedback.
# ============================================================

def list_submitted_reports(
    db: Session,
    current_user: User,
    employee_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[SubmittedReportSummaryOut]:

    if (
        not current_user.is_active
        or current_user.role not in (
            UserRole.employee,
            UserRole.admin_manager,
        )
    ):
        raise HTTPException(
            status_code=403,
            detail="Your account cannot access submitted reports",
        )

    if employee_id is not None and employee_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Employee ID must be greater than zero",
        )

    if (
        start_date is not None
        and end_date is not None
        and end_date < start_date
    ):
        raise HTTPException(
            status_code=422,
            detail="End date cannot be before start date",
        )

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        newer_submitted = aliased(ReportRevision)
        newer_draft = aliased(ReportRevision)

        # Exclude a submitted revision if a more recent
        # submitted revision exists for the same daily report.
        has_newer_submission = (
            select(newer_submitted.id)
            .where(
                newer_submitted.report_id == ReportRevision.report_id,
                newer_submitted.version_number
                > ReportRevision.version_number,
                newer_submitted.submitted_at.is_not(None),
            )
            .correlate(ReportRevision)
            .exists()
        )

        # A correction draft does not hide the previous
        # submission. It only adds a flag to the summary.
        has_correction_draft = (
            select(newer_draft.id)
            .where(
                newer_draft.report_id == ReportRevision.report_id,
                newer_draft.version_number
                > ReportRevision.version_number,
                newer_draft.submitted_at.is_(None),
            )
            .correlate(ReportRevision)
            .exists()
        )

        statement = (
            select(
                DailyReport.id.label("report_id"),
                ReportRequirement.id.label("requirement_id"),
                User.id.label("employee_id"),
                User.full_name.label("employee_name"),
                ReportRequirement.work_date,
                DailyReport.report_type,
                ReportRevision.id.label("revision_id"),
                ReportRevision.version_number,
                ReportRevision.submitted_at,
                ReportRequirement.due_at,
                has_correction_draft.label("correction_in_progress"),
            )
            .select_from(ReportRevision)
            .join(
                DailyReport,
                DailyReport.id == ReportRevision.report_id,
            )
            .join(
                ReportRequirement,
                ReportRequirement.id == DailyReport.requirement_id,
            )
            .join(
                User,
                User.id == ReportRequirement.user_id,
            )
            .where(
                ReportRevision.submitted_at.is_not(None),
                ~has_newer_submission,
            )
        )

        # Historical submissions remain visible even if
        # the author is later deactivated.
        if employee_id is not None:
            statement = statement.where(User.id == employee_id)

        # These filters refer to the reporting date,
        # not the date on which a late submission occurred.
        if start_date is not None:
            statement = statement.where(
                ReportRequirement.work_date >= start_date
            )

        if end_date is not None:
            statement = statement.where(
                ReportRequirement.work_date <= end_date
            )

        statement = (
            statement
            .order_by(
                ReportRequirement.work_date.desc(),
                DailyReport.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )

        rows = db.execute(statement).mappings().all()

        results = []

        for row in rows:
            delay = (
                row["submitted_at"] - row["due_at"]
            ).total_seconds()

            results.append(
                SubmittedReportSummaryOut(
                    report_id=row["report_id"],
                    requirement_id=row["requirement_id"],
                    employee_id=row["employee_id"],
                    employee_name=row["employee_name"],
                    work_date=row["work_date"],
                    report_type=row["report_type"],
                    revision_id=row["revision_id"],
                    version_number=row["version_number"],
                    submitted_at=row["submitted_at"],
                    due_at=row["due_at"],
                    is_late=delay > 0,
                    delay_seconds=max(0, ceil(delay)),
                    correction_in_progress=row[
                        "correction_in_progress"
                    ],
                )
            )

        return results

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing submitted reports"
        )

        raise HTTPException(
            status_code=503,
            detail="Submitted reports are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None