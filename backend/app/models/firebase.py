"""SQLAlchemy models for Firebase Cloud Messaging device tokens and authorized Realtime GPS sessions."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import relationship

from app.database.session import Base


class FCMDeviceToken(Base):
    """Registered FCM Web/Mobile push tokens owned exclusively by an authenticated PostgreSQL user."""

    __tablename__ = "fcm_device_tokens"
    __table_args__ = (
        Index("ix_fcm_user_active", "user_id", "is_active"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True)
    token = Column(String(512), unique=True, nullable=False, index=True)
    device_platform = Column(String(24), default="WEB", server_default="WEB", nullable=False)
    device_label = Column(String(120), nullable=True)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    user = relationship("User", foreign_keys=[user_id])


class FirebaseTrackingSession(Base):
    """
    PostgreSQL-authoritative active delivery GPS session backing Firebase Realtime Database subscriptions.
    Access to RTDB `/active_tracking/{organization_id}/{session_key}` is scoped to this session and
    revoked automatically when delivery completes, expires, or the agent/customer session ends.
    """

    __tablename__ = "firebase_tracking_sessions"
    __table_args__ = (
        Index("ix_fb_track_route_status", "route_id", "status"),
        Index("ix_fb_track_org_status", "organization_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    session_key = Column(String(96), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    route_id = Column(Integer, ForeignKey("delivery_routes.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True, index=True)
    tracking_number = Column(String(64), nullable=True, index=True)
    agent_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    firebase_agent_uid = Column(String(128), nullable=True, index=True)
    customer_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    firebase_customer_uid = Column(String(128), nullable=True)
    status = Column(String(24), default="ACTIVE", server_default="ACTIVE", nullable=False, index=True)
    rtdb_path = Column(String(255), nullable=False)
    update_interval_seconds = Column(Integer, default=30, server_default="30", nullable=False)
    is_simulated = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    last_ping_at = Column(DateTime(timezone=True), nullable=True)
    last_latitude = Column(Float, nullable=True)
    last_longitude = Column(Float, nullable=True)
    last_accuracy_m = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    route = relationship("DeliveryRoute", foreign_keys=[route_id])
    agent = relationship("User", foreign_keys=[agent_user_id])
    customer = relationship("User", foreign_keys=[customer_user_id])
