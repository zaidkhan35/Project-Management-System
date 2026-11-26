"""Projects request and response schemas."""

from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator
from model import ProjectStatus


class ProjectDetails(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    name: str = Field(min_length=2, max_length=200)

    description: Optional[str] = Field(
        default=None,
        max_length=5000,
    )

    start_date: date
    target_end_date: date

    @model_validator(mode="after")
    def check_project_dates(self):
        if self.target_end_date < self.start_date:
            raise ValueError(
                "Target end date cannot be before the start date"
            )

        return self


class ProjectCreate(ProjectDetails):
    pass


class ProjectUpdate(ProjectDetails):
    pass


class ProjectStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ProjectStatus


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: Optional[str]

    start_date: date
    target_end_date: date

    status: ProjectStatus
    created_by: int
    created_at: datetime
    archived_at: Optional[datetime]
