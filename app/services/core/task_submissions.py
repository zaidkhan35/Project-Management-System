"""Task Submissions operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from math import ceil
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, Project, ProjectStatus, User, UserRole, Task, TaskStatus, ProjectMembership, TaskAssignmentHistory, Seniority, TaskProgressUpdate, ReviewDecision, TaskReview, TaskSubmission
from app.schemas.core.task_submissions import TaskSubmit
from app.schemas.core.task_submissions import TaskSubmissionOut
from app.schemas.core.task_reviews import TaskReviewOut
from app.schemas.core.task_submissions import TaskSubmissionHistoryOut
import logging

logger = logging.getLogger(__name__)


def submit_task(*, task_id: int, data: TaskSubmit, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    try:
        task_info = db.execute(
            select(Task.project_id, Task.parent_task_id)
            .where(Task.id == task_id)
        ).first()

        if task_info is None:
            raise HTTPException(
                status_code=404,
                detail="Task not found",
            )

        main_task_id = task_info.parent_task_id or task_id

        if task_info.parent_task_id is None:
            project_id = task_info.project_id
        else:
            project_id = db.scalar(
                select(Task.project_id)
                .where(
                    Task.id == main_task_id,
                    Task.parent_task_id.is_(None),
                )
            )

        # Lock project -> main task -> subtask.
        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
        )

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Task project not found",
            )

        if project.status != ProjectStatus.active:
            raise HTTPException(
                status_code=409,
                detail="Tasks can only be submitted in an active project",
            )

        main_task = db.scalar(
            select(Task)
            .where(
                Task.id == main_task_id,
                Task.project_id == project.id,
                Task.parent_task_id.is_(None),
            )
            .with_for_update()
        )

        editable_statuses = {
            TaskStatus.todo,
            TaskStatus.in_progress,
        }

        if (
            main_task is None
            or main_task.archived_at is not None
            or main_task.status not in editable_statuses
        ):
            raise HTTPException(
                status_code=409,
                detail="The main task is unavailable for submission",
            )

        if task_id == main_task.id:
            task = main_task
        else:
            task = db.scalar(
                select(Task)
                .where(
                    Task.id == task_id,
                    Task.parent_task_id == main_task.id,
                )
                .with_for_update()
            )

        if task is None:
            raise HTTPException(
                status_code=404,
                detail="Task not found",
            )

        if (
            task.archived_at is not None
            or task.status not in editable_statuses
        ):
            raise HTTPException(
                status_code=409,
                detail="Task is archived, already submitted, or completed",
            )

        owner_id = db.scalar(
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
        )

        if owner_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Only the current assignee can submit this task",
            )

        is_subtask = task.parent_task_id is not None

        required_seniority = (
            Seniority.junior if is_subtask else Seniority.senior
        )

        if (
            current_user.role != UserRole.employee
            or current_user.seniority != required_seniority
        ):
            raise HTTPException(
                status_code=403,
                detail="Your employee category cannot submit this task type",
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
                detail="You must be a current project member",
            )

        progress = db.scalar(
            select(TaskProgressUpdate.progress_percent)
            .where(TaskProgressUpdate.task_id == task.id)
            .order_by(
                TaskProgressUpdate.sequence_number.desc()
            )
            .limit(1)
        )

        if progress != 100:
            raise HTTPException(
                status_code=409,
                detail="Update task progress to 100% before submitting",
            )

        if is_subtask:
            if task.reviewer_id is None:
                raise HTTPException(
                    status_code=409,
                    detail="A senior reviewer must be assigned first",
                )

        else:
            # Inspect the latest submission review of each
            # non-archived subtask.
            latest_submission_id = (
                select(TaskSubmission.id)
                .where(TaskSubmission.task_id == Task.id)
                .order_by(TaskSubmission.attempt_number.desc())
                .limit(1)
                .correlate(Task)
                .scalar_subquery()
            )

            latest_review_decision = (
                select(TaskReview.decision)
                .where(
                    TaskReview.submission_id == latest_submission_id
                )
                .correlate(Task)
                .scalar_subquery()
            )

            subtask_results = db.execute(
                select(
                    Task.id,
                    Task.status,
                    latest_review_decision.label("review_decision"),
                )
                .where(
                    Task.parent_task_id == task.id,
                    Task.archived_at.is_(None),
                )
            ).all()

            for subtask_id, status, decision in subtask_results:
                if (
                    status != TaskStatus.done
                    or decision != ReviewDecision.approved
                ):
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Subtask {subtask_id} must be "
                            "completed and approved first"
                        ),
                    )

        previous_attempt = db.scalar(
            select(TaskSubmission.attempt_number)
            .where(TaskSubmission.task_id == task.id)
            .order_by(TaskSubmission.attempt_number.desc())
            .limit(1)
        )

        submitted_at = datetime.now(timezone.utc)

        submission = TaskSubmission(
            task_id=task.id,
            attempt_number=(previous_attempt or 0) + 1,
            submitted_by=current_user.id,
            submitted_at=submitted_at,
            due_at_snapshot=task.due_at,
            submission_note=data.submission_note,
        )

        db.add(submission)

        if is_subtask:
            task.status = TaskStatus.in_review
            task.completed_at = None
        else:
            task.status = TaskStatus.done
            task.completed_at = submitted_at

        task.updated_at = submitted_at

        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="task_submitted",
                record_type="task",
                record_id=task.id,
                change_summary={
                    "submission_id": submission.id,
                    "attempt_number": submission.attempt_number,
                    "status": task.status.value,
                },
            )
        )

        delay = (
            submission.submitted_at - submission.due_at_snapshot
        ).total_seconds()

        result = TaskSubmissionOut(
            id=submission.id,
            task_id=submission.task_id,
            attempt_number=submission.attempt_number,
            submitted_by=submission.submitted_by,
            submitted_at=submission.submitted_at,
            due_at_snapshot=submission.due_at_snapshot,
            submission_note=submission.submission_note,
            is_late=delay > 0,
            delay_seconds=ceil(max(0, delay)),
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed submitting task")

        raise HTTPException(
            status_code=503,
            detail="Task submission is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def get_task_submission_history(*, task_id: int, response: Response, limit: int, offset: int, current_user: User, db: Session):
    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    try:
        existing_task_id = db.scalar(
            select(Task.id).where(Task.id == task_id)
        )

        if existing_task_id is None:
            raise HTTPException(
                status_code=404,
                detail="Task not found",
                headers={"Cache-Control": "no-store"},
            )

        rows = db.execute(
            select(TaskSubmission, TaskReview)
            .outerjoin(
                TaskReview,
                TaskReview.submission_id == TaskSubmission.id,
            )
            .where(TaskSubmission.task_id == task_id)
            .order_by(TaskSubmission.attempt_number.desc())
            .offset(offset)
            .limit(limit)
        ).all()

        result = []

        for submission, review in rows:
            delay = (
                submission.submitted_at
                - submission.due_at_snapshot
            ).total_seconds()

            review_output = None

            if review is not None:
                review_output = TaskReviewOut.model_validate(review)

            result.append(
                TaskSubmissionHistoryOut(
                    id=submission.id,
                    task_id=submission.task_id,
                    attempt_number=submission.attempt_number,
                    submitted_by=submission.submitted_by,
                    submitted_at=submission.submitted_at,
                    due_at_snapshot=submission.due_at_snapshot,
                    submission_note=submission.submission_note,
                    is_late=delay > 0,
                    delay_seconds=ceil(max(0, delay)),
                    review=review_output,
                )
            )

    except SQLAlchemyError:
        logger.error(
            "Database operation failed reading submission history"
        )

        raise HTTPException(
            status_code=503,
            detail="Submission history is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
