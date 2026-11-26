"""Task Reviews request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from model import ReviewDecision


class TaskReviewCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    decision: ReviewDecision

    feedback: Optional[str] = Field(
        default=None,
        max_length=5000,
    )

    @field_validator("feedback")
    @classmethod
    def normalize_feedback(
        cls,
        value: Optional[str],
    ) -> Optional[str]:
        if value is None:
            return None

        return value.strip() or None

    @model_validator(mode="after")
    def require_feedback_for_changes(self):
        if (
            self.decision == ReviewDecision.changes_requested
            and self.feedback is None
        ):
            raise ValueError(
                "Feedback is required when requesting changes"
            )

        return self


class TaskReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    submission_id: int
    reviewer_id: int

    decision: ReviewDecision
    feedback: Optional[str]
    reviewed_at: datetime
