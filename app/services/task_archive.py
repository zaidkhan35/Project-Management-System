import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.task_archive import TaskArchiveCreate, TaskArchiveOut
from model import (
    AuditEvent,
    CoverageStatus,
    Project,
    ProjectScopeEvent,
    ProjectStatus,
    Task,
    TaskCoverage,
    TaskStatus,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# ARCHIVE A TASK
#
# Main task: archive it and its non-archived subtasks.
# Subtask: archive only that subtask.
#
# Preserve statuses, completion timestamps, assignments,
# progress records, submissions, reports, and reviews.
#
# Lock order: project -> main task -> subtasks by ID.
# ============================================================

def archive_task(
    *,
    db: Session,
    task_id: int,
    data: TaskArchiveCreate,
    current_manager: User,
) -> TaskArchiveOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can archive tasks",
        )

    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    try:
        info = db.execute(
            select(Task.project_id, Task.parent_task_id)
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

        if main_task is None:
            raise HTTPException(
                status_code=409,
                detail="Task hierarchy is invalid",
            )

        is_subtask = info.parent_task_id is not None

        if is_subtask:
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
                    detail="Subtask not found",
                )
        else:
            task = main_task

        # Repeated requests do not change timestamps or add events.
        if task.archived_at is not None:
            result = TaskArchiveOut(
                task_id=task.id,
                project_id=project.id,
                archived_at=task.archived_at,
                newly_archived_task_ids=[],
                already_archived=True,
            )

            db.commit()
            return result

        if (
            project.archived_at is not None
            or project.status not in {
                ProjectStatus.planned,
                ProjectStatus.active,
            }
        ):
            raise HTTPException(
                status_code=409,
                detail="Task archiving requires a planned or active project",
            )

        if is_subtask and main_task.archived_at is not None:
            raise HTTPException(
                status_code=409,
                detail="The main task is already archived",
            )

        if is_subtask:
            affected_tasks = [task]

            # Parent coverage can include this subtask's reviewer.
            coverage_task_ids = {task.id, main_task.id}

        else:
            children = db.scalars(
                select(Task)
                .where(Task.parent_task_id == main_task.id)
                .order_by(Task.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).all()

            affected_tasks = [
                main_task,
                *[
                    child
                    for child in children
                    if child.archived_at is None
                ],
            ]

            # Include already-archived children defensively when
            # checking for unresolved coverage.
            coverage_task_ids = {
                main_task.id,
                *[child.id for child in children],
            }

        if (
            main_task.status == TaskStatus.in_review
            or any(
                item.status == TaskStatus.in_review
                for item in affected_tasks
            )
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Resolve pending task reviews before archiving "
                    "this task or changing its subtask scope"
                ),
            )

        coverage_id = db.scalar(
            select(TaskCoverage.id)
            .where(
                TaskCoverage.task_id.in_(coverage_task_ids),
                TaskCoverage.status.in_([
                    CoverageStatus.scheduled,
                    CoverageStatus.active,
                ]),
            )
            .limit(1)
        )

        if coverage_id is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Resolve scheduled or active leave coverage "
                    "before archiving this work"
                ),
            )

        now = datetime.now(timezone.utc)
        archived_ids = []

        for item in affected_tasks:
            item.archived_at = now
            item.updated_at = now
            archived_ids.append(item.id)

        # The existing progress query finds:
        # - Main-task events through task_id.
        # - Project-wide events through project_id.
        #
        # Populate exactly one target to satisfy ck_scope_target.
        db.add(
            ProjectScopeEvent(
                project_id=project.id if is_subtask else None,
                task_id=None if is_subtask else task.id,
                event_type=(
                    "subtask_archived"
                    if is_subtask
                    else "main_task_archived"
                ),
                changed_by=current_manager.id,
                reason=data.reason,
                created_at=now,
            )
        )

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="task_archived",
                record_type="task",
                record_id=task.id,
                change_summary={
                    "project_id": project.id,
                    "reason": data.reason,
                    "archived_task_ids": archived_ids,
                    "archived_at": now.isoformat(),
                    "main_task_removed_from_scope": not is_subtask,
                },
            )
        )

        db.flush()

        result = TaskArchiveOut(
            task_id=task.id,
            project_id=project.id,
            archived_at=now,
            newly_archived_task_ids=archived_ids,
            already_archived=False,
        )

        db.commit()
        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed archiving task")

        raise HTTPException(
            status_code=503,
            detail="Task archiving is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None