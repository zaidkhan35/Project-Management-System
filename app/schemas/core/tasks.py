"""Tasks request and response schemas."""

from datetime import datetime
from typing import Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from model import TaskPriority, TaskStatus


class MainTaskCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    title: str = Field(min_length=2, max_length=200)

    description: Optional[str] = Field(
        default=None,
        max_length=5000,
    )

    priority: TaskPriority = TaskPriority.medium
    due_at: AwareDatetime

    assignee_id: int = Field(gt=0, strict=True)


class MainTaskOut(BaseModel):
    id: int
    project_id: int

    title: str
    description: Optional[str]

    priority: TaskPriority
    status: TaskStatus
    due_at: datetime

    assignee_id: int
    progress_percent: int = Field(ge=0, le=100)

    created_by: int
    created_at: datetime


# ============================================================
# REPLACE TASK DETAILS
#
# All editable fields are required.
# Send description=null to clear the description.
# Assignment, progress, and status use their own endpoints.
# ============================================================

class TaskDetailsUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(max_length=5000)
    priority: TaskPriority
    due_at: AwareDatetime

    reason: str = Field(min_length=10, max_length=1000)


class TaskDetailsOut(BaseModel):
    id: int

    # Resolved project ID, including for subtasks.
    project_id: int
    parent_task_id: int | None

    title: str
    description: str | None
    priority: TaskPriority
    status: TaskStatus
    due_at: datetime
    updated_at: datetime