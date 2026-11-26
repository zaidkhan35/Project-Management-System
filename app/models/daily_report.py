"""DailyReport table mapping; moved without schema changes."""

from typing import List
from sqlalchemy import Enum, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import ReportType


class DailyReport(Base):
    __tablename__ = "daily_reports"

    id: Mapped[int] = mapped_column(primary_key=True)

    requirement_id: Mapped[int] = mapped_column(
        ForeignKey("report_requirements.id"),
        unique=True,
    )

    # Historical workflow type.
    # A later promotion does not change an old report's type.
    report_type: Mapped[ReportType] = mapped_column(
        Enum(ReportType),
    )

    requirement: Mapped["ReportRequirement"] = relationship(
        back_populates="report",
    )

    revisions: Mapped[List["ReportRevision"]] = relationship(
        back_populates="report",
        order_by="ReportRevision.version_number",
    )
