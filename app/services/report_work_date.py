from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from model import (
    LeaveRequest,
    LeaveStatus,
    OfficeHoliday,
    ReportRequirement,
    RequirementState,
)


# ============================================================
# CHECK WHETHER A REPORT'S WORK DATE IS ELIGIBLE
#
# Allows today and earlier dates.
# Rejects future dates and exempt reporting dates.
#
# Leave and holiday checks use the report's work date,
# not the date on which the employee submits it.
#
# Does not commit or change database records.
# Callers must lock the employee and reporting requirement
# before using this helper during a write operation.
# ============================================================

def validate_report_work_date(
    db: Session,
    requirement: ReportRequirement,
    employee_id: int,
    *,
    now: datetime | None = None,
) -> None:
    if requirement.user_id != employee_id:
        raise HTTPException(
            status_code=404,
            detail="Reporting requirement not found",
        )

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError(
            "now must include timezone information"
        )

    office_today = now.astimezone(
        ZoneInfo(settings.app_timezone)
    ).date()

    work_date = requirement.work_date

    # An employee cannot report work for a future day.
    if work_date > office_today:
        raise HTTPException(
            status_code=409,
            detail="A report cannot be created for a future date",
        )

    # Existing exemptions remain effective.
    if requirement.requirement_state != RequirementState.required:
        raise HTTPException(
            status_code=409,
            detail="Reporting is exempt for this work date",
        )

    # Saturday and Sunday are exempt.
    if work_date.weekday() >= 5:
        raise HTTPException(
            status_code=409,
            detail="Reporting is exempt on weekends",
        )

    holiday_id = db.scalar(
        select(OfficeHoliday.id)
        .where(
            OfficeHoliday.holiday_date == work_date
        )
        .limit(1)
    )

    if holiday_id is not None:
        raise HTTPException(
            status_code=409,
            detail="Reporting is exempt on this office holiday",
        )

    # Both approved full-day and half-day leave are exempt.
    leave_id = db.scalar(
        select(LeaveRequest.id)
        .where(
            LeaveRequest.user_id == employee_id,
            LeaveRequest.status == LeaveStatus.approved,
            LeaveRequest.start_date <= work_date,
            LeaveRequest.end_date >= work_date,
        )
        .limit(1)
    )

    if leave_id is not None:
        raise HTTPException(
            status_code=409,
            detail="Reporting is exempt because of approved leave",
        )