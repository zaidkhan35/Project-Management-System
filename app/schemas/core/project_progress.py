"""Project Progress request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class ProjectScopeEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_type: str
    reason: str
    changed_by: int
    created_at: datetime


class ProjectProgressOut(BaseModel):
    project_id: int
    main_task_count: int
    completed_main_task_count: int

    progress_percent: Optional[float] = Field(
        default=None,
        ge=0,
        le=100,
    )

    status_counts: dict[str, int] = Field(default_factory=dict)
    blocked_task_ids: list[int] = Field(default_factory=list)

    latest_scope_event: Optional[ProjectScopeEventOut] = None
