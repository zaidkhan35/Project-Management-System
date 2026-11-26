"""ProjectScopeEvent table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class ProjectScopeEvent(Base):
    __tablename__ = "project_scope_events"

    __table_args__ = (
        CheckConstraint(
            "(project_id IS NOT NULL AND task_id IS NULL) OR "
            "(project_id IS NULL AND task_id IS NOT NULL)",
            name="ck_scope_target",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    project_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projects.id"),
        index=True,
    )

    task_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tasks.id"),
        index=True,
    )

    event_type: Mapped[str] = mapped_column(String(60))

    changed_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    reason: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    project: Mapped[Optional["Project"]] = relationship()
    task: Mapped[Optional["Task"]] = relationship()
    actor: Mapped["User"] = relationship()
