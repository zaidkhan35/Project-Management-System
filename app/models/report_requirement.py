"""ReportRequirement table mapping; moved without schema changes."""

from datetime import date, datetime
from typing import Optional
from sqlalchemy import CheckConstraint, Date, DateTime, Enum, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import RequirementState


class ReportRequirement(Base):
    __tablename__ = "report_requirements"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "work_date",
            name="uq_report_requirement",
        ),
        CheckConstraint(
            "leave_request_id IS NULL OR holiday_id IS NULL",
            name="ck_exemption_one_source",
        ),
        CheckConstraint(
            "(requirement_state = 'required' "
            "AND exemption_reason IS NULL "
            "AND leave_request_id IS NULL "
            "AND holiday_id IS NULL) OR "
            "(requirement_state = 'exempt' "
            "AND exemption_reason IS NOT NULL "
            "AND length(trim(exemption_reason)) > 0)",
            name="ck_report_exemption",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    work_date: Mapped[date] = mapped_column(
        Date,
        index=True,
    )

    due_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    requirement_state: Mapped[RequirementState] = mapped_column(
        Enum(RequirementState),
        default=RequirementState.required,
        server_default="required",
    )

    # Generic explanation only, such as "approved leave".
    # Never copy the employee's private leave reason here.
    exemption_reason: Mapped[Optional[str]] = mapped_column(
        String(200),
    )

    leave_request_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("leave_requests.id"),
    )

    holiday_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("office_holidays.id"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship()

    leave_request: Mapped[Optional["LeaveRequest"]] = relationship()
    holiday: Mapped[Optional["OfficeHoliday"]] = relationship()

    report: Mapped[Optional["DailyReport"]] = relationship(
        back_populates="requirement",
    )
