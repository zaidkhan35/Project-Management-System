"""Task Assignments request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class TaskReassign(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    assignee_id: int = Field(
        gt=0,
        strict=True,
    )

    reason: str = Field(
        min_length=1,
        max_length=1000,
    )


class TaskAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    sequence_number: int

    new_assignee: int
    changed_by: Optional[int]

    reason: str
    changed_at: datetime
