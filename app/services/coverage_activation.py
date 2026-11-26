import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from app.schemas.task_coverage import TaskCoverageOut
from app.services.task_coverage import calculate_coverage_window
from model import (
    AuditEvent,
    CoverageStatus,
    LeaveRequest,
    LeaveStatus,
    Project,
    ProjectMembership,
    ProjectStatus,
    Seniority,
    Task,
    TaskAssignmentHistory,
    TaskCoverage,
    TaskStatus,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# SHARED COVERAGE ACTIVATION
#
# Used by manager-triggered and automatic activation.
#
# Lock order:
# project -> main task -> affected subtasks
# -> accounts by ID -> leave -> coverage
#
# All ownership and reviewer changes commit together.
# ============================================================

def _activate_coverage(
    db: Session,
    coverage_id: int,
    actor_id: int | None,
) -> TaskCoverageOut:
    if coverage_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Coverage ID must be greater than zero",
        )

    try:
        coverage_info = db.execute(
            select(
                TaskCoverage.task_id,
                TaskCoverage.leave_request_id,
                TaskCoverage.replacement_id,
            )
            .where(TaskCoverage.id == coverage_id)
        ).first()

        if coverage_info is None:
            raise HTTPException(
                status_code=404,
                detail="Coverage plan not found",
            )

        task_info = db.execute(
            select(
                Task.project_id,
                Task.parent_task_id,
            )
            .where(Task.id == coverage_info.task_id)
        ).first()

        if task_info is None:
            raise HTTPException(
                status_code=404,
                detail="Coverage task not found",
            )

        main_task_id = (
            task_info.parent_task_id or coverage_info.task_id
        )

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
            project.status != ProjectStatus.active
            or project.archived_at is not None
        ):
            raise HTTPException(
                status_code=409,
                detail="Coverage can only activate in an active project",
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
                detail="The main task is unavailable for coverage activation",
            )

        if coverage_info.task_id == main_task.id:
            task = main_task
        else:
            task = db.scalar(
                select(Task)
                .where(
                    Task.id == coverage_info.task_id,
                    Task.parent_task_id == main_task.id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )

        if (
            task is None
            or task.archived_at is not None
            or task.status not in editable_statuses
        ):
            raise HTTPException(
                status_code=409,
                detail="The task is unavailable for coverage activation",
            )

        original_owner_id = db.scalar(
            select(LeaveRequest.user_id)
            .where(
                LeaveRequest.id == coverage_info.leave_request_id
            )
        )

        if original_owner_id is None:
            raise HTTPException(
                status_code=409,
                detail="The coverage leave request is unavailable",
            )

        if original_owner_id == coverage_info.replacement_id:
            raise HTTPException(
                status_code=409,
                detail="The replacement cannot be the original owner",
            )

        is_subtask = task.parent_task_id is not None
        review_transfers = []
        child_owner_ids = set()

        if not is_subtask:
            # Only unfinished reviews assigned to the original senior
            # will transfer. Preserve substitute reviewers.
            review_transfers = db.scalars(
                select(Task)
                .where(
                    Task.parent_task_id == task.id,
                    Task.archived_at.is_(None),
                    Task.status != TaskStatus.done,
                    Task.reviewer_id == original_owner_id,
                )
                .order_by(Task.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).all()

            for child in review_transfers:
                child_owner_id = db.scalar(
                    select(TaskAssignmentHistory.new_assignee)
                    .where(TaskAssignmentHistory.task_id == child.id)
                    .order_by(
                        TaskAssignmentHistory.sequence_number.desc()
                    )
                    .limit(1)
                )

                if child_owner_id is None:
                    raise HTTPException(
                        status_code=503,
                        detail="Subtask assignment history is incomplete",
                    )

                child_owner_ids.add(child_owner_id)

        employee_ids = {
            original_owner_id,
            coverage_info.replacement_id,
        } | child_owner_ids

        if is_subtask and task.reviewer_id is not None:
            employee_ids.add(task.reviewer_id)

        employees = db.scalars(
            select(User)
            .where(User.id.in_(employee_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        employees_by_id = {
            employee.id: employee
            for employee in employees
        }

        owner = employees_by_id.get(original_owner_id)
        replacement = employees_by_id.get(
            coverage_info.replacement_id
        )

        if owner is None or replacement is None:
            raise HTTPException(
                status_code=409,
                detail="The original owner or replacement is unavailable",
            )

        leave = db.scalar(
            select(LeaveRequest)
            .where(
                LeaveRequest.id == coverage_info.leave_request_id,
                LeaveRequest.user_id == owner.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        coverage = db.scalar(
            select(TaskCoverage)
            .where(TaskCoverage.id == coverage_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if coverage is None or leave is None:
            raise HTTPException(
                status_code=409,
                detail="Coverage or its leave request is unavailable",
            )

        # Recheck identifiers after acquiring the locks.
        if (
            coverage.task_id != task.id
            or coverage.leave_request_id != leave.id
            or coverage.replacement_id != replacement.id
        ):
            raise HTTPException(
                status_code=409,
                detail="The coverage plan changed. Reload and retry.",
            )

        if coverage.status != CoverageStatus.scheduled:
            raise HTTPException(
                status_code=409,
                detail="Only scheduled coverage can be activated",
            )

        now = datetime.now(timezone.utc)

        if now < coverage.starts_at:
            raise HTTPException(
                status_code=409,
                detail="The scheduled coverage start time has not arrived",
            )

        if now >= coverage.scheduled_return_at:
            raise HTTPException(
                status_code=409,
                detail="The scheduled coverage period has already ended",
            )

        # Recheck approved leave, duration, and office calendar.
        _, expected_return_at = calculate_coverage_window(
            db=db,
            leave=leave,
            now=now,
        )

        if expected_return_at != coverage.scheduled_return_at:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The leave or office calendar changed. "
                    "Cancel this scheduled plan and create an updated one."
                ),
            )

        required_seniority = (
            Seniority.junior if is_subtask else Seniority.senior
        )

        for employee in (owner, replacement):
            if (
                not employee.is_active
                or employee.role != UserRole.employee
                or employee.seniority != required_seniority
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "The owner and replacement must be "
                        f"active {required_seniority.value} employees"
                    ),
                )

        if (
            owner.specialty_id is None
            or replacement.specialty_id is None
            or owner.specialty_id != replacement.specialty_id
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "The owner and replacement must have "
                    "the same configured specialty"
                ),
            )

        required_member_ids = {owner.id, replacement.id}

        if is_subtask:
            reviewer = employees_by_id.get(task.reviewer_id)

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
                        "Subtask coverage requires an active senior "
                        "reviewer with the replacement junior's specialty"
                    ),
                )

            required_member_ids.add(reviewer.id)

        else:
            for child_owner_id in child_owner_ids:
                junior = employees_by_id.get(child_owner_id)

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

        member_ids = set(
            db.scalars(
                select(ProjectMembership.user_id)
                .where(
                    ProjectMembership.project_id == project.id,
                    ProjectMembership.user_id.in_(required_member_ids),
                    ProjectMembership.left_at.is_(None),
                )
            ).all()
        )

        if member_ids != required_member_ids:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The owner, replacement, and any required reviewer "
                    "must remain current project members"
                ),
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

        if previous_assignment.new_assignee != owner.id:
            raise HTTPException(
                status_code=409,
                detail="The task no longer belongs to the employee taking leave",
            )

        other_active_id = db.scalar(
            select(TaskCoverage.id)
            .where(
                TaskCoverage.task_id == task.id,
                TaskCoverage.id != coverage.id,
                TaskCoverage.status == CoverageStatus.active,
            )
            .limit(1)
        )

        if other_active_id is not None:
            raise HTTPException(
                status_code=409,
                detail="Another coverage plan is already active for this task",
            )

        office_today = now.astimezone(
            ZoneInfo(settings.app_timezone)
        ).date()

        replacement_leave_id = db.scalar(
            select(LeaveRequest.id)
            .where(
                LeaveRequest.user_id == replacement.id,
                LeaveRequest.status.in_([
                    LeaveStatus.pending,
                    LeaveStatus.approved,
                ]),
                LeaveRequest.start_date <= leave.end_date,
                LeaveRequest.end_date >= office_today,
            )
            .limit(1)
        )

        if replacement_leave_id is not None:
            raise HTTPException(
                status_code=409,
                detail="The replacement now has overlapping leave",
            )

        # Recheck the two-junior limit at activation time.
        if is_subtask:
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

            if len(other_owner_ids | {replacement.id}) > 2:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "This replacement would exceed the "
                        "two-junior limit for the main task"
                    ),
                )

        assignment = TaskAssignmentHistory(
            task_id=task.id,
            sequence_number=previous_assignment.sequence_number + 1,
            new_assignee=replacement.id,
            changed_by=actor_id,
            reason=f"Temporary coverage activated: {coverage.id}",
            changed_at=now,
        )

        db.add(assignment)

        transferred_review_ids = []

        # Change only the locked and validated subtasks.
        for child in review_transfers:
            child.reviewer_id = replacement.id
            child.updated_at = now
            transferred_review_ids.append(child.id)

        task.updated_at = now
        coverage.status = CoverageStatus.active

        db.add(
            AuditEvent(
                actor_id=actor_id,
                action="task_coverage_activated",
                record_type="task_coverage",
                record_id=coverage.id,
                change_summary={
                    "task_id": task.id,
                    "original_owner_id": owner.id,
                    "replacement_id": replacement.id,
                    "assignment_sequence": assignment.sequence_number,
                    "activated_at": now.isoformat(),
                    "transferred_review_task_ids": transferred_review_ids,
                },
            )
        )

        db.flush()

        result = TaskCoverageOut.model_validate(coverage)

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed activating coverage")

        raise HTTPException(
            status_code=503,
            detail="Coverage activation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# MANAGER-TRIGGERED ACTIVATION
# ============================================================

def activate_coverage(
    db: Session,
    coverage_id: int,
    current_manager: User,
) -> TaskCoverageOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active Admin/Manager can activate coverage",
        )

    return _activate_coverage(
        db=db,
        coverage_id=coverage_id,
        actor_id=current_manager.id,
    )


# ============================================================
# AUTOMATIC ACTIVATION
# Internal worker use only. Do not expose as a public endpoint.
# ============================================================

def activate_coverage_automatically(
    db: Session,
    coverage_id: int,
) -> TaskCoverageOut:
    return _activate_coverage(
        db=db,
        coverage_id=coverage_id,
        actor_id=None,
    )