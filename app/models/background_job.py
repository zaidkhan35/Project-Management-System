"""BackgroundJob table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, Enum, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from database import Base
from .enums import JobStatus


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    __table_args__ = (
        CheckConstraint(
            "attempts >= 0",
            name="ck_job_attempts",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_type: Mapped[str] = mapped_column(String(80))

    payload: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'"),
    )

    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )

    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus),
        default=JobStatus.pending,
        server_default="pending",
    )

    attempts: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )

    next_attempt_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    locked_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    deduplication_key: Mapped[str] = mapped_column(
        String(255),
        unique=True,
    )

    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )
