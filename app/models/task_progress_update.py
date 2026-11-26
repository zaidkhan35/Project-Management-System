"""TaskProgressUpdate table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, SmallInteger, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class TaskProgressUpdate(Base):
    __tablename__ = "task_progress_updates"

    __table_args__ = (
        CheckConstraint(
            "progress_percent BETWEEN 0 AND 100",
            name="ck_progress_range",
        ),
        CheckConstraint(
            "sequence_number >= 1",
            name="ck_progress_sequence",
        ),
        UniqueConstraint(
            "task_id",
            "sequence_number",
            name="uq_progress_sequence",
        ),
        Index(
            "ix_progress_task_time",
            "task_id",
            "changed_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    task_id: Mapped[int] = mapped_column(
        ForeignKey("tasks.id"),
    )

    sequence_number: Mapped[int] = mapped_column(Integer)
    progress_percent: Mapped[int] = mapped_column(SmallInteger)

    changed_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    reason: Mapped[Optional[str]] = mapped_column(Text)

    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    task: Mapped["Task"] = relationship(
        back_populates="progress_updates",
    )

    author: Mapped["User"] = relationship()
