from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from model import ReportType


# ============================================================
# SHARED SUBMITTED-REPORT SUMMARY
#
# One item represents a daily report's latest submitted version.
#
# This list does not expose:
# - Unsubmitted draft text.
# - Private leave reasons.
# - Reviewer feedback.
# ============================================================

class SubmittedReportSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: int
    requirement_id: int

    employee_id: int
    employee_name: str

    work_date: date
    report_type: ReportType

    revision_id: int
    version_number: int = Field(ge=1)

    submitted_at: datetime
    due_at: datetime

    is_late: bool
    delay_seconds: int = Field(ge=0)

    # True when a newer, unsubmitted correction draft exists.
    correction_in_progress: bool



# ============================================================
# ONE SUBMITTED WORK ENTRY
#
# Contains submitted work text only.
# Private reviewer feedback is excluded.
# ============================================================

class SubmittedReportEntryOut(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
    )

    id: int

    task_id: int | None

    # Stored project target for a project-general entry.
    # Task-linked entries derive their project through the task.
    project_id: int | None

    completed_work: str
    remaining_work: str
    blocker_note: str | None


# ============================================================
# A JUNIOR CONTRIBUTION INCLUDED IN THE REPORT
#
# Identifies the original author and exact submitted entry.
# Later corrections must not silently replace this reference.
# ============================================================

class SubmittedReportContributionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contribution_id: int

    junior_report_id: int
    junior_revision_id: int

    employee_id: int
    employee_name: str
    work_date: date

    entry: SubmittedReportEntryOut


# ============================================================
# COMPLETE SUBMITTED REPORT
#
# Inherits employee, reporting date, submission time,
# lateness, and correction information from the summary.
# ============================================================

class SubmittedReportDetailOut(SubmittedReportSummaryOut):
    entries: list[SubmittedReportEntryOut]

    contributions: list[SubmittedReportContributionOut]