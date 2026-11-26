"""Blocker table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import BlockerStatus


class Blocker(Base):
    __tablename__ = "blockers"

    __table_args__ = (
        CheckConstraint(
            "(project_id IS NOT NULL AND task_id IS NULL) OR "
            "(project_id IS NULL AND task_id IS NOT NULL)",
            name="ck_blocker_target",
        ),
        CheckConstraint(
            "length(trim(description)) > 0",
            name="ck_blocker_description",
        ),
        CheckConstraint(
            "(status = 'open' AND resolved_at IS NULL) OR "
            "(status = 'resolved' AND resolved_at IS NOT NULL)",
            name="ck_blocker_resolution",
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

    reported_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    responsible_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    description: Mapped[str] = mapped_column(Text)

    status: Mapped[BlockerStatus] = mapped_column(
        Enum(BlockerStatus),
        default=BlockerStatus.open,
        server_default="open",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    resolution_note: Mapped[Optional[str]] = mapped_column(Text)

    project: Mapped[Optional["Project"]] = relationship()
    task: Mapped[Optional["Task"]] = relationship()

    reporter: Mapped["User"] = relationship(
        foreign_keys=[reported_by],
    )

    responsible_user: Mapped["User"] = relationship(
        foreign_keys=[responsible_user_id],
    )
