"""TaskCoverage table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import CoverageStatus


class TaskCoverage(Base):
    __tablename__ = "task_coverage"

    __table_args__ = (
        CheckConstraint(
            "scheduled_return_at > starts_at",
            name="ck_coverage_dates",
        ),
        CheckConstraint(
            "actual_return_at IS NULL OR actual_return_at >= starts_at",
            name="ck_coverage_actual_return",
        ),
        CheckConstraint(
            "status <> 'returned' OR actual_return_at IS NOT NULL",
            name="ck_coverage_return_recorded",
        ),
        Index(
            "uq_active_task_coverage",
            "task_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    task_id: Mapped[int] = mapped_column(
        ForeignKey("tasks.id"),
        index=True,
    )

    leave_request_id: Mapped[int] = mapped_column(
        ForeignKey("leave_requests.id"),
        index=True,
    )

    replacement_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    assigned_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    scheduled_return_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    actual_return_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    status: Mapped[CoverageStatus] = mapped_column(
        Enum(CoverageStatus),
        default=CoverageStatus.scheduled,
        server_default="scheduled",
    )

    task: Mapped["Task"] = relationship()
    leave_request: Mapped["LeaveRequest"] = relationship()

    replacement: Mapped["User"] = relationship(
        foreign_keys=[replacement_id],
    )

    assigner: Mapped["User"] = relationship(
        foreign_keys=[assigned_by],
    )
