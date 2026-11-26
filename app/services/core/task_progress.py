"""Task Progress operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, Project, ProjectStatus, User, Task, TaskStatus, ProjectMembership, TaskAssignmentHistory, TaskProgressUpdate
from app.schemas.core.task_progress import TaskProgressCreate
from app.schemas.core.task_progress import TaskProgressOut
import logging

logger = logging.getLogger(__name__)


def update_task_progress(*, task_id: int, data: TaskProgressCreate, response: Response, current_user: User, db: Session, x_requested_with: str):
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

        # Find the main task and its project.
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

        # Lock in a consistent order:
        # project -> main task -> subtask, when applicable.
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
                detail="Progress can only be updated in an active project",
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

        if main_task is None:
            raise HTTPException(
                status_code=409,
                detail="Task hierarchy is invalid",
            )

        editable_statuses = {
            TaskStatus.todo,
            TaskStatus.in_progress,
        }

        if (
            main_task.archived_at is not None
            or main_task.status not in editable_statuses
        ):
            raise HTTPException(
                status_code=409,
                detail="The main task is archived, submitted, or completed",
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
                detail="This task is archived, submitted, or completed",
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
                detail="Only the current assignee can update progress",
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
                detail="You must be a current member of this project",
            )

        previous = db.scalar(
            select(TaskProgressUpdate)
            .where(TaskProgressUpdate.task_id == task.id)
            .order_by(
                TaskProgressUpdate.sequence_number.desc()
            )
            .limit(1)
        )

        if previous is None:
            raise HTTPException(
                status_code=503,
                detail="Task progress history is incomplete",
            )

        # Repeating the same percentage creates no duplicate.
        progress_record = previous

        if data.progress_percent != previous.progress_percent:
            if (
                data.progress_percent < previous.progress_percent
                and data.reason is None
            ):
                raise HTTPException(
                    status_code=422,
                    detail="A reason is required when decreasing progress",
                )

            now = datetime.now(timezone.utc)

            progress_record = TaskProgressUpdate(
                task_id=task.id,
                sequence_number=previous.sequence_number + 1,
                progress_percent=data.progress_percent,
                changed_by=current_user.id,
                reason=data.reason,
                changed_at=now,
            )

            db.add(progress_record)

            # Starting work changes todo to in_progress.
            # Even 100% still requires task submission.
            if (
                task.status == TaskStatus.todo
                and data.progress_percent > 0
            ):
                task.status = TaskStatus.in_progress

            task.updated_at = now

            db.add(
                AuditEvent(
                    actor_id=current_user.id,
                    action="task_progress_updated",
                    record_type="task",
                    record_id=task.id,
                    change_summary={
                        "before": previous.progress_percent,
                        "after": data.progress_percent,
                        "sequence_number": progress_record.sequence_number,
                        "reason": data.reason,
                    },
                )
            )

        db.flush()

        result = TaskProgressOut.model_validate(progress_record)

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed updating task progress")

        raise HTTPException(
            status_code=503,
            detail="Progress update is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def get_task_progress_history(*, task_id: int, response: Response, limit: int, offset: int, current_user: User, db: Session):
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

        progress_records = db.scalars(
            select(TaskProgressUpdate)
            .where(TaskProgressUpdate.task_id == task_id)
            .order_by(
                TaskProgressUpdate.sequence_number.desc()
            )
            .offset(offset)
            .limit(limit)
        ).all()

        result = [
            TaskProgressOut.model_validate(record)
            for record in progress_records
        ]

    except SQLAlchemyError:
        logger.error("Database operation failed reading progress history")

        raise HTTPException(
            status_code=503,
            detail="Progress history is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
