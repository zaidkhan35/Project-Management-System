"""ReportEntryReview table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, Enum, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import ReviewDecision


class ReportEntryReview(Base):
    __tablename__ = "report_entry_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)

    entry_id: Mapped[int] = mapped_column(
        ForeignKey("report_entries.id"),
        unique=True,
    )

    reviewer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    decision: Mapped[ReviewDecision] = mapped_column(
    Enum(
        ReviewDecision,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
    ),
   )

    feedback: Mapped[Optional[str]] = mapped_column(Text)

    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    entry: Mapped["ReportEntry"] = relationship(
        back_populates="review",
    )

    reviewer: Mapped["User"] = relationship()
