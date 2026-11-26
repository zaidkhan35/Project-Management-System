import logging
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.schemas.report_requirements import ReportRequirementOut
from config import settings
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
# RECOVER A MISSING HISTORICAL REPORTING REQUIREMENT
#
# Manager-only operation.
#
# - Creates one missing employee/date requirement.
# - Existing requirements are returned unchanged.
# - Uses the original work date's 4:30 PM deadline.
# - Respects current approved leave and holiday records
#   covering that work date.
# - Does not create a report or send reminders.
#
# The manager must confirm the employee was expected to
# report on that date. Account creation alone does not
# establish historical employment or activation status.
#
# Lock order: employee -> requirement.
# ============================================================

def recover_report_requirement(
    db: Session,
    user_id: int,
    work_date: date,
    reason: str,
    current_manager: User,
) -> ReportRequirementOut:
    if (
        not current_manager.is_active
        or current_manager.role != UserRole.admin_manager
    ):
        raise HTTPException(
            status_code=403,
            detail="Only an active manager can recover requirements",
        )

    if user_id < 1:
        raise HTTPException(
            status_code=422,
            detail="User ID must be greater than zero",
        )

    reason = reason.strip()

    if not 10 <= len(reason) <= 1000:
        raise HTTPException(
            status_code=422,
            detail=(
                "Recovery reason must contain "
                "between 10 and 1000 characters"
            ),
        )

    office_timezone = ZoneInfo(settings.app_timezone)
    now = datetime.now(timezone.utc)
    office_today = now.astimezone(office_timezone).date()

    if work_date >= office_today:
        raise HTTPException(
            status_code=422,
            detail=(
                "Recovery supports past dates only. "
                "Use the existing today operation for today's date."
            ),
        )

    try:
        # ----------------------------------------------------
        # LOCK EMPLOYEE
        #
        # Requirement generation and leave workflows also
        # lock this employee before changing requirements.
        # ----------------------------------------------------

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
                detail=(
                    "Requirement recovery currently supports "
                    "active employee accounts only"
                ),
            )

        # ----------------------------------------------------
        # PRESERVE EXISTING REQUIREMENTS
        #
        # Do not change their deadline, exemption, or reports.
        # Repeated requests do not create duplicate audits.
        # ----------------------------------------------------

        existing = db.scalar(
            select(ReportRequirement)
            .where(
                ReportRequirement.user_id == employee.id,
                ReportRequirement.work_date == work_date,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if existing is not None:
            result = ReportRequirementOut.model_validate(existing)
            db.commit()
            return result

        account_date = employee.created_at.astimezone(
            office_timezone
        ).date()

        if work_date < account_date:
            raise HTTPException(
                status_code=409,
                detail=(
                    "A reporting requirement cannot be recovered "
                    "for a date before this account was created"
                ),
            )

        # ----------------------------------------------------
        # DETERMINE EXEMPTIONS FOR THE REQUESTED DATE
        # Never copy private leave reasons.
        # ----------------------------------------------------

        state = RequirementState.required
        exemption_reason = None
        holiday_id = None
        leave_id = None

        if work_date.weekday() >= 5:
            state = RequirementState.exempt
            exemption_reason = "Weekend"

        else:
            holiday_id = db.scalar(
                select(OfficeHoliday.id)
                .where(
                    OfficeHoliday.holiday_date == work_date
                )
                .limit(1)
            )

            if holiday_id is not None:
                state = RequirementState.exempt
                exemption_reason = "Office holiday"

            else:
                # Both full-day and half-day approved leave
                # exempt the employee from reporting.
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
                    exemption_reason = "Approved leave"

        # Preserve the original deadline.
        # Recovery must not give the employee a new deadline.
        due_at = datetime.combine(
            work_date,
            time(hour=16, minute=30),
            tzinfo=office_timezone,
        ).astimezone(timezone.utc)

        requirement = ReportRequirement(
            user_id=employee.id,
            work_date=work_date,
            due_at=due_at,
            requirement_state=state,
            exemption_reason=exemption_reason,
            leave_request_id=leave_id,
            holiday_id=holiday_id,
            created_at=now,
        )

        db.add(requirement)
        db.flush()

        # ----------------------------------------------------
        # AUDIT
        # Reason describes why recovery was needed.
        # Do not include private medical/leave information.
        # ----------------------------------------------------

        db.add(
            AuditEvent(
                actor_id=current_manager.id,
                action="report_requirement_recovered",
                record_type="report_requirement",
                record_id=requirement.id,
                change_summary={
                    "user_id": employee.id,
                    "work_date": work_date.isoformat(),
                    "due_at": due_at.isoformat(),
                    "requirement_state": state.value,
                    "exemption_reason": exemption_reason,
                    "recovery_reason": reason,
                    "recovered_at": now.isoformat(),
                },
            )
        )

        db.flush()

        result = ReportRequirementOut.model_validate(
            requirement
        )

        db.commit()
        return result

    except HTTPException:
        db.rollback()
        raise

    except SQLAlchemyError:
        db.rollback()

        logger.error(
            "Database operation failed recovering report requirement"
        )

        raise HTTPException(
            status_code=503,
            detail="Requirement recovery is temporarily unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None