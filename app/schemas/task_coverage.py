from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from model import CoverageStatus


# ============================================================
# CREATE TEMPORARY COVERAGE
#
# The task ID will come from the endpoint URL.
# The manager chooses the approved leave and replacement.
#
# The server determines:
# - Who assigned the replacement.
# - Coverage start time.
# - Scheduled return time.
# - Initial coverage status.
# ============================================================

class TaskCoverageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    leave_request_id: int = Field(
        gt=0,
        strict=True,
    )

    replacement_id: int = Field(
        gt=0,
        strict=True,
    )


# ============================================================
# COVERAGE OUTPUT
# Matches the existing TaskCoverage database model.
#
# The leave reason is deliberately excluded.
# ============================================================

class TaskCoverageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    leave_request_id: int

    replacement_id: int
    assigned_by: int

    starts_at: datetime
    scheduled_return_at: datetime
    actual_return_at: datetime | None

    status: CoverageStatus



# ============================================================
# CHANGE THE REPLACEMENT FOR ACTIVE COVERAGE
#
# The coverage ID comes from the endpoint URL.
# The manager selects the new replacement.
#
# The server determines:
# - Current replacement.
# - Original task owner.
# - Time of transfer.
# - Assignment history and audit records.
# ============================================================

class TaskCoverageReplacementChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replacement_id: int = Field(
        gt=0,
        strict=True,
    )