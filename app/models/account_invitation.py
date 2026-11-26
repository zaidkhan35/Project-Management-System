"""AccountInvitation table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class AccountInvitation(Base):
    __tablename__ = "account_invitations"

    __table_args__ = (
        CheckConstraint(
            "expires_at > created_at",
            name="ck_invitation_expiry",
        ),
        CheckConstraint(
            "accepted_at IS NULL OR revoked_at IS NULL",
            name="ck_invitation_end",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    invited_by: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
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

    accepted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    user: Mapped["User"] = relationship(
        foreign_keys=[user_id],
    )

    inviter: Mapped["User"] = relationship(
        foreign_keys=[invited_by],
    )
