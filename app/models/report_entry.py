"""ReportEntry table mapping; moved without schema changes."""

from typing import Optional
from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class ReportEntry(Base):
    __tablename__ = "report_entries"

    __table_args__ = (
        UniqueConstraint(
            "revision_id",
            "task_id",
            name="uq_report_task_entry",
        ),
        CheckConstraint(
            "task_id IS NULL OR project_id IS NULL",
            name="ck_report_entry_target",
        ),
        Index(
            "uq_report_project_entry",
            "revision_id",
            "project_id",
            unique=True,
            postgresql_where=text(
                "task_id IS NULL AND project_id IS NOT NULL"
            ),
        ),
        Index(
            "uq_report_general_entry",
            "revision_id",
            unique=True,
            postgresql_where=text(
                "task_id IS NULL AND project_id IS NULL"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    revision_id: Mapped[int] = mapped_column(
        ForeignKey("report_revisions.id"),
        index=True,
    )

    # For task-specific updates.
    # For a subtask, resolve its project through its main task.
    task_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("tasks.id"),
        index=True,
    )

    # Only for general project updates without a task.
    # Task entries must leave this NULL to avoid duplication.
    project_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey(
            "projects.id",
            name="fk_report_entry_project",
        ),
        index=True,
    )

    completed_work: Mapped[str] = mapped_column(Text)
    remaining_work: Mapped[str] = mapped_column(Text)

    # Historical narrative, not a live copy of Blocker.description.
    blocker_note: Mapped[Optional[str]] = mapped_column(Text)

    reviewer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"),
    )

    revision: Mapped["ReportRevision"] = relationship(
        back_populates="entries",
    )

    task: Mapped[Optional["Task"]] = relationship()
    project: Mapped[Optional["Project"]] = relationship()
    reviewer: Mapped[Optional["User"]] = relationship()

    review: Mapped[Optional["ReportEntryReview"]] = relationship(
        back_populates="entry",
    )
