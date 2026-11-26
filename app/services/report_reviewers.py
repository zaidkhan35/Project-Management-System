import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.report_reviewers import (
    ReportEntryReviewerAssign,
    ReportEntryReviewerOut,
)
from app.services.report_history import report_predates_archive
from model import (
    AuditEvent,
    DailyReport,
    Project,
    ProjectMembership,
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
# ASSIGN A GENERAL ENTRY'S REVIEWER
#
# Only a manager can use this operation.
#
# Applies to:
# - Junior project-general entries.
# - Junior office-general entries.
#
# Task entries get their reviewer from the task.
# Submitted or reviewed entries cannot be changed here.
# ============================================================

def assign_general_entry_reviewer(
    db: Session,
    entry_id: int,
    data: ReportEntryReviewerAssign,
    current_manager: User,
) -> ReportEntryReviewerOut:

    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can assign reviewers",
        )

    if entry_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Entry ID must be greater than zero",
        )

    try:
        # ----------------------------------------------------
        # Find the entry's ownership and target.
        # Do not return its private draft text.
        # ----------------------------------------------------

        info = db.execute(
            select(
                ReportEntry.task_id,
                ReportEntry.project_id,
                ReportRevision.id.label("revision_id"),
                DailyReport.id.label("report_id"),
                ReportRequirement.id.label("requirement_id"),
                ReportRequirement.user_id.label("author_id"),
                ReportRequirement.work_date.label("work_date"),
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
            .where(ReportEntry.id == entry_id)
        ).first()

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Report entry not found",
            )

        if info.task_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Task entries receive their reviewer from the task",
            )

        # ----------------------------------------------------
        # Lock in the same order as draft operations:
        # project -> users -> requirement -> report
        # -> latest revision -> entry.
        # ----------------------------------------------------

        if info.project_id is not None:
            project = db.scalar(
                select(Project)
                .where(Project.id == info.project_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            if project is None:
                raise HTTPException(
                    status_code=404,
                    detail="Project not found",
                )

            is_archived = (
                project.status == ProjectStatus.archived
                or project.archived_at is not None
            )

            if is_archived and not report_predates_archive(
                info.work_date,
                project.archived_at,
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Reviewer assignment for an archived project "
                        "requires a report date before its archive date"
                    ),
                )

        user_ids = sorted({
            current_manager.id,
            info.author_id,
            data.reviewer_id,
        })

        locked_users = db.scalars(
            select(User)
            .where(User.id.in_(user_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users = {user.id: user for user in locked_users}

        manager = users.get(current_manager.id)
        author = users.get(info.author_id)
        reviewer = users.get(data.reviewer_id)

        # Recheck permissions after refreshing the accounts.
        if (
            manager is None
            or not manager.is_active
            or manager.role != UserRole.admin_manager
        ):
            raise HTTPException(
                status_code=403,
                detail="Only active managers can assign reviewers",
            )

        if (
            author is None
            or not author.is_active
            or author.role != UserRole.employee
            or author.seniority != Seniority.junior
        ):
            raise HTTPException(
                status_code=409,
                detail="The report author must be an active junior employee",
            )

        if reviewer is None:
            raise HTTPException(
                status_code=404,
                detail="Reviewer not found",
            )

        if (
            not reviewer.is_active
            or reviewer.role != UserRole.employee
            or reviewer.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=409,
                detail="The reviewer must be an active senior employee",
            )

        if (
            author.specialty_id is None
            or reviewer.specialty_id != author.specialty_id
        ):
            raise HTTPException(
                status_code=409,
                detail="The reviewer must have the junior's specialty",
            )

        requirement = db.scalar(
            select(ReportRequirement)
            .where(
                ReportRequirement.id == info.requirement_id,
                ReportRequirement.user_id == author.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if requirement is None:
            raise HTTPException(
                status_code=409,
                detail="The reporting requirement changed; reload the entry",
            )

        report = db.scalar(
            select(DailyReport)
            .where(
                DailyReport.id == info.report_id,
                DailyReport.requirement_id == requirement.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if report is None:
            raise HTTPException(
                status_code=404,
                detail="Daily report not found",
            )

        if report.report_type != ReportType.junior_update:
            raise HTTPException(
                status_code=409,
                detail="Reviewer assignment requires a junior report",
            )

        revision = db.scalar(
            select(ReportRevision)
            .where(ReportRevision.report_id == report.id)
            .order_by(ReportRevision.version_number.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            revision is None
            or revision.id != info.revision_id
            or revision.submitted_at is not None
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Reviewers can only be assigned to the latest "
                    "unsubmitted revision"
                ),
            )

        entry = db.scalar(
            select(ReportEntry)
            .where(
                ReportEntry.id == entry_id,
                ReportEntry.revision_id == revision.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if entry is None:
            raise HTTPException(
                status_code=404,
                detail="Report entry not found",
            )

        # Confirm that the target still matches our initial read.
        if (
            entry.task_id is not None
            or entry.project_id != info.project_id
        ):
            raise HTTPException(
                status_code=409,
                detail="The entry target changed; reload the entry",
            )

        # ----------------------------------------------------
        # Preserve existing review and contribution history.
        # ----------------------------------------------------

        review_id = db.scalar(
            select(ReportEntryReview.id)
            .where(ReportEntryReview.entry_id == entry.id)
            .limit(1)
        )

        contribution_id = db.scalar(
            select(ReportContribution.id)
            .where(ReportContribution.junior_entry_id == entry.id)
            .limit(1)
        )

        if review_id is not None or contribution_id is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "An entry with a review decision or senior-report "
                    "contribution cannot change reviewer here"
                ),
            )

        # ----------------------------------------------------
        # Project-general entries require a reviewer who is
        # currently a member of that project.
        #
        # Office-general entries have no project requirement.
        # ----------------------------------------------------

        if entry.project_id is not None:
            membership_id = db.scalar(
                select(ProjectMembership.id)
                .where(
                    ProjectMembership.project_id == entry.project_id,
                    ProjectMembership.user_id == reviewer.id,
                    ProjectMembership.left_at.is_(None),
                )
                .limit(1)
            )

            if membership_id is None:
                raise HTTPException(
                    status_code=409,
                    detail="The reviewer must be a current project member",
                )

        # ----------------------------------------------------
        # Save only an actual change.
        # Assigning the same reviewer again is a safe no-op.
        # ----------------------------------------------------

        previous_reviewer_id = entry.reviewer_id

        if previous_reviewer_id != reviewer.id:
            entry.reviewer_id = reviewer.id

            db.add(
                AuditEvent(
                    actor_id=manager.id,
                    action="report_entry_reviewer_assigned",
                    record_type="report_entry",
                    record_id=entry.id,
                    change_summary={
                        "report_id": report.id,
                        "revision_id": revision.id,
                        "version_number": revision.version_number,
                        "project_id": entry.project_id,
                        "previous_reviewer_id": previous_reviewer_id,
                        "new_reviewer_id": reviewer.id,
                    },
                )
            )

        db.flush()

        # Build the response before commit expires ORM objects.
        result = ReportEntryReviewerOut.model_validate(entry)

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed during report reviewer assignment"
        )

        raise HTTPException(
            status_code=503,
            detail="Reviewer assignment is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None