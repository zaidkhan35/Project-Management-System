import logging
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from app.schemas.task_coverage import (
    TaskCoverageOut,
    TaskCoverageReplacementChange,
)
from app.services.calendar import next_working_day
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
    TaskSubmission,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# BUSINESS-RULE CONFLICT
# ============================================================

def _conflict(message: str) -> None:
    raise HTTPException(
        status_code=409,
        detail=message,
    )


# ============================================================
# CHANGE AN ACTIVE COVERAGE REPLACEMENT
#
# Preserves original owner, leave linkage, previous assignments,
# coverage dates, and the original plan creator.
#
# Lock order:
# project -> main task -> affected subtasks
# -> accounts by ID -> leave -> coverage
# ============================================================

def change_coverage_replacement(
    db: Session,
    coverage_id: int,
    data: TaskCoverageReplacementChange,
    current_manager: User,
) -> TaskCoverageOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active Admin/Manager can change coverage",
        )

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
            .select_from(TaskCoverage)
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
                detail="Coverage not found",
            )

        if data.replacement_id in {
            info.user_id,
            info.replacement_id,
        }:
            _conflict(
                "Choose someone other than the original owner "
                "or current replacement"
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

        if (
            project is None
            or project.status != ProjectStatus.active
            or project.archived_at is not None
        ):
            _conflict("Coverage requires an active project")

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
            _conflict(
                "The main task must be unarchived "
                "and not submitted or completed"
            )

        task = main_task

        if info.parent_task_id is not None:
            task = db.scalar(
                select(Task)
                .where(
                    Task.id == info.task_id,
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
            _conflict(
                "The task must be unarchived "
                "and not submitted or completed"
            )

        is_subtask = task.parent_task_id is not None
        review_tasks = []
        child_owner_ids = {}

        # Lock affected children before locking employee accounts.
        if not is_subtask:
            review_tasks = db.scalars(
                select(Task)
                .where(
                    Task.parent_task_id == task.id,
                    Task.archived_at.is_(None),
                    Task.status != TaskStatus.done,
                    Task.reviewer_id == info.replacement_id,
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

        user_ids = {
            info.user_id,
            info.replacement_id,
            data.replacement_id,
        }

        user_ids.update(
            owner_id
            for owner_id in child_owner_ids.values()
            if owner_id is not None
        )

        if is_subtask and task.reviewer_id is not None:
            user_ids.add(task.reviewer_id)

        users = db.scalars(
            select(User)
            .where(User.id.in_(user_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users_by_id = {
            user.id: user
            for user in users
        }

        owner = users_by_id.get(info.user_id)
        replacement = users_by_id.get(data.replacement_id)

        required_seniority = (
            Seniority.junior if is_subtask else Seniority.senior
        )

        if owner is None:
            _conflict("The original owner is unavailable")

        # The outgoing replacement may be inactive.
        # That must not prevent transferring their remaining work.
        if (
            replacement is None
            or not replacement.is_active
            or replacement.role != UserRole.employee
            or replacement.seniority != required_seniority
            or owner.specialty_id is None
            or replacement.specialty_id is None
            or replacement.specialty_id != owner.specialty_id
        ):
            _conflict(
                "Choose an active employee with the required "
                "seniority and original owner's configured specialty"
            )

        required_member_ids = {replacement.id}

        if is_subtask:
            reviewer = users_by_id.get(task.reviewer_id)

            if (
                reviewer is None
                or not reviewer.is_active
                or reviewer.role != UserRole.employee
                or reviewer.seniority != Seniority.senior
                or reviewer.specialty_id != replacement.specialty_id
            ):
                _conflict(
                    "The subtask requires an active senior reviewer "
                    "with the new replacement junior's specialty"
                )

            required_member_ids.add(reviewer.id)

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
            _conflict("Coverage or its leave request is unavailable")

        if (
            coverage.task_id != task.id
            or coverage.leave_request_id != leave.id
            or coverage.replacement_id != info.replacement_id
        ):
            _conflict(
                "Coverage changed while processing. Reload and retry."
            )

        if coverage.status != CoverageStatus.active:
            _conflict(
                "Only active coverage can change replacement here"
            )

        if (
            leave.status != LeaveStatus.approved
            or leave.leave_type != LeaveType.full_day
        ):
            _conflict("Coverage requires approved full-day leave")

        now = datetime.now(timezone.utc)
        office_timezone = ZoneInfo(settings.app_timezone)
        office_today = now.astimezone(office_timezone).date()

        return_date = next_working_day(
            db=db,
            after_date=leave.end_date,
        )

        calendar_return_at = datetime.combine(
            return_date,
            time(hour=9),
            tzinfo=office_timezone,
        ).astimezone(timezone.utc)

        effective_return_at = max(
            coverage.scheduled_return_at,
            calendar_return_at,
        )

        if (
            now < coverage.starts_at
            or now >= effective_return_at
            or office_today > leave.end_date
        ):
            _conflict(
                "Replacement changes require an ongoing "
                "coverage leave period"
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
            _conflict(
                "The new replacement and any required reviewer "
                "must be current project members"
            )

        conflicting_leave_id = db.scalar(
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

        if conflicting_leave_id is not None:
            _conflict(
                "The new replacement has overlapping "
                "pending or approved leave"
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

        if previous_assignment.new_assignee != coverage.replacement_id:
            _conflict(
                "The task no longer belongs to the current replacement"
            )

        transferred_review_ids = []
        skipped_review_ids = []

        # ----------------------------------------------------
        # JUNIOR REPLACEMENT
        # ----------------------------------------------------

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
                _conflict(
                    "This change would exceed the two-junior limit"
                )

        # ----------------------------------------------------
        # SENIOR REPLACEMENT
        # ----------------------------------------------------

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
                _conflict("Coverage activation history is missing")

            for review_task in review_tasks:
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

                if manual_change_id is not None:
                    skipped_review_ids.append(review_task.id)
                    continue

                junior_id = child_owner_ids.get(review_task.id)

                if junior_id is None:
                    raise HTTPException(
                        status_code=503,
                        detail="Subtask assignment history is incomplete",
                    )

                junior = users_by_id.get(junior_id)

                if (
                    junior is None
                    or junior.role != UserRole.employee
                    or junior.seniority != Seniority.junior
                    or junior.specialty_id != replacement.specialty_id
                ):
                    _conflict(
                        "The replacement senior must have the same "
                        "specialty as every junior whose review transfers"
                    )

                # A pending submission may have a different author
                # from the current owner. Prevent self-review.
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

                    if submitter_id == replacement.id:
                        _conflict(
                            "The replacement senior cannot review "
                            "their own submission"
                        )

                review_task.reviewer_id = replacement.id
                review_task.updated_at = now
                transferred_review_ids.append(review_task.id)

        # ----------------------------------------------------
        # SAVE ALL CHANGES TOGETHER
        # ----------------------------------------------------

        old_replacement_id = coverage.replacement_id
        assignment_sequence = previous_assignment.sequence_number + 1

        db.add(
            TaskAssignmentHistory(
                task_id=task.id,
                sequence_number=assignment_sequence,
                new_assignee=replacement.id,
                changed_by=current_manager.id,
                reason=(
                    "Temporary coverage replacement changed: "
                    f"{coverage.id}"
                ),
                changed_at=now,
            )
        )

        coverage.replacement_id = replacement.id
        task.updated_at = now

        # assigned_by remains the original plan creator.
        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="task_coverage_replacement_changed",
                record_type="task_coverage",
                record_id=coverage.id,
                change_summary={
                    "task_id": task.id,
                    "original_owner_id": leave.user_id,
                    "old_replacement_id": old_replacement_id,
                    "new_replacement_id": replacement.id,
                    "assignment_sequence": assignment_sequence,
                    "changed_at": now.isoformat(),
                    "transferred_review_task_ids": transferred_review_ids,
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

        logger.error(
            "Database operation failed changing coverage replacement"
        )

        raise HTTPException(
            status_code=503,
            detail="Coverage replacement is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None