"""Task table mapping; moved without schema changes."""

from datetime import datetime
from typing import List, Optional
from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import TaskPriority, TaskStatus


class Task(Base):
    __tablename__ = "tasks"

    __table_args__ = (
        CheckConstraint(
            "(project_id IS NOT NULL AND parent_task_id IS NULL) OR "
            "(project_id IS NULL AND parent_task_id IS NOT NULL)",
            name="ck_task_one_parent",
        ),
        CheckConstraint(
            "parent_task_id IS NULL OR parent_task_id <> id",
            name="ck_task_not_self_parent",
        ),
        CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_task_title",
        ),
        CheckConstraint(
            "(status = 'done' AND completed_at IS NOT NULL) OR "
            "(status <> 'done' AND completed_at IS NULL)",
            name="ck_task_completion",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    project_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("projects.id"),
        index=True,
    )

    parent_task_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tasks.id"),
        index=True,
    )

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)

    reviewer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    priority: Mapped[TaskPriority] = mapped_column(
        Enum(TaskPriority),
        default=TaskPriority.medium,
        server_default="medium",
    )

    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus),
        default=TaskStatus.todo,
        server_default="todo",
    )

    due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    # Removing work from project scope archives it.
    # Its reports and history remain available.
    archived_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    project: Mapped[Optional["Project"]] = relationship(
        back_populates="main_tasks",
    )

    parent_task: Mapped[Optional["Task"]] = relationship(
        back_populates="subtasks",
        remote_side=[id],
        foreign_keys=[parent_task_id],
    )

    subtasks: Mapped[List["Task"]] = relationship(
        back_populates="parent_task",
        foreign_keys=[parent_task_id],
    )

    reviewer: Mapped[Optional["User"]] = relationship(
        foreign_keys=[reviewer_id],
    )

    creator: Mapped["User"] = relationship(
        foreign_keys=[created_by],
    )

    submissions: Mapped[List["TaskSubmission"]] = relationship(
        back_populates="task",
    )

    progress_updates: Mapped[List["TaskProgressUpdate"]] = relationship(
        back_populates="task",
        order_by="TaskProgressUpdate.sequence_number",
    )

    assignments: Mapped[List["TaskAssignmentHistory"]] = relationship(
        back_populates="task",
        order_by="TaskAssignmentHistory.sequence_number",
    )
