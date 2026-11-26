from datetime import date, datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from model import LeaveSource, LeaveStatus, LeaveType


# ============================================================
# EMPLOYEE LEAVE REQUEST
# The server supplies the employee ID and pending status.
# ============================================================

class LeaveCreate(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    start_date: date
    end_date: date
    leave_type: LeaveType

    reason: str = Field(
        min_length=1,
        max_length=2000,
    )

    @model_validator(mode="after")
    def check_dates(self):
        if self.end_date < self.start_date:
            raise ValueError(
                "End date cannot be before start date"
            )

        if (
            self.leave_type == LeaveType.half_day
            and self.start_date != self.end_date
        ):
            raise ValueError(
                "Half-day leave must start and end on the same date"
            )

        return self


# ============================================================
# EMAIL LEAVE REQUEST RECORDED BY A MANAGER
# The manager identifies the employee.
# The server will set source=email and status=pending.
# Recording a request does not automatically approve it.
# ============================================================

class LeaveEmailCreate(LeaveCreate):
    user_id: int = Field(gt=0, strict=True)


# ============================================================
# MANAGER DECISION
# Cancellation will be a separate operation.
# ============================================================

class LeaveDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        LeaveStatus.approved,
        LeaveStatus.rejected,
    ]


# ============================================================
# PRIVATE LEAVE OUTPUT
# Only for the requesting employee and managers.
# ============================================================

class LeavePrivateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int

    start_date: date
    end_date: date
    leave_type: LeaveType

    reason: str
    source: LeaveSource
    status: LeaveStatus

    decided_by: int | None
    decided_at: datetime | None
    created_at: datetime


# ============================================================
# COLLEAGUE-VISIBLE LEAVE OUTPUT
# Only approved leave will be included by the service.
# No private reason or decision details.
# ============================================================

class LeavePublicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    start_date: date
    end_date: date
    leave_type: LeaveType


# ============================================================
# EXTEND APPROVED LEAVE
#
# Only the manager can use this input.
# The existing start date and employee remain unchanged.
# ============================================================

class LeaveExtensionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_end_date: date