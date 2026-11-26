"""ReportRevision table mapping; moved without schema changes."""

from datetime import datetime
from typing import List, Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class ReportRevision(Base):
    __tablename__ = "report_revisions"

    __table_args__ = (
        UniqueConstraint(
            "report_id",
            "version_number",
            name="uq_report_version",
        ),
        CheckConstraint(
            "version_number >= 1",
            name="ck_report_version",
        ),
        CheckConstraint(
            "submitted_at IS NULL OR submitted_at >= created_at",
            name="ck_revision_submission_time",
        ),
        CheckConstraint(
            "(reopened_by IS NULL AND reopen_reason IS NULL) OR "
            "(reopened_by IS NOT NULL AND reopen_reason IS NOT NULL "
            "AND length(trim(reopen_reason)) > 0)",
            name="ck_revision_reopening",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    report_id: Mapped[int] = mapped_column(
        ForeignKey("daily_reports.id"),
        index=True,
    )

    version_number: Mapped[int] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    # NULL means draft.
    submitted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    reopened_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"),
    )

    reopen_reason: Mapped[Optional[str]] = mapped_column(Text)

    report: Mapped["DailyReport"] = relationship(
        back_populates="revisions",
    )

    reopening_manager: Mapped[Optional["User"]] = relationship()

    entries: Mapped[List["ReportEntry"]] = relationship(
        back_populates="revision",
    )

    contributions: Mapped[List["ReportContribution"]] = relationship(
        back_populates="senior_revision",
    )
