from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from model import ReportType


# ============================================================
# REPORT ENTRY INPUT
#
# Supported targets:
# - task_id only
# - project_id only
# - neither ID for a general daily update
#
# Services check ownership, membership, and reviewers.
# ============================================================

class ReportEntryInput(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    task_id: int | None = Field(
        default=None,
        gt=0,
        strict=True,
    )

    project_id: int | None = Field(
        default=None,
        gt=0,
        strict=True,
    )

    completed_work: str = Field(
        min_length=1,
        max_length=1000,
    )

    remaining_work: str = Field(
        min_length=1,
        max_length=1000,
    )

    blocker_note: str | None = Field(
        default=None,
        max_length=500,
    )

    @field_validator("blocker_note")
    @classmethod
    def normalize_blocker_note(
        cls,
        value: str | None,
    ) -> str | None:
        return None if value == "" else value

    @model_validator(mode="after")
    def check_entry_target(self):
        if self.task_id is not None and self.project_id is not None:
            raise ValueError(
                "Provide task_id or project_id, not both. "
                "A task's project is determined by the server."
            )

        return self


# ============================================================
# CREATE A DAILY REPORT DRAFT
#
# The URL supplies the reporting requirement ID.
# The session supplies the employee identity.
# Empty drafts are allowed.
# ============================================================

class DailyReportDraftCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[ReportEntryInput] = Field(
        default_factory=list,
        max_length=30,
    )

    @model_validator(mode="after")
    def check_entries(self):
        task_ids: set[int] = set()
        project_ids: set[int] = set()
        has_general_entry = False

        for entry in self.entries:
            if entry.task_id is not None:
                if entry.task_id in task_ids:
                    raise ValueError(
                        "A task can appear only once in a report revision"
                    )

                task_ids.add(entry.task_id)

            elif entry.project_id is not None:
                if entry.project_id in project_ids:
                    raise ValueError(
                        "A general project update can appear only once "
                        "per project in a report revision"
                    )

                project_ids.add(entry.project_id)

            else:
                if has_general_entry:
                    raise ValueError(
                        "Only one general daily update is allowed "
                        "in a report revision"
                    )

                has_general_entry = True

        return self


# ============================================================
# REPORT ENTRY OUTPUT
# ============================================================

class ReportEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    revision_id: int

    task_id: int | None
    project_id: int | None

    completed_work: str
    remaining_work: str
    blocker_note: str | None

    reviewer_id: int | None


# ============================================================
# REPORT REVISION OUTPUT
# submitted_at=None means the revision is a draft.
# ============================================================

class ReportRevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    report_id: int
    version_number: int

    created_at: datetime
    submitted_at: datetime | None

    entries: list[ReportEntryOut]


# ============================================================
# DRAFT RESPONSE
# The service selects and assembles the revision.
# ============================================================

class DailyReportDraftOut(BaseModel):
    id: int
    requirement_id: int
    report_type: ReportType

    revision: ReportRevisionOut


# ============================================================
# REPLACE DRAFT ENTRY TEXT
#
# All three fields must be supplied.
# Send blocker_note=null to clear it.
# Target IDs and reviewer cannot be edited here.
# ============================================================

class ReportEntryContentUpdate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    completed_work: str = Field(
        min_length=1,
        max_length=1000,
    )

    remaining_work: str = Field(
        min_length=1,
        max_length=1000,
    )

    blocker_note: str | None = Field(
        max_length=500,
    )

    @field_validator("blocker_note")
    @classmethod
    def normalize_blocker_note(
        cls,
        value: str | None,
    ) -> str | None:
        return None if value == "" else value