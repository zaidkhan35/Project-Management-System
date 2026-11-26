from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TaskArchiveCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    reason: str = Field(min_length=10, max_length=1000)


class TaskArchiveOut(BaseModel):
    task_id: int
    project_id: int
    archived_at: datetime

    # Includes only tasks archived by this request.
    newly_archived_task_ids: list[int]

    already_archived: bool