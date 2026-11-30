"""Notification delivery log model for SMS, WhatsApp, and email alerts."""
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database.session import Base
from app.models.enums import NotificationChannel, NotificationProvider, NotificationStatus


class NotificationRecord(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recipient_phone = Column(String(50), nullable=True, index=True)
    recipient_email = Column(String(255), nullable=True, index=True)
    channel = Column(SQLEnum(NotificationChannel), default=NotificationChannel.SMS, nullable=False)
    template_id = Column(String(100), nullable=True)
    message_body = Column(Text, nullable=False)
    status = Column(SQLEnum(NotificationStatus), default=NotificationStatus.PENDING, nullable=False, index=True)
    provider = Column(SQLEnum(NotificationProvider), default=NotificationProvider.CONSOLE, nullable=False)
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    organization = relationship("Organization")
