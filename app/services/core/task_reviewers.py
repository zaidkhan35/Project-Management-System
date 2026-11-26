"""Manager-controlled changes to a subtask's senior reviewer."""

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.core.task_reviewers import (
    TaskReviewerOut,
    TaskReviewerUpdate,
)
from model import (
    AuditEvent,
    Project,
    ProjectMembership,
    ProjectStatus,
    Seniority,
    Task,
    TaskAssignmentHistory,
    TaskStatus,
    TaskSubmission,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# CHANGE SUBTASK REVIEWER
#
# Only an active manager can change the reviewer.
#
# The replacement reviewer must:
# - Be an active senior employee.
# - Have the same configured specialty as the junior.
# - Be a current member of the task's project.
# - Not review their own task or pending submission.
#
# Existing submissions and completed reviews remain unchanged.
# ============================================================

def change_subtask_reviewer(
    *,
    task_id: int,
    data: TaskReviewerUpdate,
    response: Response,
    current_manager: User,
    db: Session,
    x_requested_with: str,
):
    if x_requested_with != "office-pms":
        raise HTTPException(
            status_code=403,
            detail="Required request header is missing or invalid",
        )

    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active managers can change task reviewers",
        )

    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    try:
        task_info = db.execute(
            select(
                Task.id,
                Task.parent_task_id,
            )
            .where(Task.id == task_id)
        ).first()

        if task_info is None:
            raise HTTPException(
                status_code=404,
                detail="Task not found",
            )

        if task_info.parent_task_id is None:
            raise HTTPException(
                status_code=409,
                detail="Only subtasks have an assigned senior reviewer",
            )

        project_id = db.scalar(
            select(Task.project_id)
            .where(
                Task.id == task_info.parent_task_id,
                Task.parent_task_id.is_(None),
            )
        )

        # Shared lock order:
        # Project -> main task -> subtask -> accounts by ID.
        #
        # Refresh locked objects in case the session already
        # loaded an older version of them.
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

        if (
            project.archived_at is not None
            or project.status not in {
                ProjectStatus.planned,
                ProjectStatus.active,
            }
        ):
            raise HTTPException(
                status_code=409,
                detail="Reviewer changes require a planned or active project",
            )

        parent = db.scalar(
            select(Task)
            .where(
                Task.id == task_info.parent_task_id,
                Task.project_id == project.id,
                Task.parent_task_id.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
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
                detail="The main task is unavailable for reviewer changes",
            )

        task = db.scalar(
            select(Task)
            .where(
                Task.id == task_id,
                Task.parent_task_id == parent.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if task is None:
            raise HTTPException(
                status_code=404,
                detail="Subtask not found",
            )

        if (
            task.archived_at is not None
            or task.status == TaskStatus.done
        ):
            raise HTTPException(
                status_code=409,
                detail="Archived or completed subtasks cannot change reviewer",
            )

        # Ownership comes from the latest assignment history.
        owner_id = db.scalar(
            select(TaskAssignmentHistory.new_assignee)
            .where(TaskAssignmentHistory.task_id == task.id)
            .order_by(
                TaskAssignmentHistory.sequence_number.desc()
            )
            .limit(1)
        )

        if owner_id is None:
            raise HTTPException(
                status_code=503,
                detail="Subtask assignment history is incomplete",
            )

        if owner_id == data.reviewer_id:
            raise HTTPException(
                status_code=409,
                detail="The assignee cannot review their own task",
            )

        # Lock both accounts in a consistent order so their
        # specialty and seniority cannot change during validation.
        accounts = db.scalars(
            select(User)
            .where(
                User.id.in_({
                    owner_id,
                    data.reviewer_id,
                })
            )
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        accounts_by_id = {
            account.id: account
            for account in accounts
        }

        junior = accounts_by_id.get(owner_id)
        reviewer = accounts_by_id.get(data.reviewer_id)

        if reviewer is None:
            raise HTTPException(
                status_code=404,
                detail="Reviewer not found",
            )

        if junior is None:
            raise HTTPException(
                status_code=503,
                detail="The assigned junior account was not found",
            )

        if (
            not reviewer.is_active
            or reviewer.role != UserRole.employee
            or reviewer.seniority != Seniority.senior
        ):
            raise HTTPException(
                status_code=409,
                detail="Reviewer must be an active senior employee",
            )

        # An inactive junior may still have work awaiting review.
        # Changing the reviewer must not erase or strand that work.
        if (
            junior.role != UserRole.employee
            or junior.seniority != Seniority.junior
        ):
            raise HTTPException(
                status_code=409,
                detail="The subtask assignee must be a junior employee",
            )

        if (
            junior.specialty_id is None
            or reviewer.specialty_id is None
            or junior.specialty_id != reviewer.specialty_id
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "The junior and senior reviewer must have "
                    "the same configured specialty"
                ),
            )

        membership_id = db.scalar(
            select(ProjectMembership.id)
            .where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == reviewer.id,
                ProjectMembership.left_at.is_(None),
            )
        )

        if membership_id is None:
            raise HTTPException(
                status_code=409,
                detail="Add the reviewer to this project first",
            )

        # Ownership may have changed since submission.
        # Also check the actual author of the pending submission.
        if task.status == TaskStatus.in_review:
            submitter_id = db.scalar(
                select(TaskSubmission.submitted_by)
                .where(TaskSubmission.task_id == task.id)
                .order_by(
                    TaskSubmission.attempt_number.desc()
                )
                .limit(1)
            )

            if submitter_id is None:
                raise HTTPException(
                    status_code=503,
                    detail="Task submission history is incomplete",
                )

            if submitter_id == reviewer.id:
                raise HTTPException(
                    status_code=409,
                    detail="The submitter cannot review their own submission",
                )

        previous_reviewer_id = task.reviewer_id

        # A repeated request for the same eligible reviewer
        # creates no duplicate audit event.
        if previous_reviewer_id != reviewer.id:
            task.reviewer_id = reviewer.id
            task.updated_at = datetime.now(timezone.utc)

            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="task_reviewer_changed",
                    record_type="task",
                    record_id=task.id,
                    change_summary={
                        "previous_reviewer_id": previous_reviewer_id,
                        "new_reviewer_id": reviewer.id,
                        "reason": data.reason,
                    },
                )
            )

        db.flush()

        result = TaskReviewerOut(
            task_id=task.id,
            reviewer_id=task.reviewer_id,
        )

        db.commit()

    except HTTPException:
        # Release locks and discard changes after a rejected request.
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed changing task reviewer"
        )

        raise HTTPException(
            status_code=503,
            detail="Reviewer change is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result