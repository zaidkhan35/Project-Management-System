from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from model import DeliveryStatus, JobStatus


# ============================================================
# EMAIL JOB SUMMARY
#
# Manager-only operational information.
# Excludes credentials, email bodies, and raw job payloads.
# ============================================================

class EmailJobSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: int
    status: JobStatus
    attempts: int = Field(ge=0)

    scheduled_at: datetime
    next_attempt_at: datetime | None
    locked_until: datetime | None
    completed_at: datetime | None

    # Optional so malformed job targets remain visible.
    notification_id: int | None
    employee_id: int | None
    employee_name: str | None

    recovery_needed: bool
    lease_expired: bool
    last_result: str | None

    latest_delivery_status: DeliveryStatus | None
    latest_attempted_at: datetime | None
    error_summary: str | None

    # Resolution means the investigation was closed.
    # It does not confirm delivery to the employee's inbox.
    resolved: bool = False
    resolved_by_id: int | None = None
    resolved_by_name: str | None = None
    resolved_at: datetime | None = None
    resolution_note: str | None = None