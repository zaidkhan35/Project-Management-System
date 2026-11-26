"""Task Reviews operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, Project, ProjectStatus, User, UserRole, Task, TaskStatus, ProjectMembership, Seniority, TaskProgressUpdate, ReviewDecision, TaskReview, TaskSubmission
from app.schemas.core.task_reviews import TaskReviewCreate
from app.schemas.core.task_reviews import TaskReviewOut
import logging

logger = logging.getLogger(__name__)


def review_task_submission(*, submission_id: int, data: TaskReviewCreate, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    if submission_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Submission ID must be greater than zero",
        )

    if (
        current_user.role != UserRole.employee
        or current_user.seniority != Seniority.senior
    ):
        raise HTTPException(
            status_code=403,
            detail="Only the assigned senior reviewer can review submissions",
        )

    try:
        # Locate the submission's task and its parent.
        submission_info = db.execute(
            select(
                TaskSubmission.task_id,
                Task.parent_task_id,
            )
            .join(Task, Task.id == TaskSubmission.task_id)
            .where(TaskSubmission.id == submission_id)
        ).first()

        if submission_info is None:
            raise HTTPException(
                status_code=404,
                detail="Submission not found",
            )

        if submission_info.parent_task_id is None:
            raise HTTPException(
                status_code=409,
                detail="Main task submissions do not require this review",
            )

        project_id = db.scalar(
            select(Task.project_id)
            .where(
                Task.id == submission_info.parent_task_id,
                Task.parent_task_id.is_(None),
            )
        )

        # Follow the same lock order as submission and progress:
        # project -> main task -> subtask -> submission.
        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
        )

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
            )

        if project.status != ProjectStatus.active:
            raise HTTPException(
                status_code=409,
                detail="Reviews require an active project",
            )

        parent = db.scalar(
            select(Task)
            .where(
                Task.id == submission_info.parent_task_id,
                Task.project_id == project.id,
                Task.parent_task_id.is_(None),
            )
            .with_for_update()
        )

        if (
            parent is None
            or parent.archived_at is not None
            or parent.status not in {
                TaskStatus.todo,
                TaskStatus.in_progress,
            }
        ):
            raise HTTPException(
                status_code=409,
                detail="The main task is unavailable for review",
            )

        task = db.scalar(
            select(Task)
            .where(
                Task.id == submission_info.task_id,
                Task.parent_task_id == parent.id,
            )
            .with_for_update()
        )

        if task is None:
            raise HTTPException(
                status_code=404,
                detail="Subtask not found",
            )

        if task.reviewer_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="You are not the assigned reviewer for this subtask",
            )

        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == current_user.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=403,
                detail="The reviewer must be a current project member",
            )

        if (
            task.archived_at is not None
            or task.status != TaskStatus.in_review
        ):
            raise HTTPException(
                status_code=409,
                detail="This subtask is not awaiting review",
            )

        submission = db.scalar(
            select(TaskSubmission)
            .where(
                TaskSubmission.id == submission_id,
                TaskSubmission.task_id == task.id,
            )
            .with_for_update()
        )

        if submission is None:
            raise HTTPException(
                status_code=404,
                detail="Submission not found",
            )

        if submission.submitted_by == current_user.id:
            raise HTTPException(
                status_code=403,
                detail="You cannot review your own submission",
            )

        latest_submission_id = db.scalar(
            select(TaskSubmission.id)
            .where(TaskSubmission.task_id == task.id)
            .order_by(TaskSubmission.attempt_number.desc())
            .limit(1)
        )

        if latest_submission_id != submission.id:
            raise HTTPException(
                status_code=409,
                detail="Only the latest submission can be reviewed",
            )

        existing_review_id = db.scalar(
            select(TaskReview.id)
            .where(TaskReview.submission_id == submission.id)
        )

        if existing_review_id is not None:
            raise HTTPException(
                status_code=409,
                detail="This submission has already been reviewed",
            )

        if data.decision == ReviewDecision.approved:
            latest_progress = db.scalar(
                select(TaskProgressUpdate.progress_percent)
                .where(TaskProgressUpdate.task_id == task.id)
                .order_by(
                    TaskProgressUpdate.sequence_number.desc()
                )
                .limit(1)
            )

            if latest_progress != 100:
                raise HTTPException(
                    status_code=409,
                    detail="Subtask progress must be 100% for approval",
                )

        reviewed_at = datetime.now(timezone.utc)

        review = TaskReview(
            submission_id=submission.id,
            reviewer_id=current_user.id,
            decision=data.decision,
            feedback=data.feedback,
            reviewed_at=reviewed_at,
        )

        db.add(review)

        if data.decision == ReviewDecision.approved:
            task.status = TaskStatus.done
            task.completed_at = reviewed_at
        else:
            task.status = TaskStatus.in_progress
            task.completed_at = None

        task.updated_at = reviewed_at

        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="task_submission_reviewed",
                record_type="task",
                record_id=task.id,
                change_summary={
                    "submission_id": submission.id,
                    "decision": data.decision.value,
                    "status": task.status.value,
                },
            )
        )

        db.flush()

        result = TaskReviewOut.model_validate(review)

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed reviewing submission")

        raise HTTPException(
            status_code=503,
            detail="Submission review is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
