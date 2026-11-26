import logging
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config import settings
from app.schemas.report_requirements import ReportRequirementOut

from model import (
    AuditEvent,
    LeaveRequest,
    LeaveStatus,
    OfficeHoliday,
    ReportRequirement,
    RequirementState,
    User,
    UserRole,
)


logger = logging.getLogger(__name__)


# ============================================================
# SHARED REQUIREMENT CREATION / REFRESH
#
# Calculates today's requirement using the office timezone.
#
# Exemption priority:
# 1. Weekend.
# 2. Office holiday.
# 3. Approved full-day or half-day leave.
#
# actor_id:
# - Manager ID for a manual operation.
# - None for automatic system processing.
#
# Does not modify submitted reports or their revisions.
# ============================================================

def _ensure_today_requirement(
    db: Session,
    user_id: int,
    actor_id: int | None,
    now: datetime | None = None,
) -> ReportRequirementOut:
    if user_id < 1:
        raise HTTPException(
            status_code=422,
            detail="User ID must be greater than zero",
        )

    # The optional clock is for internal testing only.
    # API clients must not supply it.
    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must include timezone information")

    now = now.astimezone(timezone.utc)

    office_timezone = ZoneInfo(settings.app_timezone)
    work_date = now.astimezone(office_timezone).date()

    # 4:30 PM Pakistan time is stored as a UTC timestamp.
    due_at = datetime.combine(
        work_date,
        time(hour=16, minute=30),
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    try:
        # Leave creation, approval, and extension also lock this user.
        # Concurrent requirement calls for this employee wait here.
        employee = db.scalar(
            select(User)
            .where(User.id == user_id)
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
                detail="Reporting requirements apply to active employees",
            )

        state = RequirementState.required
        reason = None
        leave_id = None
        holiday_id = None

        # ----------------------------------------------------
        # WEEKEND EXEMPTION
        # Monday = 0; Saturday = 5; Sunday = 6.
        # ----------------------------------------------------

        if work_date.weekday() >= 5:
            state = RequirementState.exempt
            reason = "Weekend"

        else:
            # ------------------------------------------------
            # OFFICE HOLIDAY EXEMPTION
            # ------------------------------------------------

            holiday_id = db.scalar(
                select(OfficeHoliday.id).where(
                    OfficeHoliday.holiday_date == work_date
                )
            )

            if holiday_id is not None:
                state = RequirementState.exempt
                reason = "Office holiday"

            else:
                # --------------------------------------------
                # APPROVED LEAVE EXEMPTION
                #
                # Both full-day and half-day leave qualify.
                # Pending/rejected/cancelled leave does not.
                #
                # Select only the ID, never the private reason.
                # --------------------------------------------

                leave_id = db.scalar(
                    select(LeaveRequest.id)
                    .where(
                        LeaveRequest.user_id == employee.id,
                        LeaveRequest.status == LeaveStatus.approved,
                        LeaveRequest.start_date <= work_date,
                        LeaveRequest.end_date >= work_date,
                    )
                    .order_by(LeaveRequest.id)
                    .limit(1)
                )

                if leave_id is not None:
                    state = RequirementState.exempt
                    reason = "Approved leave"

        # ----------------------------------------------------
        # FIND TODAY'S EXISTING REQUIREMENT
        # The database also enforces unique employee + date.
        # ----------------------------------------------------

        requirement = db.scalar(
            select(ReportRequirement)
            .where(
                ReportRequirement.user_id == employee.id,
                ReportRequirement.work_date == work_date,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        created = requirement is None

        before_state = (
            None
            if created
            else requirement.requirement_state.value
        )

        if created:
            requirement = ReportRequirement(
                user_id=employee.id,
                work_date=work_date,
                due_at=due_at,
                requirement_state=state,
                exemption_reason=reason,
                leave_request_id=leave_id,
                holiday_id=holiday_id,
                created_at=now,
            )

            db.add(requirement)
            changed = True

        else:
            # Refresh when leave or holiday information changes.
            # Repeated calls with identical values make no changes.
            changed = (
                requirement.due_at != due_at
                or requirement.requirement_state != state
                or requirement.exemption_reason != reason
                or requirement.leave_request_id != leave_id
                or requirement.holiday_id != holiday_id
            )

            if changed:
                requirement.due_at = due_at
                requirement.requirement_state = state
                requirement.exemption_reason = reason
                requirement.leave_request_id = leave_id
                requirement.holiday_id = holiday_id

        # ----------------------------------------------------
        # AUDIT ONLY ACTUAL CREATION OR CHANGES
        # ----------------------------------------------------

        if changed:
            # Obtain the ID before creating the audit event.
            db.flush()

            db.add(
                AuditEvent(
                    actor_id=actor_id,
                    action=(
                        "report_requirement_created"
                        if created
                        else "report_requirement_updated"
                    ),
                    record_type="report_requirement",
                    record_id=requirement.id,
                    change_summary={
                        "user_id": employee.id,
                        "work_date": work_date.isoformat(),
                        "before_state": before_state,
                        "after_state": state.value,
                        "exemption_reason": reason,
                        "due_at": due_at.isoformat(),
                    },
                )
            )

            db.flush()

        # Existing daily reports, entries, reviews, and revisions
        # remain intact even if today's requirement becomes exempt.
        result = ReportRequirementOut.model_validate(requirement)

        db.commit()

        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed preparing report requirement"
        )

        raise HTTPException(
            status_code=503,
            detail="Reporting requirements are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None


# ============================================================
# MANAGER-TRIGGERED CREATION / REFRESH
# Used by the manager endpoint we will add next.
# ============================================================

def ensure_today_report_requirement(
    db: Session,
    user_id: int,
    current_manager: User,
) -> ReportRequirementOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "Only an active Admin/Manager can prepare "
                "reporting requirements"
            ),
        )

    return _ensure_today_requirement(
        db=db,
        user_id=user_id,
        actor_id=current_manager.id,
    )


# ============================================================
# AUTOMATIC CREATION / REFRESH
# Internal worker entry point only.
# Do not expose directly through an API endpoint.
# ============================================================

def ensure_today_report_requirement_automatically(
    db: Session,
    user_id: int,
) -> ReportRequirementOut:
    return _ensure_today_requirement(
        db=db,
        user_id=user_id,
        actor_id=None,
    )


# ============================================================
# LIST SAVED REPORTING REQUIREMENTS
#
# Employee: own records only.
# Manager: all records, optionally filtered by employee.
#
# Read-only: does not create or refresh requirements.
# ============================================================

def list_report_requirements(
    db: Session,
    current_user: User,
    user_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    requirement_state: RequirementState | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[ReportRequirementOut]:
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

    else:
        if user_id is not None and user_id != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="You can only view your own reporting requirements",
            )

        target_user_id = current_user.id

    try:
        statement = select(ReportRequirement)

        if target_user_id is not None:
            statement = statement.where(
                ReportRequirement.user_id == target_user_id
            )

        if start_date is not None:
            statement = statement.where(
                ReportRequirement.work_date >= start_date
            )

        if end_date is not None:
            statement = statement.where(
                ReportRequirement.work_date <= end_date
            )

        if requirement_state is not None:
            statement = statement.where(
                ReportRequirement.requirement_state == requirement_state
            )

        statement = (
            statement
            .order_by(
                ReportRequirement.work_date.desc(),
                ReportRequirement.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )

        requirements = db.scalars(statement).all()

        return [
            ReportRequirementOut.model_validate(requirement)
            for requirement in requirements
        ]

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed listing reporting requirements"
        )

        raise HTTPException(
            status_code=503,
            detail="Reporting requirements are temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None