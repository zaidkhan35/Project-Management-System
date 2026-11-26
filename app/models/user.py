"""User table mapping; moved without schema changes."""

from datetime import datetime
from typing import List, Optional
from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import Seniority, UserRole


class User(Base):
    __tablename__ = "users"

    __table_args__ = (
        CheckConstraint(
            "role <> 'employee' OR "
            "(seniority IS NOT NULL AND specialty_id IS NOT NULL)",
            name="ck_employee_profile",
        ),
        CheckConstraint(
            "email = lower(trim(email))",
            name="ck_email_canonical",
        ),
        CheckConstraint(
            "length(trim(full_name)) > 0",
            name="ck_user_name",
        ),
        CheckConstraint(
            "NOT is_active OR "
            "(password_hash IS NOT NULL AND length(password_hash) > 0)",
            name="ck_active_user_password",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(254), unique=True)

    # NULL until an invited, inactive account sets a password.
    password_hash: Mapped[Optional[str]] = mapped_column(Text)

    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole),
        default=UserRole.employee,
        server_default="employee",
    )

    seniority: Mapped[Optional[Seniority]] = mapped_column(
        Enum(Seniority),
    )

    specialty_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("specialties.id"),
        index=True,
    )

    # Invitation acceptance activates the account.
    is_active: Mapped[bool] = mapped_column(
        default=False,
        server_default=text("false"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    specialty: Mapped[Optional["Specialty"]] = relationship(
        back_populates="users",
    )

    memberships: Mapped[List["ProjectMembership"]] = relationship(
        back_populates="user",
        foreign_keys="ProjectMembership.user_id",
    )
