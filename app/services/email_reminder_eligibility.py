from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from model import (
    DailyReport,
    LeaveRequest,
    LeaveStatus,
    Notification,
    OfficeHoliday,
    ReportRequirement,
    ReportRevision,
    RequirementState,
    User,
    UserRole,
)


# ============================================================
# CHECK WHETHER A QUEUED REMINDER IS STILL ELIGIBLE
#
# Internal helper, not an API endpoint.
#
# Returns:
# None -> eligible at the time of this check.
# str  -> reason the worker should skip/cancel the email.
#
# The caller must load and lock the employee and requirement
# before calling this function.
#
# Does not send email, change records, commit, or roll back.
# Database errors are handled by the calling service.
# ============================================================

def get_reminder_email_skip_reason(
    db: Session,
    employee: User,
    requirement: ReportRequirement,
    notification: Notification,
    now: datetime | None = None,
) -> str | None:

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must include timezone information")

    now = now.astimezone(timezone.utc)

    if not settings.email_enabled:
        return "email_disabled"

    if (
        not employee.is_active
        or employee.role != UserRole.employee
    ):
        return "employee_ineligible"

    # The notification and requirement must belong
    # to the employee being processed.
    if (
        notification.recipient_id != employee.id
        or requirement.user_id != employee.id
    ):
        return "recipient_mismatch"

    if notification.event_type != "daily_report_reminder":
        return "unsupported_notification"

    expected_key = (
        f"daily-report-reminder:"
        f"{employee.id}:{requirement.work_date.isoformat()}"
    )

    if notification.deduplication_key != expected_key:
        return "reminder_target_mismatch"

    office_timezone = ZoneInfo(settings.app_timezone)
    office_today = now.astimezone(office_timezone).date()

    # Never send yesterday's reminder today.
    if requirement.work_date != office_today:
        return "reporting_date_not_today"

    if office_today.weekday() >= 5:
        return "weekend"

    reminder_start = datetime.combine(
        office_today,
        time(hour=16, minute=10),
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    reminder_end = datetime.combine(
        office_today,
        time(hour=16, minute=30),
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    effective_end = min(reminder_end, requirement.due_at)

    if now < reminder_start:
        return "before_reminder_window"

    if now >= effective_end:
        return "reminder_deadline_passed"

    if requirement.requirement_state != RequirementState.required:
        return "reporting_exempt"

    # --------------------------------------------------------
    # Recheck live holidays and approved leave.
    # Only IDs are selected; private leave reasons are not read.
    # --------------------------------------------------------

    holiday_id = db.scalar(
        select(OfficeHoliday.id)
        .where(OfficeHoliday.holiday_date == office_today)
        .limit(1)
    )

    if holiday_id is not None:
        return "office_holiday"

    leave_id = db.scalar(
        select(LeaveRequest.id)
        .where(
            LeaveRequest.user_id == employee.id,
            LeaveRequest.status == LeaveStatus.approved,
            LeaveRequest.start_date <= office_today,
            LeaveRequest.end_date >= office_today,
        )
        .limit(1)
    )

    # Full-day and half-day approved leave both qualify.
    if leave_id is not None:
        return "approved_leave"

    # --------------------------------------------------------
    # Any submitted revision satisfies the daily reminder.
    # A correction draft does not trigger another reminder.
    # --------------------------------------------------------

    report_id = db.scalar(
        select(DailyReport.id)
        .where(DailyReport.requirement_id == requirement.id)
    )

    # A reminder created before a draft may have report_id=None.
    # That is valid; resolve the report through its requirement.
    if (
        notification.report_id is not None
        and notification.report_id != report_id
    ):
        return "report_target_mismatch"

    if report_id is not None:
        submitted_revision_id = db.scalar(
            select(ReportRevision.id)
            .where(
                ReportRevision.report_id == report_id,
                ReportRevision.submitted_at.is_not(None),
            )
            .limit(1)
        )

        if submitted_revision_id is not None:
            return "already_submitted"

    # Reading the in-app notification does not cancel its email.
    # Both delivery channels are part of the reminder workflow.
    return None