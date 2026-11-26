"""ProjectMembership table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class ProjectMembership(Base):
    __tablename__ = "project_memberships"

    __table_args__ = (
        CheckConstraint(
            "left_at IS NULL OR left_at > joined_at",
            name="ck_membership_dates",
        ),
        UniqueConstraint(
            "project_id",
            "user_id",
            "joined_at",
            name="uq_membership_start",
        ),
        Index(
            "uq_active_membership",
            "project_id",
            "user_id",
            unique=True,
            postgresql_where=text("left_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id"),
        index=True,
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    assigned_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    left_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    project: Mapped["Project"] = relationship(
        back_populates="memberships",
    )

    user: Mapped["User"] = relationship(
        back_populates="memberships",
        foreign_keys=[user_id],
    )

    assigner: Mapped["User"] = relationship(
        foreign_keys=[assigned_by],
    )
