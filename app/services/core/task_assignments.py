"""Task Assignments operations extracted from main.py.

Route inputs are supplied explicitly; existing transactions and HTTP behavior
are preserved, including cookies, response headers and permission checks.
"""

from datetime import datetime, timezone
from fastapi import HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from model import AuditEvent, Project, ProjectStatus, User, UserRole, Task, TaskStatus, ProjectMembership, TaskAssignmentHistory, Seniority, TaskCoverage, CoverageStatus
from app.schemas.core.task_assignments import TaskReassign
from app.schemas.core.task_assignments import TaskAssignmentOut
import logging

logger = logging.getLogger(__name__)


def reassign_task(*, task_id: int, data: TaskReassign, response: Response, current_manager: User, db: Session, x_requested_with: str):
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

    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can reassign tasks",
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

        # Follow the shared lock order.
        project = db.scalar(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if project is None:
            raise HTTPException(
                status_code=404,
                detail="Task project not found",
            )

        if project.status not in {
            ProjectStatus.planned,
            ProjectStatus.active,
        }:
            raise HTTPException(
                status_code=409,
                detail="Reassignment requires a planned or active project",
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
                detail="The main task is unavailable for reassignment",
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
                detail="Archived, submitted, or completed tasks cannot be reassigned",
            )

        is_subtask = task.parent_task_id is not None

        # Do not conflict with a scheduled automatic return.
        # For main-task transfers, also check child coverage.
        coverage_statement = select(TaskCoverage.id).where(
            TaskCoverage.status.in_([
                CoverageStatus.scheduled,
                CoverageStatus.active,
            ])
        )

        if is_subtask:
            coverage_statement = coverage_statement.where(
                TaskCoverage.task_id == task.id
            )
        else:
            child_ids = select(Task.id).where(
                Task.parent_task_id == task.id
            )

            coverage_statement = coverage_statement.where(
                or_(
                    TaskCoverage.task_id == task.id,
                    TaskCoverage.task_id.in_(child_ids),
                )
            )

        if db.scalar(coverage_statement.limit(1)) is not None:
            raise HTTPException(
                status_code=409,
                detail="Resolve scheduled or active leave coverage before manual reassignment",
            )

        previous_assignment = db.scalar(
            select(TaskAssignmentHistory)
            .where(TaskAssignmentHistory.task_id == task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
        )

        if previous_assignment is None:
            raise HTTPException(
                status_code=503,
                detail="Task assignment history is incomplete",
            )

        previous_owner_id = previous_assignment.new_assignee

        if data.assignee_id == previous_owner_id:
            raise HTTPException(
                status_code=409,
                detail="This employee already owns the task",
            )

        # Lock affected children before accounts. Only unfinished reviews
        # held by the previous owner will be transferred.
        review_transfers = []
        child_owner_ids = {}

        if not is_subtask:
            review_transfers = db.scalars(
                select(Task)
                .where(
                    Task.parent_task_id == task.id,
                    Task.archived_at.is_(None),
                    Task.status != TaskStatus.done,
                    Task.reviewer_id == previous_owner_id,
                )
                .order_by(Task.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).all()

            for child in review_transfers:
                owner_id = db.scalar(
                    select(TaskAssignmentHistory.new_assignee)
                    .where(TaskAssignmentHistory.task_id == child.id)
                    .order_by(TaskAssignmentHistory.sequence_number.desc())
                    .limit(1)
                )
                if owner_id is None:
                    raise HTTPException(
                        status_code=503,
                        detail="Subtask assignment history is incomplete",
                    )
                child_owner_ids[child.id] = owner_id

        account_ids = {
            previous_owner_id,
            data.assignee_id,
            *child_owner_ids.values(),
        }
        if is_subtask and task.reviewer_id is not None:
            account_ids.add(task.reviewer_id)

        accounts = db.scalars(
            select(User)
            .where(User.id.in_(account_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        accounts_by_id = {account.id: account for account in accounts}
        replacement = accounts_by_id.get(data.assignee_id)
        previous_owner = accounts_by_id.get(previous_owner_id)

        if replacement is None:
            raise HTTPException(
                status_code=404,
                detail="Replacement employee not found",
            )

        required_seniority = (
            Seniority.junior if is_subtask else Seniority.senior
        )

        if (
            not replacement.is_active
            or replacement.role != UserRole.employee
            or replacement.seniority != required_seniority
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Replacement must be an active "
                    f"{required_seniority.value} employee"
                ),
            )

        # Preserve the task's existing specialty when changing ownership.
        # The outgoing employee may be inactive; do not block their replacement.
        if (
            previous_owner is None
            or previous_owner.specialty_id is None
            or replacement.specialty_id is None
            or replacement.specialty_id != previous_owner.specialty_id
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "The replacement and previous owner must have "
                    "the same configured specialty"
                ),
            )

        if is_subtask:
            reviewer = accounts_by_id.get(task.reviewer_id)
            if (
                reviewer is None
                or not reviewer.is_active
                or reviewer.role != UserRole.employee
                or reviewer.seniority != Seniority.senior
                or reviewer.specialty_id != replacement.specialty_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "The subtask requires an active senior reviewer "
                        "with the replacement junior's specialty"
                    ),
                )

            reviewer_membership_id = db.scalar(
                select(ProjectMembership.id).where(
                    ProjectMembership.project_id == project.id,
                    ProjectMembership.user_id == reviewer.id,
                    ProjectMembership.left_at.is_(None),
                )
            )
            if reviewer_membership_id is None:
                raise HTTPException(
                    status_code=409,
                    detail="The subtask reviewer must be a current project member",
                )

        else:
            # Validate each junior whose reviewer will change. Separate
            # substitute reviewers and completed reviews remain untouched.
            for child in review_transfers:
                junior = accounts_by_id.get(child_owner_ids[child.id])
                if (
                    junior is None
                    or junior.role != UserRole.employee
                    or junior.seniority != Seniority.junior
                    or junior.specialty_id != replacement.specialty_id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Review transfer requires each affected junior "
                            "to have the replacement senior's specialty"
                        ),
                    )

        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == replacement.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=409,
                detail="Add the replacement employee to this project first",
            )

        if is_subtask:
            # Count owners of the OTHER non-archived subtasks,
            # then include this task's proposed replacement.
            latest_owner = (
                select(TaskAssignmentHistory.new_assignee)
                .where(TaskAssignmentHistory.task_id == Task.id)
                .order_by(
                    TaskAssignmentHistory.sequence_number.desc()
                )
                .limit(1)
                .correlate(Task)
                .scalar_subquery()
            )

            other_owner_ids = set(
                db.scalars(
                    select(latest_owner)
                    .select_from(Task)
                    .where(
                        Task.parent_task_id == main_task.id,
                        Task.id != task.id,
                        Task.archived_at.is_(None),
                    )
                    .distinct()
                ).all()
            )

            if None in other_owner_ids:
                raise HTTPException(
                    status_code=503,
                    detail="Subtask assignment history is incomplete",
                )

            resulting_owner_ids = other_owner_ids | {replacement.id}

            if len(resulting_owner_ids) > 2:
                raise HTTPException(
                    status_code=409,
                    detail="Reassignment would exceed the two-junior limit",
                )

        now = datetime.now(timezone.utc)

        assignment = TaskAssignmentHistory(
            task_id=task.id,
            sequence_number=previous_assignment.sequence_number + 1,
            new_assignee=replacement.id,
            changed_by=current_manager.id,
            reason=data.reason,
            changed_at=now,
        )

        db.add(assignment)

        for child in review_transfers:
            child.reviewer_id = replacement.id
            child.updated_at = now

        transferred_reviews = len(review_transfers)

        task.updated_at = now

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="task_reassigned",
                record_type="task",
                record_id=task.id,
                change_summary={
                    "previous_assignee": previous_owner_id,
                    "new_assignee": replacement.id,
                    "reason": data.reason,
                    "transferred_review_count": transferred_reviews,
                },
            )
        )

        db.flush()

        result = TaskAssignmentOut.model_validate(assignment)

        db.commit()

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed reassigning task")

        raise HTTPException(
            status_code=503,
            detail="Task reassignment is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result


def get_task_assignment_history(*, task_id: int, response: Response, limit: int, offset: int, current_user: User, db: Session):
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

        assignments = db.scalars(
            select(TaskAssignmentHistory)
            .where(TaskAssignmentHistory.task_id == task_id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .offset(offset)
            .limit(limit)
        ).all()

        result = [
            TaskAssignmentOut.model_validate(assignment)
            for assignment in assignments
        ]

    except SQLAlchemyError:
        logger.error(
            "Database operation failed reading assignment history"
        )

        raise HTTPException(
            status_code=503,
            detail="Assignment history is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result
