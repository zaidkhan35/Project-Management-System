import logging
from math import ceil

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.report_feed import (
    SubmittedReportContributionOut,
    SubmittedReportDetailOut,
    SubmittedReportEntryOut,
)
from model import (
    DailyReport,
    ReportContribution,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReportType,
    ReviewDecision,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# READ A SUBMITTED REPORT REVISION
#
# Available to authenticated employees and managers.
#
# Never returns:
# - Unsubmitted draft text.
# - Private reviewer feedback.
# - Reopening reasons.
# - Leave reasons.
#
# Contributions reference their original approved entries.
# Later corrections do not replace those historical references.
# ============================================================

def get_submitted_report_detail(
    db: Session,
    revision_id: int,
    current_user: User,
) -> SubmittedReportDetailOut:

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

    if revision_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Revision ID must be greater than zero",
        )

    try:
        newer_draft = aliased(ReportRevision)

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

        # ----------------------------------------------------
        # Find only a submitted revision.
        # Draft and nonexistent IDs both return 404.
        # ----------------------------------------------------

        report = db.execute(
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
                ReportRevision.id == revision_id,
                ReportRevision.submitted_at.is_not(None),
            )
        ).mappings().first()

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Submitted report revision not found",
            )

        # ----------------------------------------------------
        # Read this revision's own entries.
        # Select only the fields intended for shared viewing.
        # ----------------------------------------------------

        entry_rows = db.execute(
            select(
                ReportEntry.id,
                ReportEntry.task_id,
                ReportEntry.project_id,
                ReportEntry.completed_work,
                ReportEntry.remaining_work,
                ReportEntry.blocker_note,
            )
            .where(ReportEntry.revision_id == revision_id)
            .order_by(ReportEntry.id)
        ).mappings().all()

        entries = [
            SubmittedReportEntryOut.model_validate(dict(row))
            for row in entry_rows
        ]

        # ----------------------------------------------------
        # Read the exact contribution links saved in this
        # submitted revision.
        # ----------------------------------------------------

        links = db.execute(
            select(
                ReportContribution.id,
                ReportContribution.junior_entry_id,
            )
            .where(
                ReportContribution.senior_revision_id == revision_id
            )
            .order_by(ReportContribution.id)
        ).all()

        contributions = []

        if links:
            if report["report_type"] != ReportType.senior_report:
                raise HTTPException(
                    status_code=409,
                    detail="This report contains inconsistent contribution data",
                )

            junior_entry_ids = {
                link.junior_entry_id
                for link in links
            }

            # Only load submitted, approved junior entries.
            # Do not require them to remain the latest revision:
            # this endpoint displays historical submissions.
            junior_rows = db.execute(
                select(
                    ReportEntry.id.label("entry_id"),
                    ReportEntry.task_id,
                    ReportEntry.project_id,
                    ReportEntry.completed_work,
                    ReportEntry.remaining_work,
                    ReportEntry.blocker_note,
                    DailyReport.id.label("junior_report_id"),
                    ReportRevision.id.label("junior_revision_id"),
                    User.id.label("employee_id"),
                    User.full_name.label("employee_name"),
                    ReportRequirement.work_date,
                )
                .select_from(ReportEntry)
                .join(
                    ReportRevision,
                    ReportRevision.id == ReportEntry.revision_id,
                )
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
                .join(
                    ReportEntryReview,
                    ReportEntryReview.entry_id == ReportEntry.id,
                )
                .where(
                    ReportEntry.id.in_(junior_entry_ids),
                    DailyReport.report_type == ReportType.junior_update,
                    ReportRevision.submitted_at.is_not(None),
                    ReportRevision.submitted_at
                    <= report["submitted_at"],
                    ReportEntryReview.decision
                    == ReviewDecision.approved,
                    ReportEntryReview.reviewer_id
                    == report["employee_id"],
                    ReportEntryReview.reviewed_at
                    <= report["submitted_at"],
                    ReportRequirement.work_date == report["work_date"],
                    User.id != report["employee_id"],
                )
            ).mappings().all()

            junior_entries = {
                row["entry_id"]: row
                for row in junior_rows
            }

            # Fail rather than silently omit an invalid link
            # or accidentally expose an unsubmitted source.
            if set(junior_entries) != junior_entry_ids:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "A linked contribution could not be verified. "
                        "Ask your manager to investigate."
                    ),
                )

            for link in links:
                row = junior_entries[link.junior_entry_id]

                contributions.append(
                    SubmittedReportContributionOut(
                        contribution_id=link.id,
                        junior_report_id=row["junior_report_id"],
                        junior_revision_id=row["junior_revision_id"],
                        employee_id=row["employee_id"],
                        employee_name=row["employee_name"],
                        work_date=row["work_date"],
                        entry=SubmittedReportEntryOut(
                            id=row["entry_id"],
                            task_id=row["task_id"],
                            project_id=row["project_id"],
                            completed_work=row["completed_work"],
                            remaining_work=row["remaining_work"],
                            blocker_note=row["blocker_note"],
                        ),
                    )
                )

        # ----------------------------------------------------
        # Build the shared response.
        # No database records are changed.
        # ----------------------------------------------------

        delay = (
            report["submitted_at"] - report["due_at"]
        ).total_seconds()

        return SubmittedReportDetailOut(
            report_id=report["report_id"],
            requirement_id=report["requirement_id"],
            employee_id=report["employee_id"],
            employee_name=report["employee_name"],
            work_date=report["work_date"],
            report_type=report["report_type"],
            revision_id=report["revision_id"],
            version_number=report["version_number"],
            submitted_at=report["submitted_at"],
            due_at=report["due_at"],
            is_late=delay > 0,
            delay_seconds=max(0, ceil(delay)),
            correction_in_progress=report["correction_in_progress"],
            entries=entries,
            contributions=contributions,
        )

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while reading submitted report details"
        )

        raise HTTPException(
            status_code=503,
            detail="Submitted report details are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None