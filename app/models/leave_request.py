"""LeaveRequest table mapping; moved without schema changes."""

from datetime import date, datetime
from typing import Optional
from sqlalchemy import CheckConstraint, Date, DateTime, Enum, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import LeaveSource, LeaveStatus, LeaveType


class LeaveRequest(Base):
    __tablename__ = "leave_requests"

    __table_args__ = (
        CheckConstraint(
            "end_date >= start_date",
            name="ck_leave_dates",
        ),
        CheckConstraint(
            "leave_type <> 'half_day' OR start_date = end_date",
            name="ck_half_day_date",
        ),
        CheckConstraint(
            "length(trim(reason)) > 0",
            name="ck_leave_reason",
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'rejected') OR "
            "(decided_by IS NOT NULL AND decided_at IS NOT NULL)",
            name="ck_leave_decision",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)

    leave_type: Mapped[LeaveType] = mapped_column(
        Enum(LeaveType),
    )

    # Private: employee and manager only.
    reason: Mapped[str] = mapped_column(Text)

    source: Mapped[LeaveSource] = mapped_column(
        Enum(LeaveSource),
        default=LeaveSource.system,
        server_default="system",
    )

    status: Mapped[LeaveStatus] = mapped_column(
        Enum(LeaveStatus),
        default=LeaveStatus.pending,
        server_default="pending",
    )

    decided_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"),
    )

    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship(
        foreign_keys=[user_id],
    )

    decision_maker: Mapped[Optional["User"]] = relationship(
        foreign_keys=[decided_by],
    )
