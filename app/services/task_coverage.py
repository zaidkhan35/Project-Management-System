import logging
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from app.schemas.task_coverage import (
    TaskCoverageCreate,
    TaskCoverageOut,
)
from app.services.calendar import (
    count_working_days,
    is_working_day,
    next_working_day,
)
from model import (
    AuditEvent,
    CoverageStatus,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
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
# COVERAGE TIMING
#
# Calculates timestamps only.
# Does not create coverage or change task ownership.
#
# Returned timestamps use UTC.
# Office dates and opening times use the configured timezone.
# ============================================================

def calculate_coverage_window(
    db: Session,
    leave: LeaveRequest,
    now: datetime | None = None,
) -> tuple[datetime, datetime]:
    if leave.status != LeaveStatus.approved:
        raise HTTPException(
            status_code=409,
            detail="Temporary coverage requires approved leave",
        )

    if leave.leave_type != LeaveType.full_day:
        raise HTTPException(
            status_code=409,
            detail="This coverage workflow applies to full-day leave",
        )

    working_days = count_working_days(
        db=db,
        start_date=leave.start_date,
        end_date=leave.end_date,
    )

    if working_days <= 2:
        raise HTTPException(
            status_code=409,
            detail=(
                "Temporary coverage through this workflow requires "
                "more than two working days of approved leave"
            ),
        )

    office_timezone = ZoneInfo(settings.app_timezone)

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must include timezone information")

    now = now.astimezone(timezone.utc)
    office_today = now.astimezone(office_timezone).date()

    if office_today > leave.end_date:
        raise HTTPException(
            status_code=409,
            detail="New coverage cannot be created after the leave has ended",
        )

    # Leave may begin on a weekend or office holiday.
    first_working_date = leave.start_date

    if not is_working_day(db, first_working_date):
        first_working_date = next_working_day(
            db=db,
            after_date=first_working_date,
        )

    if first_working_date > leave.end_date:
        raise HTTPException(
            status_code=409,
            detail="The leave contains no working day for coverage",
        )

    planned_start = datetime.combine(
        first_working_date,
        time(hour=9),
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    # Never create an ownership change dated in the past.
    starts_at = max(planned_start, now)

    return_date = next_working_day(
        db=db,
        after_date=leave.end_date,
    )

    scheduled_return_at = datetime.combine(
        return_date,
        time(hour=9),
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    if starts_at >= scheduled_return_at:
        raise HTTPException(
            status_code=409,
            detail="The coverage period has already ended",
        )

    return starts_at, scheduled_return_at


# ============================================================
# CREATE TEMPORARY COVERAGE PLAN
# Admin/Manager only.
#
# Saves a scheduled plan without changing task ownership.
# Activation will recheck eligibility before transferring work.
# ============================================================

def create_coverage_plan(
    db: Session,
    task_id: int,
    data: TaskCoverageCreate,
    current_manager: User,
) -> TaskCoverageOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active Admin/Manager can assign coverage",
        )

    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    try:
        # Read identifiers before acquiring locks.
        task_info = db.execute(
            select(
                Task.project_id,
                Task.parent_task_id,
            ).where(Task.id == task_id)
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
                select(Task.project_id).where(
                    Task.id == main_task_id,
                    Task.parent_task_id.is_(None),
                )
            )

        # Existing task mutations also lock the project first.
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
                detail="Coverage requires a planned or active project",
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
                detail="The main task is unavailable for coverage",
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
                    "cannot receive coverage"
                ),
            )

        existing_coverage_id = db.scalar(
            select(TaskCoverage.id)
            .where(
                TaskCoverage.task_id == task.id,
                TaskCoverage.status.in_(
                    [
                        CoverageStatus.scheduled,
                        CoverageStatus.active,
                    ]
                ),
            )
            .limit(1)
        )

        if existing_coverage_id is not None:
            raise HTTPException(
                status_code=409,
                detail="This task already has scheduled or active coverage",
            )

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
                detail="Task assignment history is incomplete",
            )

        if owner_id == data.replacement_id:
            raise HTTPException(
                status_code=409,
                detail="The replacement cannot be the current task owner",
            )

        is_subtask = task.parent_task_id is not None
        child_owner_ids = set()

        if not is_subtask:
            # Inspect unfinished children whose review responsibility
            # activation would transfer from the original senior.
            children = db.scalars(
                select(Task)
                .where(
                    Task.parent_task_id == task.id,
                    Task.archived_at.is_(None),
                    Task.status != TaskStatus.done,
                    Task.reviewer_id == owner_id,
                )
                .order_by(Task.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).all()

            for child in children:
                child_owner_id = db.scalar(
                    select(TaskAssignmentHistory.new_assignee)
                    .where(TaskAssignmentHistory.task_id == child.id)
                    .order_by(TaskAssignmentHistory.sequence_number.desc())
                    .limit(1)
                )
                if child_owner_id is None:
                    raise HTTPException(
                        status_code=503,
                        detail="Subtask assignment history is incomplete",
                    )
                child_owner_ids.add(child_owner_id)

        employee_ids = {owner_id, data.replacement_id} | child_owner_ids
        if is_subtask and task.reviewer_id is not None:
            employee_ids.add(task.reviewer_id)

        # Lock employees in ID order.
        # Leave services also lock the employee before the leave.
        employees = db.scalars(
            select(User)
            .where(
                User.id.in_(employee_ids)
            )
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        employees_by_id = {
            employee.id: employee
            for employee in employees
        }

        owner = employees_by_id.get(owner_id)
        replacement = employees_by_id.get(data.replacement_id)

        if owner is None or replacement is None:
            raise HTTPException(
                status_code=404,
                detail="Task owner or replacement employee not found",
            )

        required_seniority = (
            Seniority.junior
            if task.parent_task_id is not None
            else Seniority.senior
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
                        "The task owner and replacement must be "
                        f"active {required_seniority.value} employees"
                    ),
                )

        if (
            owner.specialty_id is None
            or replacement.specialty_id is None
            or replacement.specialty_id != owner.specialty_id
        ):
            raise HTTPException(
                status_code=409,
                detail="Choose a replacement with the same specialty",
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
                        "Subtask coverage requires an active senior reviewer "
                        "with the replacement junior's specialty"
                    ),
                )
            required_member_ids.add(reviewer.id)

            latest_owner = (
                select(TaskAssignmentHistory.new_assignee)
                .where(TaskAssignmentHistory.task_id == Task.id)
                .order_by(TaskAssignmentHistory.sequence_number.desc())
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
                    detail="Coverage would exceed the two-junior limit",
                )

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

        # These checks describe current eligibility, not a reservation.
        # Activation must repeat them because accounts, memberships,
        # reviewers, and assignments can change before the start date.
        member_ids = set(
            db.scalars(
                select(ProjectMembership.user_id).where(
                    ProjectMembership.project_id == project.id,
                    ProjectMembership.user_id.in_(
                        required_member_ids
                    ),
                    ProjectMembership.left_at.is_(None),
                )
            ).all()
        )

        if member_ids != required_member_ids:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The owner, replacement, and any required reviewer "
                    "must be current project members"
                ),
            )

        leave = db.scalar(
            select(LeaveRequest)
            .where(
                LeaveRequest.id == data.leave_request_id,
                LeaveRequest.user_id == owner.id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if leave is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Select a leave request belonging "
                    "to the current task owner"
                ),
            )

        starts_at, scheduled_return_at = calculate_coverage_window(
            db=db,
            leave=leave,
        )

        # Check the replacement's availability for the remaining
        # coverage dates, excluding dates already in the past.
        coverage_start_date = starts_at.astimezone(
            ZoneInfo(settings.app_timezone)
        ).date()

        replacement_leave_id = db.scalar(
            select(LeaveRequest.id)
            .where(
                LeaveRequest.user_id == replacement.id,
                LeaveRequest.status.in_(
                    [
                        LeaveStatus.pending,
                        LeaveStatus.approved,
                    ]
                ),
                LeaveRequest.start_date <= leave.end_date,
                LeaveRequest.end_date >= coverage_start_date,
            )
            .limit(1)
        )

        if replacement_leave_id is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The replacement has overlapping pending or "
                    "approved leave. Choose another employee or "
                    "resolve that request first."
                ),
            )

        coverage = TaskCoverage(
            task_id=task.id,
            leave_request_id=leave.id,
            replacement_id=replacement.id,
            assigned_by=current_manager.id,
            starts_at=starts_at,
            scheduled_return_at=scheduled_return_at,
            actual_return_at=None,
            status=CoverageStatus.scheduled,
        )

        db.add(coverage)
        db.flush()

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="task_coverage_scheduled",
                record_type="task_coverage",
                record_id=coverage.id,
                change_summary={
                    "task_id": task.id,
                    "original_owner_id": owner.id,
                    "replacement_id": replacement.id,
                    "leave_request_id": leave.id,
                    "starts_at": starts_at.isoformat(),
                    "scheduled_return_at": (
                        scheduled_return_at.isoformat()
                    ),
                },
            )
        )

        result = TaskCoverageOut.model_validate(coverage)

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating coverage plan")

        raise HTTPException(
            status_code=503,
            detail="Coverage planning is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# CANCEL SCHEDULED COVERAGE
# Admin/Manager only.
#
# Active coverage cannot be cancelled here because ownership
# may already have transferred to the replacement.
# ============================================================

def cancel_scheduled_coverage(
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
            detail="Only an active Admin/Manager can cancel coverage",
        )

    if coverage_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Coverage ID must be greater than zero",
        )

    try:
        coverage = db.scalar(
            select(TaskCoverage)
            .where(TaskCoverage.id == coverage_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if coverage is None:
            raise HTTPException(
                status_code=404,
                detail="Coverage plan not found",
            )

        if coverage.status != CoverageStatus.scheduled:
            raise HTTPException(
                status_code=409,
                detail="Only scheduled coverage can be cancelled here",
            )

        coverage.status = CoverageStatus.cancelled

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="task_coverage_cancelled",
                record_type="task_coverage",
                record_id=coverage.id,
                change_summary={
                    "task_id": coverage.task_id,
                    "replacement_id": coverage.replacement_id,
                    "before": CoverageStatus.scheduled.value,
                    "after": CoverageStatus.cancelled.value,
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

        logger.error("Database operation failed cancelling coverage")

        raise HTTPException(
            status_code=503,
            detail="Coverage cancellation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

# ============================================================
# LIST TASK COVERAGE HISTORY
# Available to active employees and managers.
#
# Follows the existing visibility of task assignment history.
# Private leave reasons are never included.
# ============================================================

def list_task_coverage(
    db: Session,
    task_id: int,
    current_user: User,
    coverage_status: CoverageStatus | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[TaskCoverageOut]:
    if (
        not current_user.is_active
        or current_user.role not in {
            UserRole.employee,
            UserRole.admin_manager,
        }
    ):
        raise HTTPException(
            status_code=403,
            detail="An active employee or manager account is required",
        )

    if task_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Task ID must be greater than zero",
        )

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1–100 and offset must be zero or greater",
        )

    try:
        existing_task_id = db.scalar(
            select(Task.id).where(Task.id == task_id)
        )

        if existing_task_id is None:
            raise HTTPException(
                status_code=404,
                detail="Task not found",
            )

        statement = select(TaskCoverage).where(
            TaskCoverage.task_id == task_id
        )

        if coverage_status is not None:
            statement = statement.where(
                TaskCoverage.status == coverage_status
            )

        statement = (
            statement
            .order_by(
                TaskCoverage.starts_at.desc(),
                TaskCoverage.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )

        coverage_records = db.scalars(statement).all()

        return [
            TaskCoverageOut.model_validate(record)
            for record in coverage_records
        ]

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed listing task coverage")

        raise HTTPException(
            status_code=503,
            detail="Coverage history is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None