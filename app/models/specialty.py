"""Specialty table and its case-insensitive unique name index."""

from typing import TYPE_CHECKING, List

from sqlalchemy import CheckConstraint, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base
if TYPE_CHECKING:
    from .user import User

class Specialty(Base):
    __tablename__ = "specialties"

    __table_args__ = (
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_specialty_name",
        ),

        # Match the expression reported by the existing database.
        # Prevent duplicate names that differ only by case
        # or surrounding spaces.
        Index(
            "uq_specialty_name",
            text("lower(TRIM(BOTH FROM name))"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    name: Mapped[str] = mapped_column(
        String(100),
    )

    is_active: Mapped[bool] = mapped_column(
        default=True,
        server_default=text("true"),
    )

    users: Mapped[List["User"]] = relationship(
        back_populates="specialty",
    )