"""NotificationDelivery table mapping; moved without schema changes."""

from datetime import datetime
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Integer, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base
from .enums import DeliveryStatus, NotificationChannel


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"

    __table_args__ = (
        UniqueConstraint(
            "notification_id",
            "channel",
            "attempt_number",
            name="uq_delivery_attempt",
        ),
        CheckConstraint(
            "attempt_number >= 1",
            name="ck_delivery_attempt",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    notification_id: Mapped[int] = mapped_column(
        ForeignKey("notifications.id"),
        index=True,
    )

    channel: Mapped[NotificationChannel] = mapped_column(
        Enum(NotificationChannel),
    )

    attempt_number: Mapped[int] = mapped_column(Integer)

    status: Mapped[DeliveryStatus] = mapped_column(
        Enum(DeliveryStatus),
        default=DeliveryStatus.pending,
        server_default="pending",
    )

    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    provider_reference: Mapped[Optional[str]] = mapped_column(Text)
    error_summary: Mapped[Optional[str]] = mapped_column(Text)

    notification: Mapped["Notification"] = relationship(
        back_populates="deliveries",
    )
