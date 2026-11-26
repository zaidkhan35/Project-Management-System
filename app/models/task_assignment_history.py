"""TaskAssignmentHistory table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class TaskAssignmentHistory(Base):
    __tablename__ = "task_assignment_history"

    __table_args__ = (
        CheckConstraint(
            "sequence_number >= 1",
            name="ck_assignment_sequence",
        ),
        UniqueConstraint(
            "task_id",
            "sequence_number",
            name="uq_assignment_sequence",
        ),
        CheckConstraint(
            "length(trim(reason)) > 0",
            name="ck_assignment_reason",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    task_id: Mapped[int] = mapped_column(
        ForeignKey("tasks.id"),
        index=True,
    )

    sequence_number: Mapped[int] = mapped_column(Integer)

    new_assignee: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    # NULL means the system performed an authorized automatic change.
    changed_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"),
    )

    reason: Mapped[str] = mapped_column(Text)

    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    task: Mapped["Task"] = relationship(
        back_populates="assignments",
    )

    new_employee: Mapped["User"] = relationship(
        foreign_keys=[new_assignee],
    )

    actor: Mapped[Optional["User"]] = relationship(
        foreign_keys=[changed_by],
    )
