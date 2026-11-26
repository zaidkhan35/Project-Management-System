import logging
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from app.schemas.task_coverage import TaskCoverageOut
from app.services.calendar import next_working_day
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
    TaskSubmission,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# READ REVIEW TASK IDS FROM COVERAGE HISTORY
# Reject malformed history instead of guessing what to restore.
# ============================================================

def _get_transferred_review_ids(event: AuditEvent) -> set[int]:
    summary = event.change_summary

    if not isinstance(summary, dict):
        raise HTTPException(
            status_code=409,
            detail="Coverage review history is invalid",
        )

    task_ids = summary.get("transferred_review_task_ids", [])

    if not isinstance(task_ids, list) or any(
        type(task_id) is not int or task_id < 1
        for task_id in task_ids
    ):
        raise HTTPException(
            status_code=409,
            detail="Coverage review task references are invalid",
        )

    return set(task_ids)


# ============================================================
# SHARED COVERAGE RETURN
#
# Lock order:
# project -> main task -> affected subtasks
# -> accounts by ID -> leave -> coverage
#
# Completed work keeps its owner and credit.
# Unfinished work returns only after eligibility checks pass.
# ============================================================

def _return_coverage(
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
        info = db.execute(
            select(
                TaskCoverage.task_id,
                TaskCoverage.leave_request_id,
                TaskCoverage.replacement_id,
                LeaveRequest.user_id,
                Task.project_id,
                Task.parent_task_id,
            )
            .join(
                LeaveRequest,
                LeaveRequest.id == TaskCoverage.leave_request_id,
            )
            .join(
                Task,
                Task.id == TaskCoverage.task_id,
            )
            .where(TaskCoverage.id == coverage_id)
        ).first()

        if info is None:
            raise HTTPException(
                status_code=404,
                detail="Coverage plan not found",
            )

        main_task_id = info.parent_task_id or info.task_id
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
                detail="Coverage project is unavailable",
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
                detail="Coverage task hierarchy is invalid",
            )

        if info.task_id == main_task.id:
            task = main_task
        else:
            task = db.scalar(
                select(Task)
                .where(
                    Task.id == info.task_id,
                    Task.parent_task_id == main_task.id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )

        if task is None:
            raise HTTPException(
                status_code=409,
                detail="Coverage task is unavailable",
            )

        is_subtask = task.parent_task_id is not None
        unfinished = task.status != TaskStatus.done

        review_tasks = []
        child_owner_ids = {}

        # Lock children before accounts, matching activation.
        # Audit history below decides which reviews actually return.
        if unfinished and not is_subtask:
            review_tasks = db.scalars(
                select(Task)
                .where(
                    Task.parent_task_id == task.id,
                    Task.archived_at.is_(None),
                    Task.status != TaskStatus.done,
                )
                .order_by(Task.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).all()

            for child in review_tasks:
                child_owner_ids[child.id] = db.scalar(
                    select(TaskAssignmentHistory.new_assignee)
                    .where(TaskAssignmentHistory.task_id == child.id)
                    .order_by(
                        TaskAssignmentHistory.sequence_number.desc()
                    )
                    .limit(1)
                )

        employee_ids = {info.user_id, info.replacement_id}

        employee_ids.update(
            owner_id
            for owner_id in child_owner_ids.values()
            if owner_id is not None
        )

        if unfinished and is_subtask and task.reviewer_id is not None:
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

        owner = employees_by_id.get(info.user_id)
        replacement = employees_by_id.get(info.replacement_id)

        leave = db.scalar(
            select(LeaveRequest)
            .where(
                LeaveRequest.id == info.leave_request_id,
                LeaveRequest.user_id == info.user_id,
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

        if leave is None or coverage is None:
            raise HTTPException(
                status_code=409,
                detail="Coverage or its leave request is unavailable",
            )

        if (
            coverage.task_id != task.id
            or coverage.leave_request_id != leave.id
            or coverage.replacement_id != info.replacement_id
        ):
            raise HTTPException(
                status_code=409,
                detail="The coverage plan changed. Reload and retry.",
            )

        if coverage.status != CoverageStatus.active:
            raise HTTPException(
                status_code=409,
                detail="Only active coverage can be returned",
            )

        if leave.status != LeaveStatus.approved:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The approved leave has changed status. "
                    "This requires the leave-cancellation workflow."
                ),
            )

        now = datetime.now(timezone.utc)
        office_timezone = ZoneInfo(settings.app_timezone)

        return_date = next_working_day(
            db=db,
            after_date=leave.end_date,
        )

        calendar_return_at = datetime.combine(
            return_date,
            time(hour=9),
            tzinfo=office_timezone,
        ).astimezone(timezone.utc)

        # Extended leave or a new holiday must not cause early return.
        effective_return_at = max(
            coverage.scheduled_return_at,
            calendar_return_at,
        )

        if now < effective_return_at:
            raise HTTPException(
                status_code=409,
                detail="The coverage return time has not arrived",
            )

        previous_assignment = db.scalar(
            select(TaskAssignmentHistory)
            .where(TaskAssignmentHistory.task_id == task.id)
            .order_by(TaskAssignmentHistory.sequence_number.desc())
            .limit(1)
        )

        if previous_assignment is None:
            raise HTTPException(
                status_code=503,
                detail="Task assignment history is incomplete",
            )

        if previous_assignment.new_assignee != coverage.replacement_id:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The task no longer belongs to the replacement. "
                    "Resolve the ownership conflict before returning coverage."
                ),
            )

        restored_review_ids = []
        skipped_review_ids = []
        assignment_sequence = None

        if not unfinished:
            # Keep completed work credited to the replacement.
            coverage.status = CoverageStatus.completed

        else:
            if (
                project.status != ProjectStatus.active
                or project.archived_at is not None
                or main_task.archived_at is not None
                or task.archived_at is not None
                or main_task.status == TaskStatus.done
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Unfinished coverage requires an active project and task",
                )

            required_seniority = (
                Seniority.junior if is_subtask else Seniority.senior
            )

            if (
                owner is None
                or not owner.is_active
                or owner.role != UserRole.employee
                or owner.seniority != required_seniority
            ):
                raise HTTPException(
                    status_code=409,
                    detail="The original owner is not eligible to resume this task",
                )

            # The outgoing replacement may be inactive.
            # Their inactivity must not prevent an eligible owner returning.
            if (
                replacement is None
                or owner.specialty_id is None
                or replacement.specialty_id is None
                or owner.specialty_id != replacement.specialty_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "The original owner and replacement must have "
                        "the same configured specialty before return"
                    ),
                )

            required_member_ids = {owner.id}

            if is_subtask:
                reviewer = employees_by_id.get(task.reviewer_id)

                if (
                    reviewer is None
                    or not reviewer.is_active
                    or reviewer.role != UserRole.employee
                    or reviewer.seniority != Seniority.senior
                    or reviewer.specialty_id != owner.specialty_id
                ):
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "The returning junior requires an active senior "
                            "reviewer with the same specialty"
                        ),
                    )

                required_member_ids.add(reviewer.id)

                # Preserve the self-review restriction even when
                # the pending submission has a different author.
                if task.status == TaskStatus.in_review:
                    submitter_id = db.scalar(
                        select(TaskSubmission.submitted_by)
                        .where(TaskSubmission.task_id == task.id)
                        .order_by(TaskSubmission.attempt_number.desc())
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
                            detail="The reviewer cannot review their own submission",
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
                        "The original owner and any required reviewer "
                        "must be current project members"
                    ),
                )

            office_today = now.astimezone(office_timezone).date()

            other_leave_id = db.scalar(
                select(LeaveRequest.id)
                .where(
                    LeaveRequest.user_id == owner.id,
                    LeaveRequest.id != leave.id,
                    LeaveRequest.status == LeaveStatus.approved,
                    LeaveRequest.start_date <= office_today,
                    LeaveRequest.end_date >= office_today,
                )
                .limit(1)
            )

            if other_leave_id is not None:
                raise HTTPException(
                    status_code=409,
                    detail="The original owner is currently on another approved leave",
                )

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

                if len(other_owner_ids | {owner.id}) > 2:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Returning this task would exceed the "
                            "two-junior limit. Resolve the assignments first."
                        ),
                    )

            else:
                activation = db.scalar(
                    select(AuditEvent)
                    .where(
                        AuditEvent.record_type == "task_coverage",
                        AuditEvent.record_id == coverage.id,
                        AuditEvent.action == "task_coverage_activated",
                    )
                    .order_by(
                        AuditEvent.created_at.desc(),
                        AuditEvent.id.desc(),
                    )
                    .limit(1)
                )

                if activation is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Coverage activation history is missing",
                    )

                transferred_ids = _get_transferred_review_ids(activation)

                replacement_events = db.scalars(
                    select(AuditEvent)
                    .where(
                        AuditEvent.record_type == "task_coverage",
                        AuditEvent.record_id == coverage.id,
                        AuditEvent.action == "task_coverage_replacement_changed",
                        AuditEvent.id > activation.id,
                    )
                    .order_by(AuditEvent.id)
                ).all()

                for event in replacement_events:
                    transferred_ids.update(
                        _get_transferred_review_ids(event)
                    )

                for review_task in review_tasks:
                    if review_task.id not in transferred_ids:
                        continue

                    # Preserve deliberate reviewer changes made
                    # after activation, even if the selected reviewer
                    # happens to be the replacement again.
                    manual_change_id = db.scalar(
                        select(AuditEvent.id)
                        .where(
                            AuditEvent.record_type == "task",
                            AuditEvent.record_id == review_task.id,
                            AuditEvent.action == "task_reviewer_changed",
                            AuditEvent.created_at >= activation.created_at,
                        )
                        .limit(1)
                    )

                    if (
                        manual_change_id is not None
                        or review_task.reviewer_id != coverage.replacement_id
                    ):
                        skipped_review_ids.append(review_task.id)
                        continue

                    junior_id = child_owner_ids.get(review_task.id)

                    if junior_id is None:
                        raise HTTPException(
                            status_code=503,
                            detail="Subtask assignment history is incomplete",
                        )

                    junior = employees_by_id.get(junior_id)

                    if (
                        junior is None
                        or junior.role != UserRole.employee
                        or junior.seniority != Seniority.junior
                        or junior.specialty_id != owner.specialty_id
                    ):
                        raise HTTPException(
                            status_code=409,
                            detail=(
                                "The returning senior must have the same "
                                "specialty as every junior whose review is restored"
                            ),
                        )

                    if review_task.status == TaskStatus.in_review:
                        submitter_id = db.scalar(
                            select(TaskSubmission.submitted_by)
                            .where(
                                TaskSubmission.task_id == review_task.id
                            )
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

                        if submitter_id == owner.id:
                            raise HTTPException(
                                status_code=409,
                                detail=(
                                    "The returning senior cannot review "
                                    "their own submission"
                                ),
                            )

                    review_task.reviewer_id = owner.id
                    review_task.updated_at = now
                    restored_review_ids.append(review_task.id)

            assignment_sequence = (
                previous_assignment.sequence_number + 1
            )

            db.add(
                TaskAssignmentHistory(
                    task_id=task.id,
                    sequence_number=assignment_sequence,
                    new_assignee=owner.id,
                    changed_by=actor_id,
                    reason=f"Temporary coverage returned: {coverage.id}",
                    changed_at=now,
                )
            )

            task.updated_at = now
            coverage.status = CoverageStatus.returned

        coverage.actual_return_at = now

        db.add(
            AuditEvent(
                actor_id=actor_id,
                action="task_coverage_closed",
                record_type="task_coverage",
                record_id=coverage.id,
                change_summary={
                    "task_id": task.id,
                    "original_owner_id": leave.user_id,
                    "replacement_id": coverage.replacement_id,
                    "status": coverage.status.value,
                    "closed_at": now.isoformat(),
                    "assignment_sequence": assignment_sequence,
                    "restored_review_task_ids": restored_review_ids,
                    "skipped_review_task_ids": skipped_review_ids,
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

        logger.error("Database operation failed returning coverage")

        raise HTTPException(
            status_code=503,
            detail="Coverage return is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# MANAGER-TRIGGERED RETURN
# ============================================================

def return_coverage(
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
            detail="Only an active Admin/Manager can return coverage",
        )

    return _return_coverage(
        db=db,
        coverage_id=coverage_id,
        actor_id=current_manager.id,
    )


# ============================================================
# AUTOMATIC RETURN
# Internal worker use only. Do not expose as a public endpoint.
# ============================================================

def return_coverage_automatically(
    db: Session,
    coverage_id: int,
) -> TaskCoverageOut:
    return _return_coverage(
        db=db,
        coverage_id=coverage_id,
        actor_id=None,
    )