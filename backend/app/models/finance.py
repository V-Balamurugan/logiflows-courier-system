"""Phase 18 models for tariffs, quotations, payments, webhooks, cash/COD, double-entry ledger, refunds, expenses, settlements & reconciliation."""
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


class TaxConfiguration(Base):
    """Organization-scoped GST / HSN tax configuration with effective date validity."""

    __tablename__ = "tax_configurations"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    gst_registered = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    legal_entity_name = Column(String(255), nullable=False)
    legal_entity_address = Column(Text, nullable=True)
    seller_gstin = Column(String(32), nullable=True)
    place_of_supply_state = Column(String(100), default="Tamil Nadu", server_default="Tamil Nadu", nullable=False)
    hsn_sac_code = Column(String(16), default="996812", server_default="996812", nullable=False)
    cgst_rate_pct = Column(Numeric(5, 2), default=Decimal("9.00"), server_default="9.00", nullable=False)
    sgst_rate_pct = Column(Numeric(5, 2), default=Decimal("9.00"), server_default="9.00", nullable=False)
    igst_rate_pct = Column(Numeric(5, 2), default=Decimal("18.00"), server_default="18.00", nullable=False)
    default_tax_rate_pct = Column(Numeric(5, 2), default=Decimal("18.00"), server_default="18.00", nullable=False)
    is_tax_exempt = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    exempt_categories_json = Column(Text, nullable=True)
    effective_from = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    effective_to = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class TariffPolicy(Base):
    """Per-company configurable courier tariff policy."""

    __tablename__ = "tariff_policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "code", name="uq_tariff_policy_org_code"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(64), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    service_type = Column(String(32), nullable=False, index=True)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    versions = relationship("TariffVersion", back_populates="policy", cascade="all, delete-orphan")


class TariffVersion(Base):
    """Immutable versioned rate schedule so existing quotations and bookings retain historical rates."""

    __tablename__ = "tariff_versions"
    __table_args__ = (
        UniqueConstraint("tariff_policy_id", "version_number", name="uq_tariff_version_num"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tariff_policy_id = Column(Integer, ForeignKey("tariff_policies.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = Column(Integer, default=1, server_default="1", nullable=False)
    base_charge = Column(Numeric(12, 2), default=Decimal("50.00"), server_default="50.00", nullable=False)
    minimum_charge = Column(Numeric(12, 2), default=Decimal("50.00"), server_default="50.00", nullable=False)
    per_km_rate = Column(Numeric(10, 2), default=Decimal("1.50"), server_default="1.50", nullable=False)
    per_kg_rate = Column(Numeric(10, 2), default=Decimal("25.00"), server_default="25.00", nullable=False)
    volumetric_divisor = Column(Integer, default=5000, server_default="5000", nullable=False)
    local_multiplier = Column(Numeric(6, 3), default=Decimal("1.000"), server_default="1.000", nullable=False)
    interdistrict_multiplier = Column(Numeric(6, 3), default=Decimal("1.150"), server_default="1.150", nullable=False)
    express_surcharge = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    fragile_surcharge = Column(Numeric(12, 2), default=Decimal("25.00"), server_default="25.00", nullable=False)
    remote_area_surcharge = Column(Numeric(12, 2), default=Decimal("30.00"), server_default="30.00", nullable=False)
    handling_fee = Column(Numeric(12, 2), default=Decimal("10.00"), server_default="10.00", nullable=False)
    pickup_fee = Column(Numeric(12, 2), default=Decimal("15.00"), server_default="15.00", nullable=False)
    cod_fee_flat = Column(Numeric(12, 2), default=Decimal("25.00"), server_default="25.00", nullable=False)
    cod_fee_pct = Column(Numeric(6, 3), default=Decimal("1.500"), server_default="1.500", nullable=False)
    discount_pct = Column(Numeric(6, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    max_discount_inr = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    estimated_sla_days = Column(Integer, default=3, server_default="3", nullable=False)
    tax_configuration_id = Column(Integer, ForeignKey("tax_configurations.id", ondelete="SET NULL"), nullable=True)
    effective_from = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    effective_to = Column(DateTime(timezone=True), nullable=True)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    notes = Column(Text, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    policy = relationship("TariffPolicy", back_populates="versions")


class Quotation(Base):
    """Persistent, server-calculated, expiring price quotation locked at booking acceptance."""

    __tablename__ = "quotations"
    __table_args__ = (
        Index("ix_quotations_org_status_exp", "organization_id", "status", "expires_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    quotation_number = Column(String(64), unique=True, nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    origin_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    dest_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    tariff_version_id = Column(Integer, ForeignKey("tariff_versions.id", ondelete="SET NULL"), nullable=True)
    service_type = Column(String(32), nullable=False)
    parcel_category = Column(String(50), default="GENERAL", server_default="GENERAL", nullable=False)
    sender_city = Column(String(100), nullable=True)
    sender_district = Column(String(100), nullable=True)
    receiver_city = Column(String(100), nullable=True)
    receiver_district = Column(String(100), nullable=True)
    origin_latitude = Column(Numeric(10, 6), nullable=True)
    origin_longitude = Column(Numeric(10, 6), nullable=True)
    dest_latitude = Column(Numeric(10, 6), nullable=True)
    dest_longitude = Column(Numeric(10, 6), nullable=True)
    actual_weight_kg = Column(Numeric(10, 3), nullable=False)
    length_cm = Column(Numeric(10, 2), nullable=False)
    width_cm = Column(Numeric(10, 2), nullable=False)
    height_cm = Column(Numeric(10, 2), nullable=False)
    volumetric_weight_kg = Column(Numeric(10, 3), nullable=False)
    chargeable_weight_kg = Column(Numeric(10, 3), nullable=False)
    distance_km = Column(Numeric(10, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    distance_provider = Column(String(40), default="OSRM", server_default="OSRM", nullable=False)
    distance_is_estimated = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    estimated_transit_minutes = Column(Integer, default=180, server_default="180", nullable=False)
    estimated_delivery_days = Column(Integer, default=3, server_default="3", nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    base_charge = Column(Numeric(12, 2), nullable=False)
    distance_charge = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    weight_charge = Column(Numeric(12, 2), nullable=False)
    service_surcharge = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    handling_surcharge = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    cod_fee = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    additional_charges = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    taxable_amount = Column(Numeric(12, 2), nullable=False)
    cgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    sgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    igst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(12, 2), nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    is_cod = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    cod_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    payment_method_preference = Column(String(40), default="ONLINE", server_default="ONLINE", nullable=False)
    status = Column(String(24), default="ACTIVE", server_default="ACTIVE", nullable=False, index=True)
    pricing_breakdown_json = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL", use_alter=True, name="fk_quotations_parcel"), nullable=True, index=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    line_items = relationship("QuotationLineItem", back_populates="quotation", cascade="all, delete-orphan")


class QuotationLineItem(Base):
    """Explainable quotation cost component line item."""

    __tablename__ = "quotation_line_items"

    id = Column(Integer, primary_key=True, index=True)
    quotation_id = Column(Integer, ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False, index=True)
    item_code = Column(String(40), nullable=False)
    description = Column(String(255), nullable=False)
    quantity = Column(Numeric(10, 3), default=Decimal("1.000"), server_default="1.000", nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    is_taxable = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    sort_order = Column(Integer, default=0, server_default="0", nullable=False)

    quotation = relationship("Quotation", back_populates="line_items")


class Payment(Base):
    """Authoritative financial payment record separated from physical parcel custody transitions."""

    __tablename__ = "payments"
    __table_args__ = (
        Index("ix_payments_org_status_created", "organization_id", "status", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    payment_ref = Column(String(64), unique=True, nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    quotation_id = Column(Integer, ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    provider = Column(String(40), nullable=False, index=True)
    payment_method = Column(String(40), nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    expected_amount = Column(Numeric(12, 2), nullable=False)
    authorized_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    captured_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    refunded_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    provider_order_id = Column(String(128), nullable=True, index=True)
    provider_payment_id = Column(String(128), nullable=True, index=True)
    status = Column(String(32), default="CREATED", server_default="CREATED", nullable=False, index=True)
    checkout_url = Column(Text, nullable=True)
    failure_reason = Column(String(500), nullable=True)
    idempotency_key = Column(String(128), unique=True, nullable=True, index=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    authorized_at = Column(DateTime(timezone=True), nullable=True)
    captured_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    attempts = relationship("PaymentAttempt", back_populates="payment", cascade="all, delete-orphan")


class PaymentAttempt(Base):
    """Per-attempt audit trail for payment creation, verification, failure, or cancellation."""

    __tablename__ = "payment_attempts"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_number = Column(Integer, default=1, server_default="1", nullable=False)
    provider = Column(String(40), nullable=False)
    payment_method = Column(String(40), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    status = Column(String(32), nullable=False)
    provider_reference = Column(String(128), nullable=True)
    error_code = Column(String(64), nullable=True)
    error_message = Column(String(500), nullable=True)
    raw_status = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    payment = relationship("Payment", back_populates="attempts")


class PaymentProviderEvent(Base):
    """Replay-protected inbound payment webhook log with unique provider event ID constraint."""

    __tablename__ = "payment_provider_events"
    __table_args__ = (
        UniqueConstraint("provider", "external_event_id", name="uq_payment_provider_event"),
    )

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String(40), nullable=False, index=True)
    external_event_id = Column(String(128), nullable=False, index=True)
    event_type = Column(String(80), nullable=False)
    payment_id = Column(Integer, ForeignKey("payments.id", ondelete="SET NULL"), nullable=True, index=True)
    signature_valid = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    payload_json = Column(Text, nullable=False)
    processing_status = Column(String(32), default="RECEIVED", server_default="RECEIVED", nullable=False, index=True)
    error_message = Column(String(500), nullable=True)
    received_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    processed_at = Column(DateTime(timezone=True), nullable=True)


class PaymentProviderHealth(Base):
    """Circuit breaker & availability metrics per payment provider."""

    __tablename__ = "payment_provider_health"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String(40), unique=True, nullable=False, index=True)
    consecutive_failures = Column(Integer, default=0, server_default="0", nullable=False)
    circuit_open_until = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(String(500), nullable=True)
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_failure_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class CashRemittance(Base):
    """Two-party handover record when a courier remits collected shipping cash or COD to a branch."""

    __tablename__ = "cash_remittances"

    id = Column(Integer, primary_key=True, index=True)
    remittance_ref = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    received_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    declared_shipping_cash = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    declared_cod_cash = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    declared_total = Column(Numeric(12, 2), nullable=False)
    verified_total = Column(Numeric(12, 2), nullable=True)
    variance_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    status = Column(String(32), default="SUBMITTED", server_default="SUBMITTED", nullable=False, index=True)
    discrepancy_notes = Column(Text, nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    submitted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)


class CashCollection(Base):
    """Physical cash collection for courier shipping charges (distinct from merchant COD goods amounts)."""

    __tablename__ = "cash_collections"

    id = Column(Integer, primary_key=True, index=True)
    collection_ref = Column(String(64), unique=True, nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    collected_by_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    collection_stage = Column(String(24), default="DELIVERY", server_default="DELIVERY", nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    expected_shipping_amount = Column(Numeric(12, 2), nullable=False)
    collected_shipping_amount = Column(Numeric(12, 2), nullable=False)
    receipt_number = Column(String(64), unique=True, nullable=False)
    status = Column(String(32), default="COLLECTED", server_default="COLLECTED", nullable=False, index=True)
    remittance_id = Column(Integer, ForeignKey("cash_remittances.id", ondelete="SET NULL"), nullable=True, index=True)
    notes = Column(String(500), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    collected_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class CODCollection(Base):
    """Merchant Cash-on-Delivery collection tracking merchant goods liability separately from shipping revenue."""

    __tablename__ = "cod_collections"

    id = Column(Integer, primary_key=True, index=True)
    cod_ref = Column(String(64), unique=True, nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    collected_by_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    expected_merchant_cod_amount = Column(Numeric(12, 2), nullable=False)
    collected_merchant_cod_amount = Column(Numeric(12, 2), nullable=False)
    expected_shipping_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    collected_shipping_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    payment_mode = Column(String(24), default="CASH", server_default="CASH", nullable=False)
    receipt_number = Column(String(64), unique=True, nullable=False)
    status = Column(String(32), default="COLLECTED", server_default="COLLECTED", nullable=False, index=True)
    remittance_id = Column(Integer, ForeignKey("cash_remittances.id", ondelete="SET NULL"), nullable=True, index=True)
    settlement_id = Column(Integer, ForeignKey("company_settlements.id", ondelete="SET NULL", use_alter=True, name="fk_cod_settlement"), nullable=True, index=True)
    notes = Column(String(500), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    collected_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class LedgerAccount(Base):
    """Organization-scoped chart of accounts entry."""

    __tablename__ = "ledger_accounts"
    __table_args__ = (
        UniqueConstraint("organization_id", "account_code", name="uq_ledger_org_code"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    account_code = Column(String(24), nullable=False, index=True)
    account_name = Column(String(120), nullable=False)
    account_type = Column(String(24), nullable=False)  # ASSET, LIABILITY, EQUITY, REVENUE, EXPENSE
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    is_system = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class JournalEntry(Base):
    """Append-only double-entry journal header; corrections use reversal entries."""

    __tablename__ = "journal_entries"

    id = Column(Integer, primary_key=True, index=True)
    entry_number = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    reference_type = Column(String(40), nullable=False, index=True)
    reference_id = Column(String(64), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True, index=True)
    description = Column(String(500), nullable=False)
    entry_status = Column(String(24), default="POSTED", server_default="POSTED", nullable=False)
    reversed_entry_id = Column(Integer, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True)
    idempotency_key = Column(String(128), unique=True, nullable=True, index=True)
    posted_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    posted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    lines = relationship("JournalLine", back_populates="entry", cascade="all, delete-orphan")


class JournalLine(Base):
    """Immutable debit or credit line inside a balanced JournalEntry."""

    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_journal_line_non_negative"),
    )

    id = Column(Integer, primary_key=True, index=True)
    journal_entry_id = Column(Integer, ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id = Column(Integer, ForeignKey("ledger_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    line_type = Column(String(12), nullable=False)  # DEBIT or CREDIT
    amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    memo = Column(String(255), nullable=True)

    entry = relationship("JournalEntry", back_populates="lines")
    account = relationship("LedgerAccount")


class InvoiceLineItem(Base):
    """Structured tax invoice line item linked to invoices."""

    __tablename__ = "invoice_line_items"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    item_code = Column(String(40), nullable=False)
    description = Column(String(255), nullable=False)
    hsn_sac_code = Column(String(16), default="996812", server_default="996812", nullable=False)
    quantity = Column(Numeric(10, 3), default=Decimal("1.000"), server_default="1.000", nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)
    taxable_amount = Column(Numeric(12, 2), nullable=False)
    cgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    sgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    igst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    sort_order = Column(Integer, default=0, server_default="0", nullable=False)

    invoice = relationship("Invoice", back_populates="line_items")


class CreditNote(Base):
    """GST credit note linked to an issued invoice and refund record."""

    __tablename__ = "credit_notes"

    id = Column(Integer, primary_key=True, index=True)
    credit_note_number = Column(String(64), unique=True, nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    refund_id = Column(Integer, ForeignKey("refunds.id", ondelete="SET NULL", use_alter=True, name="fk_credit_notes_refund"), nullable=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    reason = Column(String(500), nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    subtotal_amount = Column(Numeric(12, 2), nullable=False)
    tax_amount = Column(Numeric(12, 2), nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    status = Column(String(24), default="ISSUED", server_default="ISSUED", nullable=False)
    issued_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    issued_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    invoice = relationship("Invoice", back_populates="credit_notes")


class Refund(Base):
    """Controlled refund workflow enforcing maker-checker approval and preventing excess refunds."""

    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("requested_amount > 0", name="ck_refund_positive_requested"),
    )

    id = Column(Integer, primary_key=True, index=True)
    refund_ref = Column(String(64), unique=True, nullable=False, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    requested_amount = Column(Numeric(12, 2), nullable=False)
    approved_amount = Column(Numeric(12, 2), nullable=True)
    reason = Column(String(500), nullable=False)
    trigger_type = Column(String(40), default="CANCELLATION", server_default="CANCELLATION", nullable=False)
    status = Column(String(32), default="REQUESTED", server_default="REQUESTED", nullable=False, index=True)
    requires_maker_checker = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    provider_refund_id = Column(String(128), nullable=True)
    failure_reason = Column(String(500), nullable=True)
    credit_note_id = Column(Integer, ForeignKey("credit_notes.id", ondelete="SET NULL"), nullable=True)
    idempotency_key = Column(String(128), unique=True, nullable=True, index=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    requested_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class Expense(Base):
    """Operational logistics expenses linked to branch, manifest, vehicle, or parcel with validated receipts."""

    __tablename__ = "expenses"

    id = Column(Integer, primary_key=True, index=True)
    expense_ref = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True, index=True)
    manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True)
    driver_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    category = Column(String(40), nullable=False, index=True)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    tax_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    description = Column(String(500), nullable=False)
    receipt_reference = Column(String(255), nullable=True)
    receipt_mime_type = Column(String(80), nullable=True)
    status = Column(String(24), default="RECORDED", server_default="RECORDED", nullable=False, index=True)
    recorded_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    incurred_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class CompanySettlement(Base):
    """Multi-company periodic settlement batch separating platform fees, shipping revenue, refunds & COD liabilities."""

    __tablename__ = "company_settlements"

    id = Column(Integer, primary_key=True, index=True)
    settlement_number = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    period_start = Column(DateTime(timezone=True), nullable=False)
    period_end = Column(DateTime(timezone=True), nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    gross_shipping_revenue = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    platform_commission = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    payment_gateway_fees = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    tax_withheld = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    refunds_deducted = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    cod_collected_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    cod_payable_to_merchants = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    net_payout_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    status = Column(String(32), default="PENDING_APPROVAL", server_default="PENDING_APPROVAL", nullable=False, index=True)
    prepared_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    payout_reference = Column(String(128), nullable=True)
    notes = Column(Text, nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    settled_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    lines = relationship("CompanySettlementLine", back_populates="settlement", cascade="all, delete-orphan")


class CompanySettlementLine(Base):
    """Per-shipment or per-event settlement line breakdown."""

    __tablename__ = "company_settlement_lines"

    id = Column(Integer, primary_key=True, index=True)
    settlement_id = Column(Integer, ForeignKey("company_settlements.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True, index=True)
    payment_id = Column(Integer, ForeignKey("payments.id", ondelete="SET NULL"), nullable=True)
    refund_id = Column(Integer, ForeignKey("refunds.id", ondelete="SET NULL"), nullable=True)
    cod_collection_id = Column(Integer, ForeignKey("cod_collections.id", ondelete="SET NULL"), nullable=True)
    line_type = Column(String(32), nullable=False)
    gross_amount = Column(Numeric(12, 2), nullable=False)
    commission_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    tax_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    net_amount = Column(Numeric(12, 2), nullable=False)
    description = Column(String(255), nullable=False)

    settlement = relationship("CompanySettlement", back_populates="lines")


class ReconciliationRecord(Base):
    """Financial reconciliation between payments/cash/COD/invoices and ledger totals."""

    __tablename__ = "reconciliation_records"

    id = Column(Integer, primary_key=True, index=True)
    reconciliation_ref = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    reconciliation_type = Column(String(40), nullable=False, index=True)
    period_start = Column(DateTime(timezone=True), nullable=False)
    period_end = Column(DateTime(timezone=True), nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    expected_amount = Column(Numeric(12, 2), nullable=False)
    actual_amount = Column(Numeric(12, 2), nullable=False)
    variance_amount = Column(Numeric(12, 2), nullable=False)
    status = Column(String(24), default="BALANCED", server_default="BALANCED", nullable=False, index=True)
    notes = Column(Text, nullable=True)
    resolved_notes = Column(Text, nullable=True)
    performed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
