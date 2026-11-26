"""Task Reviewers request and response schemas."""

from pydantic import BaseModel, ConfigDict, Field


class TaskReviewerUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    reviewer_id: int = Field(gt=0, strict=True)

    reason: str = Field(
        min_length=1,
        max_length=1000,
    )


class TaskReviewerOut(BaseModel):
    task_id: int
    reviewer_id: int
