"""Task Progress request and response schemas."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class TaskProgressCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    progress_percent: int = Field(
        ge=0,
        le=100,
        strict=True,
    )

    reason: Optional[str] = Field(
        default=None,
        max_length=1000,
    )

    @field_validator("reason")
    @classmethod
    def normalize_reason(
        cls,
        value: Optional[str],
    ) -> Optional[str]:
        if value is None:
            return None

        return value.strip() or None


class TaskProgressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    sequence_number: int
    progress_percent: int

    changed_by: int
    reason: Optional[str]
    changed_at: datetime
