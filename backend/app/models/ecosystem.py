"""Centralized multi-company partner agreements, inter-company transfers, pricing rules, invoices, settlements, AI registry, and B2B integrations."""
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, text
from sqlalchemy.orm import relationship

from app.database.session import Base


class PartnerAgreement(Base):
    """Authorized collaboration contract enabling resource, hub, and transfer sharing between independent courier companies."""

    __tablename__ = "partner_agreements"

    id = Column(Integer, primary_key=True, index=True)
    source_org_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    partner_org_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status = Column(String(32), default="PENDING", server_default="PENDING", nullable=False, index=True)
    permitted_services = Column(String(255), default="STANDARD,EXPRESS", server_default="STANDARD,EXPRESS", nullable=False)
    permitted_districts = Column(Text, default="ALL", server_default="ALL", nullable=False)
    allow_hub_sharing = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    allow_vehicle_sharing = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    allow_last_mile_transfer = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    commission_pct = Column(Float, default=15.0, server_default="15.0", nullable=False)
    settlement_terms = Column(String(255), default="NET_15_DEMO", server_default="NET_15_DEMO", nullable=False)
    effective_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    requested_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    rejection_reason = Column(String(255), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    source_org = relationship("Organization", foreign_keys=[source_org_id])
    partner_org = relationship("Organization", foreign_keys=[partner_org_id])


class InterCompanyTransfer(Base):
    """Authorized custody handover of an active parcel between independent partner companies under one global tracking number."""

    __tablename__ = "inter_company_transfers"

    id = Column(Integer, primary_key=True, index=True)
    transfer_code = Column(String(64), unique=True, index=True, nullable=False)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    agreement_id = Column(Integer, ForeignKey("partner_agreements.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_org_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_org_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    from_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    to_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    assigned_vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    assigned_driver_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(32), default="REQUESTED", server_default="REQUESTED", nullable=False, index=True)
    transfer_fee_inr = Column(Float, default=0.0, server_default="0.0", nullable=False)
    handover_qr_verified = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    notes = Column(Text, nullable=True)
    requested_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    accepted_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    received_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    agreement = relationship("PartnerAgreement", foreign_keys=[agreement_id])
    source_org = relationship("Organization", foreign_keys=[source_org_id])
    partner_org = relationship("Organization", foreign_keys=[partner_org_id])
    from_branch = relationship("Branch", foreign_keys=[from_branch_id])
    to_branch = relationship("Branch", foreign_keys=[to_branch_id])


class CompanyPricingRule(Base):
    """Per-company configurable courier rate card in INR."""

    __tablename__ = "company_pricing_rules"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    service_type = Column(String(32), nullable=False, index=True)
    base_charge_inr = Column(Float, default=50.0, nullable=False)
    per_kg_rate_inr = Column(Float, default=35.0, nullable=False)
    per_km_rate_inr = Column(Float, default=1.25, server_default="1.25", nullable=False)
    pickup_fee_inr = Column(Float, default=15.0, server_default="15.0", nullable=False)
    handling_fee_inr = Column(Float, default=10.0, server_default="10.0", nullable=False)
    return_fee_inr = Column(Float, default=35.0, server_default="35.0", nullable=False)
    tax_rate_pct = Column(Float, default=18.0, server_default="18.0", nullable=False)
    estimated_sla_days = Column(Integer, default=3, server_default="3", nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class Invoice(Base):
    """Fixed-precision billing invoice bound 1:1 to a shipment with GST breakdown."""

    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String(64), unique=True, index=True, nullable=False)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    subtotal_inr = Column(Float, nullable=False)
    tax_inr = Column(Float, nullable=False)
    total_inr = Column(Float, nullable=False)
    payment_method = Column(String(40), nullable=True)
    status = Column(String(32), default="ISSUED", server_default="ISSUED", nullable=False, index=True)
    issued_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    paid_at = Column(DateTime, nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    currency = Column(String(8), default="INR", server_default="INR", nullable=False)
    invoice_type = Column(String(32), default="TAX_INVOICE", server_default="TAX_INVOICE", nullable=False)
    accounting_period = Column(String(16), nullable=True, index=True)
    quotation_id = Column(
        Integer, ForeignKey("quotations.id", ondelete="SET NULL", use_alter=True, name="fk_invoices_quotation"), nullable=True
    )
    legal_entity_name = Column(String(255), nullable=True)
    legal_entity_address = Column(Text, nullable=True)
    seller_gstin = Column(String(32), nullable=True)
    buyer_gstin = Column(String(32), nullable=True)
    place_of_supply = Column(String(100), nullable=True)
    chargeable_weight_kg = Column(Numeric(10, 3), nullable=True)
    taxable_subtotal = Column(Numeric(12, 2), nullable=True)
    cgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    sgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    igst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    additional_charges = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    cod_amount = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    payment_reference = Column(String(128), nullable=True)
    pdf_generated_at = Column(DateTime(timezone=True), nullable=True)

    line_items = relationship("InvoiceLineItem", back_populates="invoice", cascade="all, delete-orphan")
    credit_notes = relationship("CreditNote", back_populates="invoice", cascade="all, delete-orphan")


class PartnerSettlement(Base):
    """Financial settlement ledger row bound uniquely to an InterCompanyTransfer to prevent duplicate payouts."""

    __tablename__ = "partner_settlements"

    id = Column(Integer, primary_key=True, index=True)
    settlement_ref = Column(String(64), unique=True, index=True, nullable=False)
    transfer_id = Column(Integer, ForeignKey("inter_company_transfers.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    agreement_id = Column(Integer, ForeignKey("partner_agreements.id", ondelete="RESTRICT"), nullable=False)
    source_org_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_org_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    gross_amount_inr = Column(Float, nullable=False)
    commission_inr = Column(Float, nullable=False)
    net_payable_inr = Column(Float, nullable=False)
    status = Column(String(32), default="PENDING_APPROVAL", server_default="PENDING_APPROVAL", nullable=False, index=True)
    approved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    settled_at = Column(DateTime, nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class AIModelRegistry(Base):
    """Auditable ML/predictive logistics intelligence registry preserving dataset provenance and rollback history."""

    __tablename__ = "ai_model_registry"

    id = Column(Integer, primary_key=True, index=True)
    model_key = Column(String(64), nullable=False, index=True)
    version = Column(String(32), nullable=False)
    algorithm_name = Column(String(128), nullable=False)
    training_records_count = Column(Integer, default=0, nullable=False)
    mae_metric = Column(Float, nullable=True)
    is_synthetic_data = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    metrics_json = Column(Text, nullable=True)
    trained_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class ExternalIntegration(Base):
    """Authorized REST / webhook integration configuration for independent courier software platforms."""

    __tablename__ = "external_integrations"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_name = Column(String(100), nullable=False)
    base_url = Column(String(500), nullable=False)
    auth_scheme = Column(String(32), default="BEARER", server_default="BEARER", nullable=False)
    webhook_secret_hash = Column(String(128), nullable=True)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    sync_direction = Column(String(32), default="BIDIRECTIONAL", server_default="BIDIRECTIONAL", nullable=False)
    last_synced_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class IntegrationSyncLog(Base):
    """Idempotent external platform sync audit record."""

    __tablename__ = "integration_sync_logs"

    id = Column(Integer, primary_key=True, index=True)
    integration_id = Column(Integer, ForeignKey("external_integrations.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    idempotency_key = Column(String(120), unique=True, nullable=True, index=True)
    entity_type = Column(String(48), nullable=False)
    external_reference = Column(String(120), nullable=True, index=True)
    internal_reference = Column(String(120), nullable=True)
    status = Column(String(32), default="SUCCESS", nullable=False)
    details_json = Column(Text, nullable=True)
    error_message = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
