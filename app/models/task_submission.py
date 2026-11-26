"""TaskSubmission table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class TaskSubmission(Base):
    __tablename__ = "task_submissions"

    __table_args__ = (
        CheckConstraint(
            "attempt_number >= 1",
            name="ck_submission_attempt",
        ),
        UniqueConstraint(
            "task_id",
            "attempt_number",
            name="uq_task_submission_attempt",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    task_id: Mapped[int] = mapped_column(
        ForeignKey("tasks.id"),
        index=True,
    )

    attempt_number: Mapped[int] = mapped_column(Integer)

    submitted_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    # Historical deadline, not the task's current deadline.
    due_at_snapshot: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    submission_note: Mapped[Optional[str]] = mapped_column(Text)

    task: Mapped["Task"] = relationship(
        back_populates="submissions",
    )

    submitter: Mapped["User"] = relationship(
        foreign_keys=[submitted_by],
    )

    review: Mapped[Optional["TaskReview"]] = relationship(
        back_populates="submission",
    )
