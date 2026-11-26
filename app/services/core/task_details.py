import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.core.tasks import TaskDetailsOut, TaskDetailsUpdate
from model import (
    AuditEvent,
    Project,
    ProjectStatus,
    Task,
    TaskStatus,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# UPDATE MAIN TASK OR SUBTASK DETAILS
#
# Lock order: project -> main task -> subtask.
#
# Does not change ownership, progress, submissions, or reviews.
# Deadline changes and other edits are recorded in the audit.
# ============================================================

def update_task_details(
    *,
    db: Session,
    task_id: int,
    data: TaskDetailsUpdate,
    current_manager: User,
) -> TaskDetailsOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can edit task details",
        )

    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    try:
        info = db.execute(
            select(
                Task.project_id,
                Task.parent_task_id,
            )
            .where(Task.id == task_id)
        ).first()

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Task not found",
            )

        main_task_id = info.parent_task_id or task_id
        project_id = info.project_id

        if info.parent_task_id is not None:
            project_id = db.scalar(
                select(Task.project_id)
                .where(
                    Task.id == main_task_id,
                    Task.parent_task_id.is_(None),
                )
            )

        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if project is None:
            raise HTTPException(
                status_code=409,
                detail="Task project is unavailable",
            )

        if (
            project.archived_at is not None
            or project.status not in {
                ProjectStatus.planned,
                ProjectStatus.active,
            }
        ):
            raise HTTPException(
                status_code=409,
                detail="Task editing requires a planned or active project",
            )

        main_task = db.scalar(
            select(Task)
            .where(
                Task.id == main_task_id,
                Task.project_id == project.id,
                Task.parent_task_id.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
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
                detail="The main task is unavailable for editing",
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
                .execution_options(populate_existing=True)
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
                detail=(
                    "Submitted, completed, or archived tasks "
                    "cannot be edited here"
                ),
            )

        now = datetime.now(timezone.utc)
        new_due_at = data.due_at.astimezone(timezone.utc)
        deadline_changed = new_due_at != task.due_at

        # Editing an overdue task's title does not require changing
        # its existing deadline. A changed deadline must be future.
        if deadline_changed and new_due_at <= now:
            raise HTTPException(
                status_code=422,
                detail="A changed task deadline must be in the future",
            )

        if deadline_changed:
            if task.parent_task_id is not None:
                if new_due_at > main_task.due_at:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "A subtask deadline cannot exceed "
                            "its main task deadline"
                        ),
                    )

            else:
                # Existing task mutations also lock the project first.
                # No child deadline is changed automatically.
                conflicting_child_id = db.scalar(
                    select(Task.id)
                    .where(
                        Task.parent_task_id == task.id,
                        Task.archived_at.is_(None),
                        Task.due_at > new_due_at,
                    )
                    .limit(1)
                )

                if conflicting_child_id is not None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "The main task deadline cannot be earlier "
                            "than a non-archived subtask deadline"
                        ),
                    )

        before = {
            "title": task.title,
            "description": task.description,
            "priority": task.priority.value,
            "due_at": task.due_at.astimezone(
                timezone.utc
            ).isoformat(),
        }

        after = {
            "title": data.title,
            "description": data.description,
            "priority": data.priority.value,
            "due_at": new_due_at.isoformat(),
        }

        changes = {
            field: {
                "before": before[field],
                "after": after[field],
            }
            for field in before
            if before[field] != after[field]
        }

        # Repeating identical details does not create another audit.
        if changes:
            task.title = data.title
            task.description = data.description
            task.priority = data.priority
            task.due_at = new_due_at
            task.updated_at = now

            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="task_details_updated",
                    record_type="task",
                    record_id=task.id,
                    change_summary={
                        "project_id": project.id,
                        "reason": data.reason,
                        "changes": changes,
                    },
                )
            )

        db.flush()

        result = TaskDetailsOut(
            id=task.id,
            project_id=project.id,
            parent_task_id=task.parent_task_id,
            title=task.title,
            description=task.description,
            priority=task.priority,
            status=task.status,
            due_at=task.due_at,
            updated_at=task.updated_at,
        )

        db.commit()
        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed updating task details"
        )

        raise HTTPException(
            status_code=503,
            detail="Task editing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None