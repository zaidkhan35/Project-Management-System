"""MFARecoveryCode table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class MFARecoveryCode(Base):
    __tablename__ = "mfa_recovery_codes"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "code_hash",
            name="uq_recovery_code",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    code_hash: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    user: Mapped["User"] = relationship()
