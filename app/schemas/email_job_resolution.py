from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from model import JobStatus


# ============================================================
# MANAGER INPUT
# ============================================================

class EmailJobResolutionCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    # Use the attempts value returned by GET /email-jobs.
    expected_attempt_number: int = Field(
        gt=0,
        strict=True,
    )

    resolution_note: str = Field(
        min_length=10,
        max_length=1000,
    )

    # Required to be True when closing an expired running job.
    # The service checks whether the lease has expired.
    #
    # This records the manager's confirmation.
    # It does not stop the worker process.
    worker_stopped_confirmed: bool = Field(
        default=False,
        strict=True,
    )


# ============================================================
# SAVED RESOLUTION
# Defaults preserve compatibility with older saved resolutions.
# ============================================================

class EmailJobResolutionDetails(BaseModel):
    action: str
    manager_id: int
    attempt_number: int
    note: str
    resolved_at: datetime

    previous_status: JobStatus | None = None
    previous_lease_expires_at: datetime | None = None
    worker_stopped_confirmed: bool = False


# ============================================================
# RESPONSE
# Internal payload metadata is not exposed.
# ============================================================

class EmailJobResolutionOut(BaseModel):
    job_id: int
    status: JobStatus
    resolution: EmailJobResolutionDetails