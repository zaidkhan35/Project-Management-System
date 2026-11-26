"""Report reviewer assignment schemas."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# ASSIGN A GENERAL DRAFT ENTRY'S REVIEWER
# ============================================================

class ReportEntryReviewerAssign(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewer_id: int = Field(gt=0, strict=True)


# ============================================================
# REASSIGN A SUBMITTED, UNREVIEWED ENTRY
#
# expected_reviewer_id is the reviewer currently displayed.
# It prevents overwriting another manager's newer assignment.
# ============================================================

class ReportEntryReviewerReassign(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    expected_reviewer_id: int = Field(gt=0, strict=True)
    reviewer_id: int = Field(gt=0, strict=True)

    reason: str = Field(
        min_length=10,
        max_length=1000,
    )


# ============================================================
# ASSIGNMENT OUTPUT
# Does not expose report text.
# ============================================================

class ReportEntryReviewerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    revision_id: int
    reviewer_id: int


# ============================================================
# ENTRIES WAITING FOR INITIAL REVIEWER ASSIGNMENT
# ============================================================

class ReportEntryReviewerPendingOut(BaseModel):
    entry_id: int
    revision_id: int
    report_id: int

    employee_id: int
    employee_name: str
    specialty_id: int

    work_date: date

    project_id: int | None
    project_name: str | None