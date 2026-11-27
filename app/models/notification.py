"""Notification table mapping; moved without schema changes."""

from datetime import datetime
from typing import List, Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class Notification(Base):
    __tablename__ = "notifications"

    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN project_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN task_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN report_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN leave_request_id IS NULL THEN 0 ELSE 1 END) <= 1",
            name="ck_notification_at_most_one_target",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    recipient_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    background_job_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("background_jobs.id"),
    )

    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    blocker_id: Mapped[Optional[int]] = mapped_column(ForeignKey("blockers.id"), index=True)

    event_type: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)

    project_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projects.id"),
    )

    task_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tasks.id"),
    )

    report_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("daily_reports.id"),
    )

    leave_request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("leave_requests.id"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    read_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    deduplication_key: Mapped[str] = mapped_column(
        String(255),
        unique=True,
    )

    recipient: Mapped["User"] = relationship(foreign_keys=[recipient_id])
    background_job: Mapped[Optional["BackgroundJob"]] = relationship()
    project: Mapped[Optional["Project"]] = relationship()
    task: Mapped[Optional["Task"]] = relationship()
    report: Mapped[Optional["DailyReport"]] = relationship()
    leave_request: Mapped[Optional["LeaveRequest"]] = relationship()

    deliveries: Mapped[List["NotificationDelivery"]] = relationship(
        back_populates="notification",
    )
