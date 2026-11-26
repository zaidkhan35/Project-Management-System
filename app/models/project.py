"""Project table mapping; moved without schema changes."""

from datetime import date, datetime
from typing import List, Optional
from sqlalchemy import CheckConstraint, Date, DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import ProjectStatus


class Project(Base):
    __tablename__ = "projects"

    __table_args__ = (
        CheckConstraint(
            "target_end_date >= start_date",
            name="ck_project_dates",
        ),
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_project_name",
        ),
        CheckConstraint(
            "(status = 'archived' AND archived_at IS NOT NULL) OR "
            "(status <> 'archived' AND archived_at IS NULL)",
            name="ck_project_archive",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)

    start_date: Mapped[date] = mapped_column(Date)
    target_end_date: Mapped[date] = mapped_column(Date)

    status: Mapped[ProjectStatus] = mapped_column(
        Enum(ProjectStatus),
        default=ProjectStatus.planned,
        server_default="planned",
    )

    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    archived_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    creator: Mapped["User"] = relationship(
        foreign_keys=[created_by],
    )

    memberships: Mapped[List["ProjectMembership"]] = relationship(
        back_populates="project",
    )

    # Only main tasks directly reference the project.
    main_tasks: Mapped[List["Task"]] = relationship(
        back_populates="project",
    )
