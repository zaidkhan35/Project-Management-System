"""Manager reassignment of submitted, unreviewed report entries."""

import logging

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.report_reviewers import (
    ReportEntryReviewerOut,
    ReportEntryReviewerReassign,
)
from model import (
    AuditEvent,
    DailyReport,
    Project,
    ProjectMembership,
    ReportContribution,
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


def _error(status_code: int, detail: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers={"Cache-Control": "no-store"},
    )


def reassign_submitted_entry_reviewer(
    *,
    db: Session,
    entry_id: int,
    data: ReportEntryReviewerReassign,
    current_manager: User,
) -> ReportEntryReviewerOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise _error(403, "Only active managers can reassign reviewers")

    if entry_id < 1:
        raise _error(422, "Entry ID must be greater than zero")

    try:
        entry_task = aliased(Task)
        parent_task = aliased(Task)

        # Read identifiers only; do not expose report text.
        info = db.execute(
            select(
                ReportEntry.revision_id,
                ReportEntry.task_id,
                ReportEntry.project_id,
                DailyReport.id.label("report_id"),
                ReportRequirement.id.label("requirement_id"),
                ReportRequirement.user_id.label("author_id"),
                func.coalesce(
                    ReportEntry.project_id,
                    entry_task.project_id,
                    parent_task.project_id,
                ).label("resolved_project_id"),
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
            .outerjoin(
                entry_task,
                entry_task.id == ReportEntry.task_id,
            )
            .outerjoin(
                parent_task,
                parent_task.id == entry_task.parent_task_id,
            )
            .where(ReportEntry.id == entry_id)
        ).first()

        if info is None:
            raise _error(404, "Report entry not found")

        project_id = info.resolved_project_id

        if info.task_id is not None and project_id is None:
            raise _error(
                409,
                "The entry's task has an invalid project hierarchy",
            )

        # Match the existing report-review lock order:
        # project -> users -> requirement -> report -> revision -> entry.
        if project_id is not None:
            project = db.scalar(
                select(Project)
                .where(Project.id == project_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            if project is None:
                raise _error(404, "Project not found")

        # Archived projects may still have submitted entries
        # awaiting review. Preserve access to that review workflow.
        user_ids = sorted({
            current_manager.id,
            info.author_id,
            data.expected_reviewer_id,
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

        if (
            manager is None
            or not manager.is_active
            or manager.role != UserRole.admin_manager
        ):
            raise _error(
                403,
                "Only active managers can reassign reviewers",
            )

        if author is None:
            raise _error(409, "The report author was not found")

        if reviewer is None:
            raise _error(404, "Replacement reviewer not found")

        if (
            not reviewer.is_active
            or reviewer.role != UserRole.employee
            or reviewer.seniority != Seniority.senior
        ):
            raise _error(
                409,
                "The replacement reviewer must be an active senior employee",
            )

        if reviewer.id == author.id:
            raise _error(409, "An employee cannot review their own report")

        if (
            author.specialty_id is None
            or reviewer.specialty_id != author.specialty_id
        ):
            raise _error(
                409,
                "The replacement reviewer must have the author's specialty",
            )

        # The author may have left the office after submitting.
        # Historical submitted work must still be reviewable.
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
            raise _error(
                409,
                "The reporting requirement changed; reload the entry",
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

        if (
            report is None
            or report.report_type != ReportType.junior_update
        ):
            raise _error(
                409,
                "Reviewer reassignment requires a junior report",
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
            or revision.submitted_at is None
        ):
            raise _error(
                409,
                (
                    "This action requires the report's latest revision "
                    "to be submitted"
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
            raise _error(404, "Report entry not found")

        if (
            entry.task_id != info.task_id
            or entry.project_id != info.project_id
        ):
            raise _error(
                409,
                "The entry target changed; reload and retry",
            )

        if entry.task_id is not None:
            current_project_id = db.scalar(
                select(
                    func.coalesce(
                        entry_task.project_id,
                        parent_task.project_id,
                    )
                )
                .select_from(entry_task)
                .outerjoin(
                    parent_task,
                    parent_task.id == entry_task.parent_task_id,
                )
                .where(entry_task.id == entry.task_id)
            )

            if current_project_id != project_id:
                raise _error(
                    409,
                    "The task's project changed; reload and retry",
                )

        if entry.reviewer_id != data.expected_reviewer_id:
            raise _error(
                409,
                "The assigned reviewer changed; refresh before retrying",
            )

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
            raise _error(
                409,
                (
                    "An entry with a saved review or senior-report "
                    "contribution cannot change reviewer"
                ),
            )

        if project_id is not None:
            membership_id = db.scalar(
                select(ProjectMembership.id)
                .where(
                    ProjectMembership.project_id == project_id,
                    ProjectMembership.user_id == reviewer.id,
                    ProjectMembership.left_at.is_(None),
                )
                .limit(1)
            )

            if membership_id is None:
                raise _error(
                    409,
                    "The replacement reviewer must be a current project member",
                )

        previous_reviewer_id = entry.reviewer_id

        if previous_reviewer_id != reviewer.id:
            entry.reviewer_id = reviewer.id

            db.add(
                AuditEvent(
                    actor_id=manager.id,
                    action="submitted_report_reviewer_reassigned",
                    record_type="report_entry",
                    record_id=entry.id,
                    change_summary={
                        "report_id": report.id,
                        "revision_id": revision.id,
                        "version_number": revision.version_number,
                        "project_id": project_id,
                        "previous_reviewer_id": previous_reviewer_id,
                        "new_reviewer_id": reviewer.id,
                        "reason": data.reason,
                    },
                )
            )

        # Report text, submission timestamps, task reviewer,
        # task ownership, and prior decisions remain unchanged.
        db.flush()
        result = ReportEntryReviewerOut.model_validate(entry)
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed reassigning a report reviewer"
        )

        raise _error(
            503,
            "Report reviewer reassignment is temporarily unavailable",
        ) from None