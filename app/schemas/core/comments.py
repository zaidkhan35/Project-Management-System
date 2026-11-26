"""Comments request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class CommentCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    body: str = Field(
        min_length=1,
        max_length=2000,
    )


class CommentUpdate(CommentCreate):
    pass


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int

    project_id: Optional[int]
    task_id: Optional[int]

    author_id: int
    body: str

    created_at: datetime
    edited_at: Optional[datetime]
