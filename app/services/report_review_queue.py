import logging

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.report_reviews import ReportEntryPendingReviewOut
from model import (
    DailyReport,
    ProjectMembership,
    ReportEntry,
    ReportEntryReview,
    ReportRequirement,
    ReportRevision,
    ReportType,
    Seniority,
    Task,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# LIST MY PENDING REVIEWS
#
# Only active senior employees can use this service.
# Reviewer identity comes from the authenticated session.
#
# Returns:
# - Submitted junior entries assigned to this senior.
# - Only entries in the latest report revision.
# - Only entries without a saved review decision.
#
# No database records are changed.
# ============================================================

def list_my_pending_reviews(
    db: Session,
    current_user: User,
    limit: int = 20,
    offset: int = 0,
) -> list[ReportEntryPendingReviewOut]:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
        or current_user.seniority != Seniority.senior
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active senior employees can review junior reports",
        )

    if current_user.specialty_id is None:
        raise HTTPException(
            status_code=403,
            detail="Your account must have a specialty before reviewing",
        )

    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1 to 100 and offset cannot be negative",
        )

    try:
        # ----------------------------------------------------
        # Separate aliases for the entry's task and its parent.
        #
        # A task-linked entry derives its project through:
        # - The task itself, for a main task.
        # - The parent task, for a subtask.
        # ----------------------------------------------------

        entry_task = aliased(Task)
        parent_task = aliased(Task)
        newer_revision = aliased(ReportRevision)

        resolved_project_id = func.coalesce(
            ReportEntry.project_id,
            entry_task.project_id,
            parent_task.project_id,
        )

        # ----------------------------------------------------
        # Exclude a revision when a newer one exists.
        # A newer draft also hides its previous revision
        # from this pending-review queue.
        # ----------------------------------------------------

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

        # Exclude entries already approved or sent for changes.
        has_review = (
            select(ReportEntryReview.id)
            .where(
                ReportEntryReview.entry_id == ReportEntry.id
            )
            .correlate(ReportEntry)
            .exists()
        )

        # Project-related entries require current membership.
        reviewer_is_project_member = (
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == resolved_project_id,
                ProjectMembership.user_id == current_user.id,
                ProjectMembership.left_at.is_(None),
            )
            .correlate(
                ReportEntry,
                entry_task,
                parent_task,
            )
            .exists()
        )

        # Only an entry with neither target is office-general.
        office_general_entry = (
            ReportEntry.task_id.is_(None)
            & ReportEntry.project_id.is_(None)
        )

        # ----------------------------------------------------
        # Select only the fields needed for the review screen.
        # User here represents the report's author.
        # ----------------------------------------------------

        statement = (
            select(
                ReportEntry.id.label("entry_id"),
                ReportRevision.id.label("revision_id"),
                DailyReport.id.label("report_id"),
                User.id.label("employee_id"),
                User.full_name.label("employee_name"),
                ReportRequirement.work_date,
                ReportRevision.submitted_at,
                ReportEntry.task_id,
                resolved_project_id.label("project_id"),
                ReportEntry.completed_work,
                ReportEntry.remaining_work,
                ReportEntry.blocker_note,
                ReportEntry.reviewer_id,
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
                entry_task,
                entry_task.id == ReportEntry.task_id,
            )
            .outerjoin(
                parent_task,
                parent_task.id == entry_task.parent_task_id,
            )
            .where(
                # Assigned to the logged-in senior.
                ReportEntry.reviewer_id == current_user.id,

                # Nobody reviews their own work.
                User.id != current_user.id,

                # Recheck specialty eligibility.
                User.specialty_id == current_user.specialty_id,

                # Use the report's saved type, preserving history.
                DailyReport.report_type == ReportType.junior_update,

                # Submitted, latest, and not reviewed.
                ReportRevision.submitted_at.is_not(None),
                ~has_newer_revision,
                ~has_review,

                # Office-general or current project membership.
                or_(
                    office_general_entry,
                    reviewer_is_project_member,
                ),
            )
            .order_by(
                ReportRequirement.work_date.asc(),
                ReportRevision.submitted_at.asc(),
                ReportEntry.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )

        rows = db.execute(statement).mappings().all()

        return [
            ReportEntryPendingReviewOut.model_validate(dict(row))
            for row in rows
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while listing pending report reviews"
        )

        raise HTTPException(
            status_code=503,
            detail="Pending reviews are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None