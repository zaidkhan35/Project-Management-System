"""Blockers request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field
from model import BlockerStatus


class BlockerCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    description: str = Field(
        min_length=1,
        max_length=3000,
    )

    # Optional request for a particular helper.
    # The endpoint determines or validates responsibility.
    responsible_user_id: Optional[int] = Field(
        default=None,
        gt=0,
        strict=True,
    )


class BlockerResolve(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    resolution_note: str = Field(
        min_length=1,
        max_length=3000,
    )


class BlockerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int

    project_id: Optional[int]
    task_id: Optional[int]

    reported_by: int
    responsible_user_id: int

    description: str
    status: BlockerStatus

    created_at: datetime
    resolved_at: Optional[datetime]
    resolution_note: Optional[str]


class BlockerReassign(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    responsible_user_id: int = Field(
        gt=0,
        strict=True,
    )

    reason: str = Field(
        min_length=1,
        max_length=1000,
    )
