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
        Index("ix_notif_status_retry", "status", "next_retry_at"),
        Index("ix_notif_org_cat_created", "organization_id", "category", "created_at"),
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
    related_assignment_id = Column(
        Integer, ForeignKey("delivery_assignments.id", ondelete="SET NULL", name="fk_notif_assignment"), nullable=True, index=True
    )
    recipient_phone = Column(String(50), nullable=True, index=True)
    recipient_email = Column(String(255), nullable=True, index=True)
    channel = Column(SQLEnum(NotificationChannel), default=NotificationChannel.SMS, nullable=False)
    category = Column(String(64), default="GENERAL", server_default="GENERAL", nullable=False, index=True)
    severity = Column(String(24), default="INFO", server_default="INFO", nullable=False)
    language = Column(String(8), default="en", server_default="en", nullable=False)
    title = Column(String(200), nullable=True)
    template_id = Column(String(100), nullable=True)
    template_version = Column(Integer, default=1, server_default="1", nullable=False)
    template_params_json = Column(Text, nullable=True)
    message_body = Column(Text, nullable=False)
    action_url = Column(String(255), nullable=True)
    dedup_key = Column(String(160), unique=True, nullable=True, index=True)
    is_read = Column(Boolean, default=False, server_default=text("false"), nullable=False, index=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    metadata_json = Column(Text, nullable=True)
    status = Column(SQLEnum(NotificationStatus), default=NotificationStatus.PENDING, nullable=False, index=True)
    provider = Column(SQLEnum(NotificationProvider), default=NotificationProvider.CONSOLE, nullable=False)
    provider_message_id = Column(String(160), nullable=True, index=True)
    attempt_count = Column(Integer, default=0, server_default="0", nullable=False)
    max_attempts = Column(Integer, default=4, server_default="4", nullable=False)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
    next_retry_at = Column(DateTime(timezone=True), nullable=True, index=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    dead_lettered_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    organization = relationship("Organization")
    target_user = relationship("User", foreign_keys=[target_user_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    parcel = relationship("Parcel", foreign_keys=[parcel_id])
