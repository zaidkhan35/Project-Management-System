"""MFACredential table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class MFACredential(Base):
    __tablename__ = "mfa_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        unique=True,
    )

    # Encrypted using a key stored outside the database.
    # An authenticator secret needs encryption, not hashing.
    secret_ciphertext: Mapped[str] = mapped_column(Text)

    confirmed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship()
