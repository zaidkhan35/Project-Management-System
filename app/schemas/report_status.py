from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# REPORTING STATUS
#
# Calculated from the reporting requirement and submissions.
# This is an API enum, not a new database column.
# ============================================================

class ReportingStatus(str, Enum):
    pending = "pending"
    overdue = "overdue"
    submitted = "submitted"
    exempt = "exempt"


# ============================================================
# ONE EMPLOYEE'S REPORTING STATUS FOR ONE WORK DATE
#
# Draft text and private leave reasons are excluded.
# ============================================================

class EmployeeReportStatusOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_id: int

    employee_id: int
    employee_name: str

    work_date: date
    due_at: datetime

    status: ReportingStatus

    # Generic explanation only:
    # "Weekend", "Office holiday", or "Approved leave".
    exemption_reason: str | None

    # None when no daily report exists yet.
    report_id: int | None

    # Latest submitted revision, if any.
    submitted_revision_id: int | None
    submitted_at: datetime | None

    # Whether an unsubmitted revision currently exists.
    has_draft: bool

    # True when a newer draft follows a submitted revision.
    correction_in_progress: bool

    # Submission lateness; None until a submission exists.
    is_late: bool | None

    # Overdue: elapsed time since the deadline.
    # Submitted: delay of the displayed submission.
    # Pending/exempt: zero.
    delay_seconds: int = Field(ge=0)