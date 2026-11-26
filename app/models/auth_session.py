"""AuthSession table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    __table_args__ = (
        CheckConstraint(
            "expires_at > created_at",
            name="ck_session_expiry",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    token_hash: Mapped[str] = mapped_column(
        Text,
        unique=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
    )

    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    user: Mapped["User"] = relationship()
