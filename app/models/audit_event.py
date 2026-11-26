"""AuditEvent table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class AuditEvent(Base):
    __tablename__ = "audit_events"

    __table_args__ = (
        Index(
            "ix_audit_record",
            "record_type",
            "record_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    actor_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id"),
    )

    action: Mapped[str] = mapped_column(String(100))
    record_type: Mapped[str] = mapped_column(String(80))

    # Historical identifier, deliberately not a foreign key.
    record_id: Mapped[int] = mapped_column(Integer)

    change_summary: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    actor: Mapped[Optional["User"]] = relationship()
