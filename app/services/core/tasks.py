"""Tasks operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, Project, ProjectStatus, User, UserRole, Task, TaskStatus, ProjectMembership, TaskAssignmentHistory, ProjectScopeEvent, Seniority, TaskProgressUpdate
from app.schemas.core.tasks import MainTaskCreate
from app.schemas.core.tasks import MainTaskOut
import logging

logger = logging.getLogger(__name__)


def create_main_task(*, project_id: int, data: MainTaskCreate, response: Response, current_manager: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    if project_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Project ID must be greater than zero",
        )

    try:
        # Coordinate with project status and membership changes.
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

        if project.status not in {
            ProjectStatus.planned,
            ProjectStatus.active,
        }:
            raise HTTPException(
                status_code=409,
                detail="Tasks can only be added to planned or active projects",
            )

        # Coordinate with employee deactivation.
        assignee = db.scalar(
            select(User)
            .where(User.id == data.assignee_id)
            .with_for_update()
        )

        if assignee is None:
            raise HTTPException(
                status_code=404,
                detail="Assignee not found",
            )

        if (
            not assignee.is_active
            or assignee.role != UserRole.employee
            or assignee.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=409,
                detail="Main tasks must be assigned to an active senior employee",
            )

        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == assignee.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=409,
                detail="Add the senior employee to this project first",
            )

        now = datetime.now(timezone.utc)
        due_at = data.due_at.astimezone(timezone.utc)

        # New tasks should start with a future deadline.
        if due_at <= now:
            raise HTTPException(
                status_code=422,
                detail="A new task's deadline must be in the future",
            )

        task = Task(
            project_id=project.id,
            parent_task_id=None,
            title=data.title,
            description=data.description,
            reviewer_id=None,
            created_by=current_manager.id,
            priority=data.priority,
            status=TaskStatus.todo,
            due_at=due_at,
            completed_at=None,
            archived_at=None,
        )

        db.add(task)
        db.flush()

        # Initial ownership: sequence 1.
        assignment = TaskAssignmentHistory(
            task_id=task.id,
            sequence_number=1,
            new_assignee=assignee.id,
            changed_by=current_manager.id,
            reason="Initial main task assignment",
            changed_at=now,
        )

        # Initial progress: sequence 1, starting at 0%.
        progress = TaskProgressUpdate(
            task_id=task.id,
            sequence_number=1,
            progress_percent=0,
            changed_by=current_manager.id,
            reason="Initial task progress",
            changed_at=now,
        )

        # The task identifies the project indirectly.
        # Only one of project_id/task_id may be populated.
        scope_event = ProjectScopeEvent(
            project_id=None,
            task_id=task.id,
            event_type="main_task_added",
            changed_by=current_manager.id,
            reason="Manager added a main task to project scope",
            created_at=now,
        )

        audit_event = AuditEvent(
            actor_id=current_manager.id,
            action="main_task_created",
            record_type="task",
            record_id=task.id,
            change_summary={
                "project_id": project.id,
                "assignee_id": assignee.id,
                "priority": task.priority.value,
            },
        )

        db.add_all([
            assignment,
            progress,
            scope_event,
            audit_event,
        ])

        db.flush()

        result = MainTaskOut(
            id=task.id,
            project_id=project.id,
            title=task.title,
            description=task.description,
            priority=task.priority,
            status=task.status,
            due_at=task.due_at,
            assignee_id=assignment.new_assignee,
            progress_percent=progress.progress_percent,
            created_by=task.created_by,
            created_at=task.created_at,
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating main task")

        raise HTTPException(
            status_code=503,
            detail="Task creation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def list_main_tasks(*, project_id: int, response: Response, task_status: TaskStatus | None, include_archived: bool, limit: int, offset: int, current_user: User, db: Session):
    if project_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Project ID must be greater than zero",
        )

    try:
        existing_project_id = db.scalar(
            select(Project.id).where(
                Project.id == project_id
            )
        )

        if existing_project_id is None:
            raise HTTPException(
                status_code=404,
                detail="Project not found",
                headers={"Cache-Control": "no-store"},
            )

        # Highest assignment sequence gives the current owner.
        latest_assignee = (
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == Task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
            .correlate(Task)
            .scalar_subquery()
        )

        # Highest progress sequence gives current completion.
        latest_progress = (
            select(TaskProgressUpdate.progress_percent)
            .where(TaskProgressUpdate.task_id == Task.id)
            .order_by(
                TaskProgressUpdate.sequence_number.desc()
            )
            .limit(1)
            .correlate(Task)
            .scalar_subquery()
        )

        statement = (
            select(
                Task,
                latest_assignee.label("assignee_id"),
                latest_progress.label("progress_percent"),
            )
            .where(
                Task.project_id == project_id,
                Task.parent_task_id.is_(None),
            )
        )

        if not include_archived:
            statement = statement.where(
                Task.archived_at.is_(None)
            )

        if task_status is not None:
            statement = statement.where(
                Task.status == task_status
            )

        statement = (
            statement
            .order_by(Task.created_at.desc(), Task.id.desc())
            .offset(offset)
            .limit(limit)
        )

        rows = db.execute(statement).all()

        result = []

        for task, assignee_id, progress_percent in rows:
            # Every task must have its initial history records.
            # Do not silently report missing history as 0%.
            if assignee_id is None or progress_percent is None:
                logger.error(
                    "Missing assignment or progress history for task %s",
                    task.id,
                )

                raise HTTPException(
                    status_code=503,
                    detail="Task history is incomplete. Contact the manager.",
                    headers={"Cache-Control": "no-store"},
                )

            result.append(
                MainTaskOut(
                    id=task.id,
                    project_id=task.project_id,
                    title=task.title,
                    description=task.description,
                    priority=task.priority,
                    status=task.status,
                    due_at=task.due_at,
                    assignee_id=assignee_id,
                    progress_percent=progress_percent,
                    created_by=task.created_by,
                    created_at=task.created_at,
                )
            )

    except SQLAlchemyError:
        logger.error("Database operation failed listing main tasks")

        raise HTTPException(
            status_code=503,
            detail="Task listing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
