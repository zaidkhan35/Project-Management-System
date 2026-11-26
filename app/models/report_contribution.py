"""ReportContribution table mapping; moved without schema changes."""

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class ReportContribution(Base):
    __tablename__ = "report_contributions"

    __table_args__ = (
        UniqueConstraint(
            "senior_revision_id",
            "junior_entry_id",
            name="uq_report_contribution",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    senior_revision_id: Mapped[int] = mapped_column(
        ForeignKey("report_revisions.id"),
        index=True,
    )

    junior_entry_id: Mapped[int] = mapped_column(
        ForeignKey("report_entries.id"),
        index=True,
    )

    senior_revision: Mapped["ReportRevision"] = relationship(
        back_populates="contributions",
    )

    junior_entry: Mapped["ReportEntry"] = relationship()
