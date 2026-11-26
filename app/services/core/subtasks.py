"""Subtasks operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, Project, ProjectStatus, User, UserRole, Task, TaskStatus, ProjectMembership, TaskAssignmentHistory, Seniority, TaskProgressUpdate
from app.schemas.core.subtasks import SubtaskCreate
from app.schemas.core.subtasks import SubtaskOut
import logging

logger = logging.getLogger(__name__)


def create_subtask(*, parent_task_id: int, data: SubtaskCreate, response: Response, current_user: User, db: Session, x_requested_with: str):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    if parent_task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Parent task ID must be greater than zero",
        )

    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
        or current_user.seniority != Seniority.senior
    ):
        raise HTTPException(
            status_code=403,
            detail="Only the responsible senior can create subtasks",
        )

    try:
        # Find the project first, then acquire locks in order:
        # project -> parent task -> employee accounts in ID order.
        parent_info = db.execute(
            select(Task.project_id, Task.parent_task_id)
            .where(Task.id == parent_task_id)
        ).first()

        if parent_info is None:
            raise HTTPException(
                status_code=404,
                detail="Parent task not found",
            )

        if parent_info.parent_task_id is not None:
            raise HTTPException(
                status_code=409,
                detail="A subtask cannot have its own subtasks",
            )

        project = db.scalar(
            select(Project)
            .where(Project.id == parent_info.project_id)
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
                detail="Subtasks require a planned or active project",
            )

        parent = db.scalar(
            select(Task)
            .where(Task.id == parent_task_id)
            .with_for_update()
        )

        if parent is None:
            raise HTTPException(
                status_code=404,
                detail="Parent task not found",
            )

        if (
            parent.project_id != project.id
            or parent.parent_task_id is not None
            or parent.archived_at is not None
            or parent.status not in {
                TaskStatus.todo,
                TaskStatus.in_progress,
            }
        ):
            raise HTTPException(
                status_code=409,
                detail="This main task cannot receive new subtasks",
            )

        owner_id = db.scalar(
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == parent.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
        )

        if owner_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Only the current main task owner can create subtasks",
            )

        senior_membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == current_user.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if senior_membership_id is None:
            raise HTTPException(
                status_code=403,
                detail="You must be a current member of this project",
            )

        # Refresh both accounts under locks before comparing specialties.
        # Consistent ordering avoids senior/junior lock-order inversions.
        accounts = db.scalars(
            select(User)
            .where(User.id.in_({current_user.id, data.assignee_id}))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        accounts_by_id = {account.id: account for account in accounts}
        senior = accounts_by_id.get(current_user.id)
        junior = accounts_by_id.get(data.assignee_id)

        if (
            senior is None
            or not senior.is_active
            or senior.role != UserRole.employee
            or senior.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=403,
                detail="The responsible senior account is unavailable",
            )

        if junior is None:
            raise HTTPException(
                status_code=404,
                detail="Junior employee not found",
            )

        if (
            not junior.is_active
            or junior.role != UserRole.employee
            or junior.seniority != Seniority.junior
        ):
            raise HTTPException(
                status_code=409,
                detail="Subtasks must be assigned to an active junior employee",
            )

        # Match the same-specialty rule enforced by daily reporting.
        if (
            senior.specialty_id is None
            or junior.specialty_id is None
            or junior.specialty_id != senior.specialty_id
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "The junior and responsible senior must have "
                    "the same configured specialty"
                ),
            )

        junior_membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == junior.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if junior_membership_id is None:
            raise HTTPException(
                status_code=409,
                detail="The junior must first be added to this project",
            )

        # Find the latest owner of each existing subtask.
        latest_subtask_owner = (
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == Task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
            .correlate(Task)
            .scalar_subquery()
        )

        existing_junior_ids = set(
            db.scalars(
                select(latest_subtask_owner)
                .select_from(Task)
                .where(
                    Task.parent_task_id == parent.id,
                    Task.archived_at.is_(None),
                )
                .distinct()
            ).all()
        )

        if None in existing_junior_ids:
            raise HTTPException(
                status_code=503,
                detail="Subtask assignment history is incomplete",
            )

        if (
            junior.id not in existing_junior_ids
            and len(existing_junior_ids) >= 2
        ):
            raise HTTPException(
                status_code=409,
                detail="This main task already has two junior assignees",
            )

        now = datetime.now(timezone.utc)
        due_at = data.due_at.astimezone(timezone.utc)

        if due_at <= now:
            raise HTTPException(
                status_code=422,
                detail="A new subtask's deadline must be in the future",
            )

        if due_at > parent.due_at:
            raise HTTPException(
                status_code=422,
                detail="Subtask deadline cannot be after the main task deadline",
            )

        subtask = Task(
            project_id=None,
            parent_task_id=parent.id,
            title=data.title,
            description=data.description,
            reviewer_id=current_user.id,
            created_by=current_user.id,
            priority=data.priority,
            status=TaskStatus.todo,
            due_at=due_at,
            completed_at=None,
            archived_at=None,
        )

        db.add(subtask)
        db.flush()

        db.add_all([
            TaskAssignmentHistory(
                task_id=subtask.id,
                sequence_number=1,
                new_assignee=junior.id,
                changed_by=current_user.id,
                reason="Initial subtask assignment",
                changed_at=now,
            ),
            TaskProgressUpdate(
                task_id=subtask.id,
                sequence_number=1,
                progress_percent=0,
                changed_by=current_user.id,
                reason="Initial subtask progress",
                changed_at=now,
            ),
            AuditEvent(
                actor_id=current_user.id,
                action="subtask_created",
                record_type="task",
                record_id=subtask.id,
                change_summary={
                    "parent_task_id": parent.id,
                    "project_id": project.id,
                    "assignee_id": junior.id,
                    "reviewer_id": current_user.id,
                },
            ),
        ])

        db.flush()

        result = SubtaskOut(
            id=subtask.id,
            parent_task_id=parent.id,
            project_id=project.id,
            title=subtask.title,
            description=subtask.description,
            priority=subtask.priority,
            status=subtask.status,
            due_at=subtask.due_at,
            assignee_id=junior.id,
            reviewer_id=current_user.id,
            progress_percent=0,
            created_by=subtask.created_by,
            created_at=subtask.created_at,
        )

        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating subtask")

        raise HTTPException(
            status_code=503,
            detail="Subtask creation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def list_subtasks(*, parent_task_id: int, response: Response, task_status: TaskStatus | None, include_archived: bool, limit: int, offset: int, current_user: User, db: Session):
    if parent_task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Parent task ID must be greater than zero",
        )

    try:
        parent = db.scalar(
            select(Task).where(Task.id == parent_task_id)
        )

        if parent is None:
            raise HTTPException(
                status_code=404,
                detail="Parent task not found",
                headers={"Cache-Control": "no-store"},
            )

        if parent.parent_task_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Subtasks can only be listed under a main task",
            )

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
            .where(Task.parent_task_id == parent.id)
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

        for subtask, assignee_id, progress_percent in rows:
            if (
                assignee_id is None
                or progress_percent is None
                or subtask.reviewer_id is None
            ):
                logger.error(
                    "Missing assignment, progress, or reviewer for subtask %s",
                    subtask.id,
                )

                raise HTTPException(
                    status_code=503,
                    detail="Subtask data is incomplete. Contact the manager.",
                    headers={"Cache-Control": "no-store"},
                )

            result.append(
                SubtaskOut(
                    id=subtask.id,
                    parent_task_id=parent.id,
                    project_id=parent.project_id,
                    title=subtask.title,
                    description=subtask.description,
                    priority=subtask.priority,
                    status=subtask.status,
                    due_at=subtask.due_at,
                    assignee_id=assignee_id,
                    reviewer_id=subtask.reviewer_id,
                    progress_percent=progress_percent,
                    created_by=subtask.created_by,
                    created_at=subtask.created_at,
                )
            )

    except SQLAlchemyError:
        logger.error("Database operation failed listing subtasks")

        raise HTTPException(
            status_code=503,
            detail="Subtask listing is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
