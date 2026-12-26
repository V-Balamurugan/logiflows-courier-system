"""Customer operations models: Address Book, Reverse Return Requests, Support Tickets, and Feedback."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


class CustomerAddress(Base):
    """Saved sender/receiver addresses in a customer's personal address book."""

    __tablename__ = "customer_addresses"
    __table_args__ = (
        Index("ix_caddr_user_active", "user_id", "is_active"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    label = Column(String(60), nullable=False)
    contact_name = Column(String(120), nullable=False)
    contact_phone = Column(String(32), nullable=False)
    address_line = Column(Text, nullable=False)
    landmark = Column(String(200), nullable=True)
    city = Column(String(100), nullable=False)
    district = Column(String(80), nullable=True)
    state = Column(String(80), default="Tamil Nadu", server_default="Tamil Nadu", nullable=False)
    pincode = Column(String(12), nullable=False)
    latitude = Column(Numeric(9, 6), nullable=True)
    longitude = Column(Numeric(9, 6), nullable=True)
    is_default_pickup = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    is_default_delivery = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    user = relationship("User", foreign_keys=[user_id])


class ReturnRequest(Base):
    """Structured Return-to-Origin (RTO) and Customer Post-Delivery Return request preserving original POD history."""

    __tablename__ = "return_requests"
    __table_args__ = (
        Index("ix_ret_org_status", "organization_id", "status"),
        Index("ix_ret_parcel_status", "parcel_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    return_code = Column(String(48), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    return_type = Column(String(32), default="CUSTOMER_RETURN", server_default="CUSTOMER_RETURN", nullable=False)
    status = Column(String(32), default="REQUESTED", server_default="REQUESTED", nullable=False, index=True)
    reason_code = Column(String(64), nullable=False)
    reason_notes = Column(Text, nullable=True)
    pickup_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    origin_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    assigned_agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reverse_manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    return_charge_inr = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    refund_amount_inr = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    refund_id = Column(Integer, ForeignKey("refunds.id", ondelete="SET NULL"), nullable=True)
    cod_reversal_required = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    original_delivery_snapshot_json = Column(Text, nullable=True)
    return_proof_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    requested_by = relationship("User", foreign_keys=[requested_by_id])
    assigned_agent = relationship("User", foreign_keys=[assigned_agent_id])
    approved_by = relationship("User", foreign_keys=[approved_by_id])


class SupportTicket(Base):
    """Customer support case linked optionally to a shipment with priority, assignment, and SLA tracking."""

    __tablename__ = "support_tickets"
    __table_args__ = (
        Index("ix_stkt_org_status_prio", "organization_id", "status", "priority"),
        Index("ix_stkt_customer_status", "customer_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    ticket_code = Column(String(48), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    category = Column(String(48), default="GENERAL", server_default="GENERAL", nullable=False, index=True)
    priority = Column(String(24), default="MEDIUM", server_default="MEDIUM", nullable=False, index=True)
    status = Column(String(24), default="OPEN", server_default="OPEN", nullable=False, index=True)
    subject = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    sla_due_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolution_summary = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    customer = relationship("User", foreign_keys=[customer_id])
    assigned_to = relationship("User", foreign_keys=[assigned_to_id])
    messages = relationship(
        "SupportTicketMessage",
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="SupportTicketMessage.created_at.asc()",
    )


class SupportTicketMessage(Base):
    """Conversation message or staff internal note inside a support ticket."""

    __tablename__ = "support_ticket_messages"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(Integer, ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    message_body = Column(Text, nullable=False)
    is_internal_note = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    attachment_url = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    ticket = relationship("SupportTicket", back_populates="messages")
    sender = relationship("User", foreign_keys=[sender_id])


class CustomerFeedback(Base):
    """Verified post-delivery customer rating and feedback with one submission per customer+parcel."""

    __tablename__ = "customer_feedback"
    __table_args__ = (
        UniqueConstraint("parcel_id", "customer_id", name="uq_feedback_parcel_customer"),
        CheckConstraint("delivery_rating >= 1 AND delivery_rating <= 5", name="ck_fb_delivery_rating_range"),
        CheckConstraint("service_rating >= 1 AND service_rating <= 5", name="ck_fb_service_rating_range"),
        Index("ix_fb_org_mod", "organization_id", "moderation_status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    delivery_rating = Column(Integer, nullable=False)
    service_rating = Column(Integer, nullable=False)
    comments = Column(Text, nullable=True)
    moderation_status = Column(String(24), default="PUBLISHED", server_default="PUBLISHED", nullable=False)
    moderated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    moderation_notes = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    customer = relationship("User", foreign_keys=[customer_id])
