from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


# ============================================================
# EMPLOYEE'S NOTIFICATION OUTPUT
#
# Internal job details, deduplication keys, and delivery
# errors are deliberately excluded.
# ============================================================

class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None = None
    blocker_id: int | None = None
    event_type: str
    message: str

    project_id: int | None
    task_id: int | None
    report_id: int | None
    leave_request_id: int | None

    created_at: datetime
    read_at: datetime | None


# ============================================================
# UNREAD NOTIFICATION COUNT
# Used for the dashboard's notification badge.
# ============================================================

class NotificationUnreadCountOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unread_count: int = Field(ge=0)