"""End-to-end courier lifecycle models: two-party handovers, operational exceptions, and receiver confirmation sessions."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


class CustodyHandover(Base):
    """Two-party physical handover request & acknowledgment record preventing self-confirmed custody transfers."""

    __tablename__ = "custody_handovers"
    __table_args__ = (
        Index(
            "uq_active_custody_handover_parcel_type",
            "parcel_id",
            "handover_type",
            unique=True,
            postgresql_where=text("status = 'INITIATED'"),
            sqlite_where=text("status = 'INITIATED'"),
        ),
        Index("ix_ch_org_branch_status", "organization_id", "branch_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True)
    handover_type = Column(String(48), nullable=False, index=True)
    status = Column(String(24), default="INITIATED", server_default="INITIATED", nullable=False, index=True)
    handover_code = Column(String(64), unique=True, nullable=False, index=True)
    initiated_by_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    received_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    scan_id = Column(Integer, ForeignKey("custody_scans.id", ondelete="SET NULL"), nullable=True)
    qr_verified = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    initiated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])
    manifest = relationship("LinehaulManifest", foreign_keys=[manifest_id])
    initiated_by = relationship("User", foreign_keys=[initiated_by_id])
    received_by = relationship("User", foreign_keys=[received_by_id])
    scan = relationship("CustodyScan", foreign_keys=[scan_id])


class OperationalException(Base):
    """Structured operational exception & escalation resolution record across dispatch, linehaul, and delivery."""

    __tablename__ = "operational_exceptions"
    __table_args__ = (
        Index("ix_oe_org_status_sev", "organization_id", "status", "severity"),
        Index("ix_oe_branch_status", "branch_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=True, index=True)
    manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True)
    dispatch_request_id = Column(Integer, ForeignKey("dispatch_requests.id", ondelete="SET NULL"), nullable=True)
    exception_type = Column(String(64), nullable=False, index=True)
    severity = Column(String(24), default="HIGH", server_default="HIGH", nullable=False, index=True)
    status = Column(String(24), default="OPEN", server_default="OPEN", nullable=False, index=True)
    dedup_key = Column(String(160), unique=True, nullable=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    assigned_to_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    resolved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolution_notes = Column(Text, nullable=True)
    metadata_json = Column(Text, nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    assigned_to = relationship("User", foreign_keys=[assigned_to_id])
    resolved_by = relationship("User", foreign_keys=[resolved_by_id])


class DeliveryConfirmationSession(Base):
    """Receiver-side secure delivery verification session: QR session token, keyed 6-digit OTP digest & signature integrity."""

    __tablename__ = "delivery_confirmation_sessions"
    __table_args__ = (
        Index("ix_dcs_parcel_status", "parcel_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    assignment_id = Column(Integer, ForeignKey("delivery_assignments.id", ondelete="SET NULL"), nullable=True)
    route_stop_id = Column(Integer, ForeignKey("route_stops.id", ondelete="SET NULL"), nullable=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    session_token = Column(String(128), unique=True, nullable=False, index=True)
    otp_hash = Column(String(128), nullable=True)
    otp_salt = Column(String(64), nullable=True)
    otp_sent_at = Column(DateTime(timezone=True), nullable=True)
    otp_expires_at = Column(DateTime(timezone=True), nullable=True)
    otp_resend_available_at = Column(DateTime(timezone=True), nullable=True)
    failed_attempts = Column(Integer, default=0, server_default="0", nullable=False)
    max_attempts = Column(Integer, default=5, server_default="5", nullable=False)
    is_locked = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    recipient_name = Column(String(255), nullable=True)
    signature_data = Column(Text, nullable=True)
    signature_hash = Column(String(128), nullable=True)
    photo_url = Column(Text, nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(32), default="PENDING", server_default="PENDING", nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    agent = relationship("User", foreign_keys=[agent_id])
