from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import Boolean, Column, Index, Integer, Numeric, String, Float, DateTime, ForeignKey, Enum as SQLEnum, Text, text
from sqlalchemy.orm import relationship
from app.database.session import Base
from app.models.enums import (
    CoordinateSource,
    CoordinateVerificationStatus,
    ParcelStatus,
    PaymentStatus,
    ServiceType,
)


class Parcel(Base):
    __tablename__ = "parcels"
    __table_args__ = (
        Index("ix_parcels_booking_org_created", "booking_organization_id", "created_at"),
        Index("ix_parcels_owner_org_status_created", "current_owner_organization_id", "delivery_status", "created_at"),
        Index("ix_parcels_sender_district_status_created", "sender_district", "delivery_status", "created_at"),
        Index("ix_parcels_sender_district_created", "sender_district", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tracking_number = Column(String(50), unique=True, index=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    origin_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    dest_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    booking_organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True)
    current_owner_organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True)

    # Sender Information
    sender_name = Column(String(255), nullable=False)
    sender_phone = Column(String(50), nullable=False)
    sender_email = Column(String(255), nullable=True)
    sender_address = Column(Text, nullable=False)
    sender_city = Column(String(100), nullable=False)
    sender_state = Column(String(100), nullable=False)
    sender_pincode = Column(String(20), nullable=False)

    # Receiver Information
    receiver_name = Column(String(255), nullable=False)
    receiver_phone = Column(String(50), nullable=False)
    receiver_email = Column(String(255), nullable=True)
    receiver_address = Column(Text, nullable=False)
    receiver_city = Column(String(100), nullable=False)
    receiver_state = Column(String(100), nullable=False)
    receiver_pincode = Column(String(20), nullable=False)
    origin_latitude = Column(Float, nullable=True)
    origin_longitude = Column(Float, nullable=True)
    dest_latitude = Column(Float, nullable=True)
    dest_longitude = Column(Float, nullable=True)
    sender_normalized_address = Column(Text, nullable=True)
    receiver_normalized_address = Column(Text, nullable=True)
    origin_coordinate_source = Column(
        SQLEnum(CoordinateSource), default=CoordinateSource.BRANCH_VICINITY_ESTIMATE, nullable=False
    )
    origin_confidence = Column(Float, nullable=True)
    origin_verification_status = Column(
        SQLEnum(CoordinateVerificationStatus),
        default=CoordinateVerificationStatus.UNVERIFIED,
        nullable=False,
    )
    origin_last_verified_at = Column(DateTime, nullable=True)
    dest_coordinate_source = Column(
        SQLEnum(CoordinateSource), default=CoordinateSource.BRANCH_VICINITY_ESTIMATE, nullable=False
    )
    dest_confidence = Column(Float, nullable=True)
    dest_verification_status = Column(
        SQLEnum(CoordinateVerificationStatus),
        default=CoordinateVerificationStatus.UNVERIFIED,
        nullable=False,
    )
    dest_last_verified_at = Column(DateTime, nullable=True)

    # Physical Attributes
    weight_kg = Column(Float, nullable=False)
    length_cm = Column(Float, nullable=False)
    width_cm = Column(Float, nullable=False)
    height_cm = Column(Float, nullable=False)
    volumetric_weight_kg = Column(Float, nullable=False)

    # Logistics & Service
    service_type = Column(SQLEnum(ServiceType), default=ServiceType.STANDARD, nullable=False)
    base_charge = Column(Float, default=50.0, nullable=False)
    weight_charge = Column(Float, default=0.0, nullable=False)
    service_charge = Column(Float, default=0.0, nullable=False)
    tax_amount = Column(Float, default=0.0, nullable=False)
    total_charge = Column(Float, nullable=False)
    payment_status = Column(SQLEnum(PaymentStatus), default=PaymentStatus.PENDING, nullable=False)
    payment_method = Column(String(50), nullable=True)
    transaction_reference = Column(String(100), nullable=True)
    paid_at = Column(DateTime, nullable=True)
    quotation_id = Column(
        Integer, ForeignKey("quotations.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_quotation"), nullable=True, index=True
    )
    tariff_version_id = Column(
        Integer, ForeignKey("tariff_versions.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_tariff_version"), nullable=True
    )
    payment_method_preference = Column(String(40), default="ONLINE", server_default="ONLINE", nullable=False)
    is_cod = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    cod_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    cod_service_fee = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    cgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    sgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    igst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    dispatch_held_for_payment = Column(Boolean, default=False, server_default=text("false"), nullable=False)

    # Current Status & Tracking
    delivery_status = Column(SQLEnum(ParcelStatus), default=ParcelStatus.BOOKED, nullable=False, index=True)
    version_id = Column(Integer, default=1, nullable=False)
    current_location = Column(String(255), nullable=True)
    current_custodian_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_custodian"), nullable=True
    )
    current_branch_id = Column(
        Integer, ForeignKey("branches.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_curr_branch"), nullable=True
    )
    current_vehicle_id = Column(
        Integer, ForeignKey("vehicles.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_curr_vehicle"), nullable=True
    )
    parcel_category = Column(String(50), nullable=True)
    priority = Column(String(32), default="NORMAL", server_default="NORMAL", nullable=False)
    sender_district = Column(String(100), nullable=True)
    receiver_district = Column(String(100), nullable=True)
    pickup_window_start = Column(DateTime, nullable=True)
    pickup_window_end = Column(DateTime, nullable=True)
    delivery_window_start = Column(DateTime, nullable=True)
    delivery_window_end = Column(DateTime, nullable=True)
    special_instructions = Column(String(500), nullable=True)
    location_confirmed = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    direct_delivery_authorized = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    direct_delivery_reason = Column(String(255), nullable=True)
    review_status = Column(String(32), default="PENDING_REVIEW", server_default="PENDING_REVIEW", nullable=False, index=True)
    reviewed_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_reviewed_by"), nullable=True
    )
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    approved_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_approved_by"), nullable=True
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)
    review_notes = Column(Text, nullable=True)
    shipment_plan_confirmed = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    origin_hub_id = Column(
        Integer, ForeignKey("branches.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_origin_hub"), nullable=True
    )
    dest_hub_id = Column(
        Integer, ForeignKey("branches.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_dest_hub"), nullable=True
    )
    sorted_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_sorted_by"), nullable=True
    )
    sorted_at = Column(DateTime(timezone=True), nullable=True)
    origin_received_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_origin_received_by"), nullable=True
    )
    origin_received_at = Column(DateTime(timezone=True), nullable=True)
    dest_received_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_parcels_dest_received_by"), nullable=True
    )
    dest_received_at = Column(DateTime(timezone=True), nullable=True)
    pickup_otp_hash = Column(String(128), nullable=True)
    pickup_otp_salt = Column(String(64), nullable=True)
    pickup_otp_expires_at = Column(DateTime(timezone=True), nullable=True)
    pickup_otp_attempts = Column(Integer, default=0, server_default="0", nullable=False)
    pickup_otp_verified_at = Column(DateTime(timezone=True), nullable=True)
    pickup_otp_locked_until = Column(DateTime(timezone=True), nullable=True)
    pickup_verified_weight_kg = Column(Float, nullable=True)
    pickup_condition_notes = Column(String(500), nullable=True)
    delivery_zone_key = Column(String(64), nullable=True, index=True)
    qr_code_data = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    booking_date = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    expected_delivery_date = Column(DateTime, nullable=True)
    actual_delivery_date = Column(DateTime, nullable=True)
    cancellation_reason = Column(String(500), nullable=True)
    source_type = Column(String(40), default="VERIFIED_OPERATIONAL", server_default="VERIFIED_OPERATIONAL", nullable=False)
    source_reference = Column(String(255), nullable=True)
    verification_status = Column(String(32), default="VERIFIED", server_default="VERIFIED", nullable=False)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    customer = relationship("User", back_populates="booked_parcels", foreign_keys=[customer_id])
    origin_branch = relationship("Branch", foreign_keys=[origin_branch_id], back_populates="origin_parcels")
    dest_branch = relationship("Branch", foreign_keys=[dest_branch_id], back_populates="dest_parcels")
    tracking_history = relationship("TrackingHistory", back_populates="parcel", cascade="all, delete-orphan", order_by="TrackingHistory.created_at.asc()")
    custody_scans = relationship("CustodyScan", back_populates="parcel", cascade="all, delete-orphan", order_by="CustodyScan.created_at.desc()")
    assignments = relationship("DeliveryAssignment", back_populates="parcel", cascade="all, delete-orphan")
    route_stops = relationship("RouteStop", back_populates="parcel")

