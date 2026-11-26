"""OfficeHoliday table mapping; moved without schema changes."""

from datetime import date
from sqlalchemy import Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class OfficeHoliday(Base):
    __tablename__ = "office_holidays"

    id: Mapped[int] = mapped_column(primary_key=True)

    holiday_date: Mapped[date] = mapped_column(
        Date,
        unique=True,
    )

    name: Mapped[str] = mapped_column(String(150))

    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    creator: Mapped["User"] = relationship()
