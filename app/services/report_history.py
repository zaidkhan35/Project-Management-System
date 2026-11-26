from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from config import settings
from model import ProjectMembership, TaskAssignmentHistory


# ============================================================
# REPORT OWNERSHIP CHECKPOINT
#
# Past report:
# Check ownership at the end of that office date.
#
# Today's report:
# Check ownership at the current time.
#
# All returned timestamps use UTC.
# ============================================================

def get_report_checkpoint(
    work_date: date,
    *,
    now: datetime | None = None,
) -> datetime:
    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError(
            "now must include timezone information"
        )

    now = now.astimezone(timezone.utc)
    office_timezone = ZoneInfo(settings.app_timezone)
    office_today = now.astimezone(office_timezone).date()

    if work_date > office_today:
        raise ValueError(
            "A reporting checkpoint cannot use a future date"
        )

    if work_date == office_today:
        return now

    next_midnight = datetime.combine(
        work_date + timedelta(days=1),
        time.min,
        tzinfo=office_timezone,
    ).astimezone(timezone.utc)

    return next_midnight - timedelta(microseconds=1)


# ============================================================
# FIND THE TASK OWNER AT THE REPORTING CHECKPOINT
#
# Uses assignment history rather than today's owner.
# Returns None when no assignment existed at that time.
#
# The caller must lock the task before using this check
# during draft creation or entry addition.
# ============================================================

def get_task_owner_at(
    db: Session,
    task_id: int,
    checkpoint: datetime,
) -> int | None:
    if checkpoint.tzinfo is None or checkpoint.utcoffset() is None:
        raise ValueError(
            "checkpoint must include timezone information"
        )

    return db.scalar(
        select(TaskAssignmentHistory.new_assignee)
        .where(
            TaskAssignmentHistory.task_id == task_id,
            TaskAssignmentHistory.changed_at <= checkpoint,
        )
        .order_by(
            TaskAssignmentHistory.sequence_number.desc()
        )
        .limit(1)
    )


# ============================================================
# CHECK HISTORICAL PROJECT MEMBERSHIP
#
# Leaving a project today does not erase yesterday's
# membership or reporting responsibility.
#
# The caller must lock the project before using this check
# during draft creation or entry addition.
# ============================================================

def was_project_member_at(
    db: Session,
    project_id: int,
    user_id: int,
    checkpoint: datetime,
) -> bool:
    if checkpoint.tzinfo is None or checkpoint.utcoffset() is None:
        raise ValueError(
            "checkpoint must include timezone information"
        )

    membership_id = db.scalar(
        select(ProjectMembership.id)
        .where(
            ProjectMembership.project_id == project_id,
            ProjectMembership.user_id == user_id,
            ProjectMembership.joined_at <= checkpoint,
            or_(
                ProjectMembership.left_at.is_(None),
                ProjectMembership.left_at > checkpoint,
            ),
        )
        .limit(1)
    )

    return membership_id is not None



# ============================================================
# HISTORICAL REPORTING FOR ARCHIVED WORK
#
# Allows a report only when its work date is earlier than
# the archive date in the office timezone.
#
# A missing work date or archive timestamp cannot establish
# historical eligibility.
# ============================================================

def report_predates_archive(
    work_date: date | None,
    archived_at: datetime | None,
) -> bool:
    if work_date is None or archived_at is None:
        return False

    if archived_at.tzinfo is None or archived_at.utcoffset() is None:
        raise ValueError(
            "archived_at must include timezone information"
        )

    archive_date = archived_at.astimezone(
        ZoneInfo(settings.app_timezone)
    ).date()

    return work_date < archive_date