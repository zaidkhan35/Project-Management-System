"""Subtasks request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from model import TaskPriority, TaskStatus


class SubtaskCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    title: str = Field(
        min_length=2,
        max_length=200,
    )

    description: Optional[str] = Field(
        default=None,
        max_length=5000,
    )

    priority: TaskPriority = TaskPriority.medium
    due_at: AwareDatetime

    # The backend checks active junior status and membership.
    assignee_id: int = Field(
        gt=0,
        strict=True,
    )


class SubtaskOut(BaseModel):
    id: int
    parent_task_id: int
    project_id: int

    title: str
    description: Optional[str]

    priority: TaskPriority
    status: TaskStatus
    due_at: datetime

    assignee_id: int
    reviewer_id: int

    progress_percent: int = Field(ge=0, le=100)

    created_by: int
    created_at: datetime
