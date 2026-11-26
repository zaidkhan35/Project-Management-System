import logging

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.report_reviewers import (
    ReportEntryReviewerPendingOut,
)
from model import (
    DailyReport,
    Project,
    ProjectStatus,
    ReportContribution,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReportType,
    Seniority,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# LIST GENERAL ENTRIES WAITING FOR A REVIEWER
#
# Manager only.
# Returns metadata without loading the entry's draft text.
# Does not change any database records.
# ============================================================

def list_entries_waiting_for_reviewer(
    db: Session,
    current_manager: User,
    employee_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[ReportEntryReviewerPendingOut]:

    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can view reviewer assignments",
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
        # A revision is latest only if no newer version exists
        # for the same report.
        newer_revision = aliased(ReportRevision)

        has_newer_revision = (
            select(newer_revision.id)
            .where(
                newer_revision.report_id == ReportRevision.report_id,
                newer_revision.version_number
                > ReportRevision.version_number,
            )
            .correlate(ReportRevision)
            .exists()
        )

        has_review = (
            select(ReportEntryReview.id)
            .where(ReportEntryReview.entry_id == ReportEntry.id)
            .correlate(ReportEntry)
            .exists()
        )

        has_contribution = (
            select(ReportContribution.id)
            .where(
                ReportContribution.junior_entry_id == ReportEntry.id
            )
            .correlate(ReportEntry)
            .exists()
        )

        statement = (
            select(
                ReportEntry.id.label("entry_id"),
                ReportRevision.id.label("revision_id"),
                DailyReport.id.label("report_id"),
                User.id.label("employee_id"),
                User.full_name.label("employee_name"),
                User.specialty_id,
                ReportRequirement.work_date,
                ReportEntry.project_id,
                Project.name.label("project_name"),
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
            .outerjoin(
                Project,
                Project.id == ReportEntry.project_id,
            )
            .where(
                # Only eligible junior authors.
                User.is_active.is_(True),
                User.role == UserRole.employee,
                User.seniority == Seniority.junior,
                User.specialty_id.is_not(None),
                DailyReport.report_type == ReportType.junior_update,

                # Latest draft only.
                ReportRevision.submitted_at.is_(None),
                ~has_newer_revision,

                # General entries with no assigned reviewer.
                ReportEntry.task_id.is_(None),
                ReportEntry.reviewer_id.is_(None),

                # Preserve review and contribution history.
                ~has_review,
                ~has_contribution,

                # Office-general entries have no project.
                # Project-general entries must not be archived.
                or_(
                    ReportEntry.project_id.is_(None),
                    (
                        (Project.status != ProjectStatus.archived)
                        & Project.archived_at.is_(None)
                    ),
                ),
            )
        )

        if employee_id is not None:
            statement = statement.where(User.id == employee_id)

        # Oldest reporting dates first; ID makes ordering stable.
        statement = (
            statement
            .order_by(
                ReportRequirement.work_date.asc(),
                ReportEntry.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        rows = db.execute(statement).mappings().all()

        return [
            ReportEntryReviewerPendingOut.model_validate(dict(row))
            for row in rows
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing reviewer assignments"
        )

        raise HTTPException(
            status_code=503,
            detail="Reviewer assignment list is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None