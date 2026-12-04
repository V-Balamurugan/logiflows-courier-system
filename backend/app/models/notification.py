"""Notification delivery log model for SMS, WhatsApp, email, and persistent in-app alerts."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Enum as SQLEnum, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import relationship

from app.database.session import Base
from app.models.enums import NotificationChannel, NotificationProvider, NotificationStatus


class NotificationRecord(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notif_user_unread_created", "target_user_id", "is_read", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE", name="fk_notif_target_user"), nullable=True, index=True
    )
    branch_id = Column(
        Integer, ForeignKey("branches.id", ondelete="SET NULL", name="fk_notif_branch"), nullable=True, index=True
    )
    parcel_id = Column(
        Integer, ForeignKey("parcels.id", ondelete="CASCADE", name="fk_notif_parcel"), nullable=True, index=True
    )
    recipient_phone = Column(String(50), nullable=True, index=True)
    recipient_email = Column(String(255), nullable=True, index=True)
    channel = Column(SQLEnum(NotificationChannel), default=NotificationChannel.SMS, nullable=False)
    category = Column(String(64), default="GENERAL", server_default="GENERAL", nullable=False, index=True)
    severity = Column(String(24), default="INFO", server_default="INFO", nullable=False)
    title = Column(String(200), nullable=True)
    template_id = Column(String(100), nullable=True)
    message_body = Column(Text, nullable=False)
    action_url = Column(String(255), nullable=True)
    dedup_key = Column(String(160), unique=True, nullable=True, index=True)
    is_read = Column(Boolean, default=False, server_default=text("false"), nullable=False, index=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    metadata_json = Column(Text, nullable=True)
    status = Column(SQLEnum(NotificationStatus), default=NotificationStatus.PENDING, nullable=False, index=True)
    provider = Column(SQLEnum(NotificationProvider), default=NotificationProvider.CONSOLE, nullable=False)
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    organization = relationship("Organization")
    target_user = relationship("User", foreign_keys=[target_user_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    parcel = relationship("Parcel", foreign_keys=[parcel_id])
