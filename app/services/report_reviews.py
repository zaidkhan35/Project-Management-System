import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.schemas.report_reviews import (
    ReportEntryReviewCreate,
    ReportEntryReviewOut,
)
from model import (
    AuditEvent,
    DailyReport,
    Project,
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
# REVIEW A SUBMITTED JUNIOR ENTRY
#
# Only the assigned, eligible senior may review the entry.
# The submitted text and task status remain unchanged.
#
# An existing decision is never overwritten.
# ============================================================

def review_report_entry(
    db: Session,
    entry_id: int,
    data: ReportEntryReviewCreate,
    current_user: User,
) -> ReportEntryReviewOut:

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
        or current_user.seniority != Seniority.senior
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active senior employees can review reports",
        )

    if entry_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Entry ID must be greater than zero",
        )

    try:
        entry_task = aliased(Task)
        parent_task = aliased(Task)

        # Resolve the project without loading draft text.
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
            .where(
                ReportEntry.id == entry_id,
                ReportEntry.reviewer_id == current_user.id,
            )
        ).first()

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Assigned report entry not found",
            )

        project_id = info.resolved_project_id

        if info.task_id is not None and project_id is None:
            raise HTTPException(
                status_code=409,
                detail="The entry's task has an invalid project hierarchy",
            )

        # ----------------------------------------------------
        # Lock order:
        # project -> users -> requirement -> report
        # -> latest revision -> entry.
        #
        # Archived projects may still have submitted work
        # awaiting review. Archiving does not erase that work.
        # ----------------------------------------------------

        if project_id is not None:
            project = db.scalar(
                select(Project)
                .where(Project.id == project_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            if project is None:
                raise HTTPException(
                    status_code=404,
                    detail="Project not found",
                )

        user_ids = sorted({current_user.id, info.author_id})

        locked_users = db.scalars(
            select(User)
            .where(User.id.in_(user_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users = {user.id: user for user in locked_users}

        reviewer = users.get(current_user.id)
        author = users.get(info.author_id)

        if (
            reviewer is None
            or not reviewer.is_active
            or reviewer.role != UserRole.employee
            or reviewer.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=403,
                detail="Your account is not eligible to review reports",
            )

        if author is None or author.id == reviewer.id:
            raise HTTPException(
                status_code=409,
                detail="The report author is invalid for this review",
            )

        if (
            reviewer.specialty_id is None
            or reviewer.specialty_id != author.specialty_id
        ):
            raise HTTPException(
                status_code=403,
                detail="The reviewer must have the author's specialty",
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

        if (
            report is None
            or report.report_type != ReportType.junior_update
        ):
            raise HTTPException(
                status_code=409,
                detail="Only junior report entries require this review",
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
            raise HTTPException(
                status_code=409,
                detail="Only the latest submitted revision can be reviewed",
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

        if entry is None or entry.reviewer_id != reviewer.id:
            raise HTTPException(
                status_code=404,
                detail="Assigned report entry not found",
            )

        if (
            entry.task_id != info.task_id
            or entry.project_id != info.project_id
        ):
            raise HTTPException(
                status_code=409,
                detail="The entry target changed; reload and retry",
            )

        # Recheck the task's resolved project after acquiring locks.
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
                raise HTTPException(
                    status_code=409,
                    detail="The task's project changed; reload and retry",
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
                raise HTTPException(
                    status_code=403,
                    detail="You must be a current member of this project",
                )

        # ----------------------------------------------------
        # Repeated identical requests are safe.
        # A saved decision or feedback cannot be overwritten.
        # ----------------------------------------------------

        existing_review = db.scalar(
            select(ReportEntryReview)
            .where(ReportEntryReview.entry_id == entry.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if existing_review is not None:
            if (
                existing_review.reviewer_id != reviewer.id
                or existing_review.decision != data.decision
                or existing_review.feedback != data.feedback
            ):
                raise HTTPException(
                    status_code=409,
                    detail="This entry already has a saved review decision",
                )

            result = ReportEntryReviewOut.model_validate(
                existing_review
            )

            db.commit()
            return result

        # ----------------------------------------------------
        # Save the decision and its audit event together.
        # Do not copy report text or feedback into the audit.
        # ----------------------------------------------------

        review = ReportEntryReview(
            entry_id=entry.id,
            reviewer_id=reviewer.id,
            decision=data.decision,
            feedback=data.feedback,
            reviewed_at=datetime.now(timezone.utc),
        )

        db.add(review)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=reviewer.id,
                action="report_entry_reviewed",
                record_type="report_entry_review",
                record_id=review.id,
                change_summary={
                    "entry_id": entry.id,
                    "report_id": report.id,
                    "revision_id": revision.id,
                    "version_number": revision.version_number,
                    "decision": data.decision.value,
                    "reviewed_at": review.reviewed_at.isoformat(),
                },
            )
        )

        result = ReportEntryReviewOut.model_validate(review)

        db.flush()
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed while saving a report review"
        )

        raise HTTPException(
            status_code=503,
            detail="Report reviewing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None