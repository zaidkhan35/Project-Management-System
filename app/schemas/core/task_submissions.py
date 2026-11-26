"""Task Submissions request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.core.task_reviews import TaskReviewOut


class TaskSubmit(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    submission_note: Optional[str] = Field(
        default=None,
        max_length=5000,
    )

    @field_validator("submission_note")
    @classmethod
    def normalize_submission_note(
        cls,
        value: Optional[str],
    ) -> Optional[str]:
        if value is None:
            return None

        return value.strip() or None


class TaskSubmissionOut(BaseModel):
    id: int
    task_id: int
    attempt_number: int

    submitted_by: int
    submitted_at: datetime
    due_at_snapshot: datetime

    submission_note: Optional[str]

    is_late: bool
    delay_seconds: int = Field(ge=0)


class TaskSubmissionHistoryOut(TaskSubmissionOut):
    review: Optional[TaskReviewOut] = None
