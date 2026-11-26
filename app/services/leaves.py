import logging
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings

from app.schemas.leaves import (
    LeaveCreate,
    LeaveDecision,
    LeaveEmailCreate,
    LeaveExtensionRequest,
    LeavePrivateOut,
    LeavePublicOut,
)

from app.services.calendar import (
    count_working_days,
    next_working_day,
)

from model import (
    AuditEvent,
    CoverageStatus,
    LeaveRequest,
    LeaveSource,
    LeaveStatus,
    LeaveType,
    TaskCoverage,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# EMPLOYEE SUBMITS THEIR OWN REQUEST
# The employee ID comes from the authenticated account.
# ============================================================

def create_leave_request(
    db: Session,
    data: LeaveCreate,
    current_user: User,
) -> LeavePrivateOut:
    if (
        not current_user.is_active
        or current_user.role != UserRole.employee
    ):
        raise HTTPException(
            status_code=403,
            detail="Only active employees can request their own leave",
        )

    return _save_leave_request(
        db=db,
        data=data,
        employee_id=current_user.id,
        actor_id=current_user.id,
        source=LeaveSource.system,
    )


# ============================================================
# MANAGER RECORDS AN EMAILED REQUEST
# Recording the request does not approve it.
# ============================================================

def create_email_leave_request(
    db: Session,
    data: LeaveEmailCreate,
    current_manager: User,
) -> LeavePrivateOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active Admin/Manager can record emailed leave",
        )

    return _save_leave_request(
        db=db,
        data=data,
        employee_id=data.user_id,
        actor_id=current_manager.id,
        source=LeaveSource.email,
    )


# ============================================================
# SHARED REQUEST CREATION
#
# Checks employee eligibility, working days, and overlaps.
# Saves the request and audit event in one transaction.
# ============================================================

def _save_leave_request(
    db: Session,
    data: LeaveCreate,
    employee_id: int,
    actor_id: int,
    source: LeaveSource,
) -> LeavePrivateOut:
    try:
        # All leave-date changes use this employee lock.
        employee = db.scalar(
            select(User)
            .where(User.id == employee_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if employee is None:
            raise HTTPException(
                status_code=404,
                detail="Employee not found",
            )

        if (
            not employee.is_active
            or employee.role != UserRole.employee
        ):
            raise HTTPException(
                status_code=409,
                detail="Leave can only be requested for an active employee",
            )

        working_days = count_working_days(
            db=db,
            start_date=data.start_date,
            end_date=data.end_date,
        )

        if working_days == 0:
            raise HTTPException(
                status_code=422,
                detail=(
                    "This date range contains only weekends "
                    "or office holidays. No leave request is needed."
                ),
            )

        # Inclusive overlap:
        # existing.start <= new.end AND existing.end >= new.start.
        overlapping_id = db.scalar(
            select(LeaveRequest.id)
            .where(
                LeaveRequest.user_id == employee.id,
                LeaveRequest.status.in_(
                    [
                        LeaveStatus.pending,
                        LeaveStatus.approved,
                    ]
                ),
                LeaveRequest.start_date <= data.end_date,
                LeaveRequest.end_date >= data.start_date,
            )
            .limit(1)
        )

        if overlapping_id is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This employee already has a pending or approved "
                    "leave request overlapping these dates"
                ),
            )

        leave = LeaveRequest(
            user_id=employee.id,
            start_date=data.start_date,
            end_date=data.end_date,
            leave_type=data.leave_type,
            reason=data.reason,
            source=source,
            status=LeaveStatus.pending,
            decided_by=None,
            decided_at=None,
        )

        db.add(leave)
        db.flush()

        # Never copy the private reason into general audit history.
        db.add(
            AuditEvent(
                actor_id=actor_id,
                action="leave_requested",
                record_type="leave_request",
                record_id=leave.id,
                change_summary={
                    "user_id": employee.id,
                    "start_date": leave.start_date.isoformat(),
                    "end_date": leave.end_date.isoformat(),
                    "leave_type": leave.leave_type.value,
                    "source": leave.source.value,
                    "status": leave.status.value,
                },
            )
        )

        result = LeavePrivateOut.model_validate(leave)
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed creating leave request")

        raise HTTPException(
            status_code=503,
            detail="Leave request creation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# LIST PRIVATE LEAVE REQUESTS
#
# Employee: their own requests only.
# Manager: all requests, optionally filtered by employee.
# ============================================================

def list_leave_requests(
    db: Session,
    current_user: User,
    user_id: int | None = None,
    leave_status: LeaveStatus | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[LeavePrivateOut]:
    if not current_user.is_active:
        raise HTTPException(
            status_code=403,
            detail="Your account is inactive",
        )

    if user_id is not None and user_id < 1:
        raise HTTPException(
            status_code=422,
            detail="User ID must be greater than zero",
        )

    if (
        start_date is not None
        and end_date is not None
        and end_date < start_date
    ):
        raise HTTPException(
            status_code=422,
            detail="End date cannot be before start date",
        )

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1–100 and offset must be zero or greater",
        )

    if current_user.role == UserRole.admin_manager:
        target_user_id = user_id

    elif current_user.role == UserRole.employee:
        if user_id is not None and user_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="You can only view your own private leave requests",
            )

        target_user_id = current_user.id

    else:
        raise HTTPException(
            status_code=403,
            detail="Your account cannot access leave requests",
        )

    try:
        statement = select(LeaveRequest)

        if target_user_id is not None:
            statement = statement.where(
                LeaveRequest.user_id == target_user_id
            )

        if leave_status is not None:
            statement = statement.where(
                LeaveRequest.status == leave_status
            )

        # Include requests overlapping the selected date range.
        if start_date is not None:
            statement = statement.where(
                LeaveRequest.end_date >= start_date
            )

        if end_date is not None:
            statement = statement.where(
                LeaveRequest.start_date <= end_date
            )

        statement = (
            statement
            .order_by(
                LeaveRequest.created_at.desc(),
                LeaveRequest.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )

        requests = db.scalars(statement).all()

        return [
            LeavePrivateOut.model_validate(request)
            for request in requests
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed listing leave requests")

        raise HTTPException(
            status_code=503,
            detail="Leave requests are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# COLLEAGUE-VISIBLE LEAVE LIST
#
# Lists approved leave on one selected working day.
# Private reasons are not selected from the database.
# ============================================================

def list_approved_leaves_on_date(
    db: Session,
    current_user: User,
    on_date: date,
    limit: int = 20,
    offset: int = 0,
) -> list[LeavePublicOut]:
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

    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Limit must be 1–100 and offset must be zero or greater",
        )

    try:
        working_days = count_working_days(
            db=db,
            start_date=on_date,
            end_date=on_date,
        )

        # The office is closed, so nobody is shown as absent.
        if working_days == 0:
            return []

        statement = (
            select(
                LeaveRequest.user_id,
                LeaveRequest.start_date,
                LeaveRequest.end_date,
                LeaveRequest.leave_type,
            )
            .where(
                LeaveRequest.status == LeaveStatus.approved,
                LeaveRequest.start_date <= on_date,
                LeaveRequest.end_date >= on_date,
            )
            .order_by(
                LeaveRequest.user_id,
                LeaveRequest.id,
            )
            .offset(offset)
            .limit(limit)
        )

        rows = db.execute(statement).mappings().all()

        return [
            LeavePublicOut.model_validate(row)
            for row in rows
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed listing approved leave")

        raise HTTPException(
            status_code=503,
            detail="Approved leave information is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# APPROVE OR REJECT LEAVE
#
# Admin/Manager only.
# Lock order: employee, then leave request.
# ============================================================

def decide_leave_request(
    db: Session,
    leave_id: int,
    data: LeaveDecision,
    current_manager: User,
) -> LeavePrivateOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active Admin/Manager can decide leave requests",
        )

    if leave_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Leave ID must be greater than zero",
        )

    try:
        employee_id = db.scalar(
            select(LeaveRequest.user_id).where(
                LeaveRequest.id == leave_id
            )
        )

        if employee_id is None:
            raise HTTPException(
                status_code=404,
                detail="Leave request not found",
            )

        employee = db.scalar(
            select(User)
            .where(User.id == employee_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if employee is None:
            raise HTTPException(
                status_code=409,
                detail="The employee linked to this request is unavailable",
            )

        leave = db.scalar(
            select(LeaveRequest)
            .where(
                LeaveRequest.id == leave_id,
                LeaveRequest.user_id == employee_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if leave is None:
            raise HTTPException(
                status_code=404,
                detail="Leave request not found",
            )

        if leave.status != LeaveStatus.pending:
            raise HTTPException(
                status_code=409,
                detail="Only pending leave requests can be approved or rejected",
            )

        if data.status == LeaveStatus.approved:
            if (
                not employee.is_active
                or employee.role != UserRole.employee
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Leave can only be approved for an active employee",
                )

            # Holidays may have changed since submission.
            working_days = count_working_days(
                db=db,
                start_date=leave.start_date,
                end_date=leave.end_date,
            )

            if working_days == 0:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "These dates now contain only weekends or "
                        "office holidays. Reject this request because "
                        "leave is not required."
                    ),
                )

            overlapping_id = db.scalar(
                select(LeaveRequest.id)
                .where(
                    LeaveRequest.user_id == employee.id,
                    LeaveRequest.id != leave.id,
                    LeaveRequest.status.in_(
                        [
                            LeaveStatus.pending,
                            LeaveStatus.approved,
                        ]
                    ),
                    LeaveRequest.start_date <= leave.end_date,
                    LeaveRequest.end_date >= leave.start_date,
                )
                .limit(1)
            )

            if overlapping_id is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Another pending or approved leave request "
                        "overlaps these dates. Resolve that overlap first."
                    ),
                )

        previous_status = leave.status

        leave.status = data.status
        leave.decided_by = current_manager.id
        leave.decided_at = datetime.now(timezone.utc)

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action=(
                    "leave_approved"
                    if data.status == LeaveStatus.approved
                    else "leave_rejected"
                ),
                record_type="leave_request",
                record_id=leave.id,
                change_summary={
                    "user_id": leave.user_id,
                    "before": previous_status.value,
                    "after": leave.status.value,
                    "decided_at": leave.decided_at.isoformat(),
                },
            )
        )

        db.flush()

        result = LeavePrivateOut.model_validate(leave)
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed deciding leave request")

        raise HTTPException(
            status_code=503,
            detail="Leave decision is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# CANCEL A PENDING LEAVE REQUEST
#
# Employee: their own request only.
# Manager: any pending request.
#
# Keeps the record and its history.
# Lock order: employee, then leave request.
# ============================================================

def cancel_pending_leave_request(
    db: Session,
    leave_id: int,
    current_user: User,
) -> LeavePrivateOut:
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

    if leave_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Leave ID must be greater than zero",
        )

    try:
        statement = select(LeaveRequest.user_id).where(
            LeaveRequest.id == leave_id
        )

        if current_user.role == UserRole.employee:
            statement = statement.where(
                LeaveRequest.user_id == current_user.id
            )

        employee_id = db.scalar(statement)

        if employee_id is None:
            raise HTTPException(
                status_code=404,
                detail="Leave request not found",
            )

        employee = db.scalar(
            select(User)
            .where(User.id == employee_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if employee is None:
            raise HTTPException(
                status_code=409,
                detail="The employee linked to this request is unavailable",
            )

        leave = db.scalar(
            select(LeaveRequest)
            .where(
                LeaveRequest.id == leave_id,
                LeaveRequest.user_id == employee_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if leave is None:
            raise HTTPException(
                status_code=404,
                detail="Leave request not found",
            )

        if leave.status != LeaveStatus.pending:
            raise HTTPException(
                status_code=409,
                detail="Only pending leave requests can be cancelled here",
            )

        leave.status = LeaveStatus.cancelled

        # Approval/rejection fields remain unchanged.
        # The audit event records the cancellation.
        db.add(
            AuditEvent(
                actor_id=current_user.id,
                action="pending_leave_cancelled",
                record_type="leave_request",
                record_id=leave.id,
                change_summary={
                    "user_id": leave.user_id,
                    "before": LeaveStatus.pending.value,
                    "after": LeaveStatus.cancelled.value,
                },
            )
        )

        db.flush()

        result = LeavePrivateOut.model_validate(leave)
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed cancelling leave request")

        raise HTTPException(
            status_code=503,
            detail="Leave cancellation is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# EXTEND APPROVED FULL-DAY LEAVE
#
# Manager only.
# Supports upcoming or ongoing leave.
#
# Updates leave and scheduled/active coverage together.
# Does not change task ownership or choose replacements.
#
# Completed, returned, and cancelled coverage stays unchanged.
#
# Lock order:
# 1. Affected users, ordered by ID.
# 2. Leave request.
# 3. Linked coverage, ordered by ID.
# ============================================================

def extend_leave_request(
    db: Session,
    leave_id: int,
    data: LeaveExtensionRequest,
    current_manager: User,
) -> LeavePrivateOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active Admin/Manager can extend leave",
        )

    if leave_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Leave ID must be greater than zero",
        )

    open_statuses = (
        CoverageStatus.scheduled,
        CoverageStatus.active,
    )

    try:
        employee_id = db.scalar(
            select(LeaveRequest.user_id).where(
                LeaveRequest.id == leave_id
            )
        )

        if employee_id is None:
            raise HTTPException(
                status_code=404,
                detail="Leave request not found",
            )

        # Discover affected users before acquiring locks.
        replacement_ids = set(
            db.scalars(
                select(TaskCoverage.replacement_id).where(
                    TaskCoverage.leave_request_id == leave_id,
                    TaskCoverage.status.in_(open_statuses),
                )
            ).all()
        )

        user_ids = replacement_ids | {employee_id}

        locked_users = db.scalars(
            select(User)
            .where(User.id.in_(user_ids))
            .order_by(User.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        users_by_id = {
            user.id: user
            for user in locked_users
        }

        employee = users_by_id.get(employee_id)

        if (
            employee is None
            or not employee.is_active
            or employee.role != UserRole.employee
        ):
            raise HTTPException(
                status_code=409,
                detail="Leave can only be extended for an active employee",
            )

        leave = db.scalar(
            select(LeaveRequest)
            .where(
                LeaveRequest.id == leave_id,
                LeaveRequest.user_id == employee_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if leave is None:
            raise HTTPException(
                status_code=404,
                detail="Leave request not found",
            )

        if leave.status != LeaveStatus.approved:
            raise HTTPException(
                status_code=409,
                detail="Only approved leave can be extended",
            )

        if leave.leave_type != LeaveType.full_day:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Half-day leave cannot be extended into multiple "
                    "days. Create a separate full-day request."
                ),
            )

        if data.new_end_date <= leave.end_date:
            raise HTTPException(
                status_code=422,
                detail="New end date must be later than the current end date",
            )

        office_timezone = ZoneInfo(settings.app_timezone)
        now = datetime.now(timezone.utc)
        office_today = now.astimezone(office_timezone).date()

        if office_today > leave.end_date:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This leave has already ended. This endpoint "
                    "does not change historical leave dates."
                ),
            )

        # Check the employee's complete extended date range.
        overlapping_id = db.scalar(
            select(LeaveRequest.id)
            .where(
                LeaveRequest.user_id == employee_id,
                LeaveRequest.id != leave_id,
                LeaveRequest.status.in_(
                    [
                        LeaveStatus.pending,
                        LeaveStatus.approved,
                    ]
                ),
                LeaveRequest.start_date <= data.new_end_date,
                LeaveRequest.end_date >= leave.start_date,
            )
            .limit(1)
        )

        if overlapping_id is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The extended dates overlap another pending "
                    "or approved leave request"
                ),
            )

        coverages = db.scalars(
            select(TaskCoverage)
            .where(
                TaskCoverage.leave_request_id == leave_id,
                TaskCoverage.status.in_(open_statuses),
            )
            .order_by(TaskCoverage.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        # A coverage plan could have been created after our
        # first read but before we acquired the user locks.
        # Retry instead of acquiring more user locks out of order.
        if any(
            coverage.replacement_id not in users_by_id
            for coverage in coverages
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Coverage changed while processing this request. "
                    "Reload the leave and try again."
                ),
            )

        new_return_at = None

        if coverages:
            return_date = next_working_day(
                db=db,
                after_date=data.new_end_date,
            )

            # Office opening time, converted to UTC for storage.
            new_return_at = datetime.combine(
                return_date,
                time(hour=9),
                tzinfo=office_timezone,
            ).astimezone(timezone.utc)

        # Validate every replacement before changing anything.
        for coverage in coverages:
            replacement = users_by_id[coverage.replacement_id]

            if (
                not replacement.is_active
                or replacement.role != UserRole.employee
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Replacement for coverage {coverage.id} "
                        "is inactive or unavailable. Resolve this "
                        "coverage before extending the leave."
                    ),
                )

            remaining_start = max(
                office_today,
                coverage.starts_at.astimezone(
                    office_timezone
                ).date(),
            )

            conflicting_leave_id = db.scalar(
                select(LeaveRequest.id)
                .where(
                    LeaveRequest.user_id == replacement.id,
                    LeaveRequest.status.in_(
                        [
                            LeaveStatus.pending,
                            LeaveStatus.approved,
                        ]
                    ),
                    LeaveRequest.start_date <= data.new_end_date,
                    LeaveRequest.end_date >= remaining_start,
                )
                .limit(1)
            )

            if conflicting_leave_id is not None:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Replacement for coverage {coverage.id} "
                        "has pending or approved leave during the "
                        "remaining coverage period. Resolve the "
                        "conflict before extending this leave."
                    ),
                )

            if new_return_at <= coverage.starts_at:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Coverage {coverage.id} has incompatible "
                        "dates. Review its schedule first."
                    ),
                )

        old_end_date = leave.end_date
        leave.end_date = data.new_end_date

        # Preserve the original approval details.
        # Extension authorization is recorded in its own audit event.
        updated_coverage_ids = []

        for coverage in coverages:
            old_return_at = coverage.scheduled_return_at
            coverage.scheduled_return_at = new_return_at
            updated_coverage_ids.append(coverage.id)

            db.add(
                AuditEvent(
                    actor_id=current_manager.id,
                    action="task_coverage_return_rescheduled",
                    record_type="task_coverage",
                    record_id=coverage.id,
                    change_summary={
                        "leave_request_id": leave.id,
                        "task_id": coverage.task_id,
                        "before": old_return_at.isoformat(),
                        "after": new_return_at.isoformat(),
                        "cause": "leave_extended",
                    },
                )
            )

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="leave_extended",
                record_type="leave_request",
                record_id=leave.id,
                change_summary={
                    "user_id": employee_id,
                    "old_end_date": old_end_date.isoformat(),
                    "new_end_date": leave.end_date.isoformat(),
                    "updated_coverage_ids": updated_coverage_ids,
                    "extended_at": now.isoformat(),
                },
            )
        )

        # Save the leave, coverage dates, and audit events together.
        # Private leave reasons are excluded from audit events.
        db.flush()

        result = LeavePrivateOut.model_validate(leave)
        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error("Database operation failed extending leave")

        raise HTTPException(
            status_code=503,
            detail="Leave extension is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None