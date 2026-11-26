from datetime import date, datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from model import ReviewDecision


# ============================================================
# SENIOR'S PENDING REVIEW QUEUE
#
# Unlike the manager's assignment queue, this includes text:
# the assigned senior needs it to review the submitted work.
# Draft entries must never appear in this queue.
# ============================================================

class ReportEntryPendingReviewOut(BaseModel):
    entry_id: int
    revision_id: int
    report_id: int

    employee_id: int
    employee_name: str

    work_date: date
    submitted_at: datetime

    task_id: int | None
    project_id: int | None

    completed_work: str
    remaining_work: str
    blocker_note: str | None

    reviewer_id: int


# ============================================================
# REVIEW DECISION INPUT
#
# Reviewer identity comes from the authenticated session.
# Review time is recorded by the server.
# ============================================================

class ReportEntryReviewCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    decision: ReviewDecision

    feedback: str | None = Field(
        default=None,
        max_length=1000,
    )

    @field_validator("feedback")
    @classmethod
    def normalize_feedback(cls, value: str | None) -> str | None:
        if value is None:
            return None

        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def require_feedback_for_changes(self):
        if (
            self.decision == ReviewDecision.changes_requested
            and self.feedback is None
        ):
            raise ValueError(
                "Explain what the junior must change"
            )

        return self


# ============================================================
# SAVED REVIEW OUTPUT
# Matches the existing ReportEntryReview database model.
# ============================================================

class ReportEntryReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entry_id: int
    reviewer_id: int

    decision: ReviewDecision
    feedback: str | None

    reviewed_at: datetime