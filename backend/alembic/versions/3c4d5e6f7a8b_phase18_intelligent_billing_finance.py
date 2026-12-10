"""phase18_intelligent_billing_finance

Revision ID: 3c4d5e6f7a8b
Revises: 2b3c4d5e6f7a
Create Date: 2026-12-10 19:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "3c4d5e6f7a8b"
down_revision: Union[str, Sequence[str], None] = "2b3c4d5e6f7a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create Phase 18 tariff, quotation, payment, COD, ledger, refund, expense, settlement & reconciliation tables."""
    bind = op.get_bind()
    dialect = bind.dialect.name

    # 1. tax_configurations
    op.create_table(
        "tax_configurations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("gst_registered", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("legal_entity_name", sa.String(length=255), nullable=False),
        sa.Column("legal_entity_address", sa.Text(), nullable=True),
        sa.Column("seller_gstin", sa.String(length=32), nullable=True),
        sa.Column("place_of_supply_state", sa.String(length=100), server_default="Tamil Nadu", nullable=False),
        sa.Column("hsn_sac_code", sa.String(length=16), server_default="996812", nullable=False),
        sa.Column("cgst_rate_pct", sa.Numeric(5, 2), server_default="9.00", nullable=False),
        sa.Column("sgst_rate_pct", sa.Numeric(5, 2), server_default="9.00", nullable=False),
        sa.Column("igst_rate_pct", sa.Numeric(5, 2), server_default="18.00", nullable=False),
        sa.Column("default_tax_rate_pct", sa.Numeric(5, 2), server_default="18.00", nullable=False),
        sa.Column("is_tax_exempt", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("exempt_categories_json", sa.Text(), nullable=True),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tax_configurations_id", "tax_configurations", ["id"])
    op.create_index("ix_tax_configurations_organization_id", "tax_configurations", ["organization_id"])
    op.create_index("ix_tax_configurations_is_active", "tax_configurations", ["is_active"])

    # 2. tariff_policies & tariff_versions
    op.create_table(
        "tariff_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("service_type", sa.String(length=32), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "code", name="uq_tariff_policy_org_code"),
    )
    op.create_index("ix_tariff_policies_id", "tariff_policies", ["id"])
    op.create_index("ix_tariff_policies_organization_id", "tariff_policies", ["organization_id"])
    op.create_index("ix_tariff_policies_code", "tariff_policies", ["code"])
    op.create_index("ix_tariff_policies_service_type", "tariff_policies", ["service_type"])
    op.create_index("ix_tariff_policies_is_active", "tariff_policies", ["is_active"])

    op.create_table(
        "tariff_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tariff_policy_id", sa.Integer(), sa.ForeignKey("tariff_policies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("base_charge", sa.Numeric(12, 2), server_default="50.00", nullable=False),
        sa.Column("minimum_charge", sa.Numeric(12, 2), server_default="50.00", nullable=False),
        sa.Column("per_km_rate", sa.Numeric(10, 2), server_default="1.50", nullable=False),
        sa.Column("per_kg_rate", sa.Numeric(10, 2), server_default="25.00", nullable=False),
        sa.Column("volumetric_divisor", sa.Integer(), server_default="5000", nullable=False),
        sa.Column("local_multiplier", sa.Numeric(6, 3), server_default="1.000", nullable=False),
        sa.Column("interdistrict_multiplier", sa.Numeric(6, 3), server_default="1.150", nullable=False),
        sa.Column("express_surcharge", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("fragile_surcharge", sa.Numeric(12, 2), server_default="25.00", nullable=False),
        sa.Column("remote_area_surcharge", sa.Numeric(12, 2), server_default="30.00", nullable=False),
        sa.Column("handling_fee", sa.Numeric(12, 2), server_default="10.00", nullable=False),
        sa.Column("pickup_fee", sa.Numeric(12, 2), server_default="15.00", nullable=False),
        sa.Column("cod_fee_flat", sa.Numeric(12, 2), server_default="25.00", nullable=False),
        sa.Column("cod_fee_pct", sa.Numeric(6, 3), server_default="1.500", nullable=False),
        sa.Column("discount_pct", sa.Numeric(6, 2), server_default="0.00", nullable=False),
        sa.Column("max_discount_inr", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("estimated_sla_days", sa.Integer(), server_default="3", nullable=False),
        sa.Column("tax_configuration_id", sa.Integer(), sa.ForeignKey("tax_configurations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tariff_policy_id", "version_number", name="uq_tariff_version_num"),
    )
    op.create_index("ix_tariff_versions_id", "tariff_versions", ["id"])
    op.create_index("ix_tariff_versions_tariff_policy_id", "tariff_versions", ["tariff_policy_id"])
    op.create_index("ix_tariff_versions_is_active", "tariff_versions", ["is_active"])

    # 3. quotations & quotation_line_items
    op.create_table(
        "quotations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quotation_number", sa.String(length=64), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("origin_branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("dest_branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tariff_version_id", sa.Integer(), sa.ForeignKey("tariff_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("service_type", sa.String(length=32), nullable=False),
        sa.Column("parcel_category", sa.String(length=50), server_default="GENERAL", nullable=False),
        sa.Column("sender_city", sa.String(length=100), nullable=True),
        sa.Column("sender_district", sa.String(length=100), nullable=True),
        sa.Column("receiver_city", sa.String(length=100), nullable=True),
        sa.Column("receiver_district", sa.String(length=100), nullable=True),
        sa.Column("origin_latitude", sa.Numeric(10, 6), nullable=True),
        sa.Column("origin_longitude", sa.Numeric(10, 6), nullable=True),
        sa.Column("dest_latitude", sa.Numeric(10, 6), nullable=True),
        sa.Column("dest_longitude", sa.Numeric(10, 6), nullable=True),
        sa.Column("actual_weight_kg", sa.Numeric(10, 3), nullable=False),
        sa.Column("length_cm", sa.Numeric(10, 2), nullable=False),
        sa.Column("width_cm", sa.Numeric(10, 2), nullable=False),
        sa.Column("height_cm", sa.Numeric(10, 2), nullable=False),
        sa.Column("volumetric_weight_kg", sa.Numeric(10, 3), nullable=False),
        sa.Column("chargeable_weight_kg", sa.Numeric(10, 3), nullable=False),
        sa.Column("distance_km", sa.Numeric(10, 2), server_default="0.00", nullable=False),
        sa.Column("distance_provider", sa.String(length=40), server_default="OSRM", nullable=False),
        sa.Column("distance_is_estimated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("estimated_transit_minutes", sa.Integer(), server_default="180", nullable=False),
        sa.Column("estimated_delivery_days", sa.Integer(), server_default="3", nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("base_charge", sa.Numeric(12, 2), nullable=False),
        sa.Column("distance_charge", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("weight_charge", sa.Numeric(12, 2), nullable=False),
        sa.Column("service_surcharge", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("handling_surcharge", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("cod_fee", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("additional_charges", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("discount_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("taxable_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("cgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("sgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("igst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("tax_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("is_cod", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("cod_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("payment_method_preference", sa.String(length=40), server_default="ONLINE", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="ACTIVE", nullable=False),
        sa.Column("pricing_breakdown_json", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("parcel_id", sa.Integer(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_quotations_id", "quotations", ["id"])
    op.create_index("ix_quotations_quotation_number", "quotations", ["quotation_number"], unique=True)
    op.create_index("ix_quotations_customer_id", "quotations", ["customer_id"])
    op.create_index("ix_quotations_organization_id", "quotations", ["organization_id"])
    op.create_index("ix_quotations_status", "quotations", ["status"])
    op.create_index("ix_quotations_parcel_id", "quotations", ["parcel_id"])
    op.create_index("ix_quotations_org_status_exp", "quotations", ["organization_id", "status", "expires_at"])

    op.create_table(
        "quotation_line_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_code", sa.String(length=40), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Numeric(10, 3), server_default="1.000", nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("is_taxable", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_index("ix_quotation_line_items_id", "quotation_line_items", ["id"])
    op.create_index("ix_quotation_line_items_quotation_id", "quotation_line_items", ["quotation_id"])

    # 4. payments, payment_attempts, payment_provider_events, payment_provider_health
    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_ref", sa.String(length=64), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quotation_id", sa.Integer(), sa.ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("payment_method", sa.String(length=40), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("expected_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("authorized_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("captured_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("refunded_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("provider_order_id", sa.String(length=128), nullable=True),
        sa.Column("provider_payment_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="CREATED", nullable=False),
        sa.Column("checkout_url", sa.Text(), nullable=True),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_payments_id", "payments", ["id"])
    op.create_index("ix_payments_payment_ref", "payments", ["payment_ref"], unique=True)
    op.create_index("ix_payments_parcel_id", "payments", ["parcel_id"])
    op.create_index("ix_payments_organization_id", "payments", ["organization_id"])
    op.create_index("ix_payments_customer_id", "payments", ["customer_id"])
    op.create_index("ix_payments_provider", "payments", ["provider"])
    op.create_index("ix_payments_provider_order_id", "payments", ["provider_order_id"])
    op.create_index("ix_payments_provider_payment_id", "payments", ["provider_payment_id"])
    op.create_index("ix_payments_status", "payments", ["status"])
    op.create_index("ix_payments_idempotency_key", "payments", ["idempotency_key"], unique=True)
    op.create_index("ix_payments_org_status_created", "payments", ["organization_id", "status", "created_at"])

    op.create_table(
        "payment_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), server_default="1", nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("payment_method", sa.String(length=40), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider_reference", sa.String(length=128), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("raw_status", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_payment_attempts_id", "payment_attempts", ["id"])
    op.create_index("ix_payment_attempts_payment_id", "payment_attempts", ["payment_id"])

    op.create_table(
        "payment_provider_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("external_event_id", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("signature_valid", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("processing_status", sa.String(length=32), server_default="RECEIVED", nullable=False),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "external_event_id", name="uq_payment_provider_event"),
    )
    op.create_index("ix_payment_provider_events_id", "payment_provider_events", ["id"])
    op.create_index("ix_payment_provider_events_provider", "payment_provider_events", ["provider"])
    op.create_index("ix_payment_provider_events_external_event_id", "payment_provider_events", ["external_event_id"])
    op.create_index("ix_payment_provider_events_payment_id", "payment_provider_events", ["payment_id"])
    op.create_index("ix_payment_provider_events_processing_status", "payment_provider_events", ["processing_status"])

    op.create_table(
        "payment_provider_health",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("circuit_open_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_payment_provider_health_id", "payment_provider_health", ["id"])
    op.create_index("ix_payment_provider_health_provider", "payment_provider_health", ["provider"], unique=True)

    # 5. company_settlements & company_settlement_lines (before cod_collections so FK resolves cleanly)
    op.create_table(
        "company_settlements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("settlement_number", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("gross_shipping_revenue", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("platform_commission", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("payment_gateway_fees", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("tax_withheld", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("refunds_deducted", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("cod_collected_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("cod_payable_to_merchants", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("net_payout_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="PENDING_APPROVAL", nullable=False),
        sa.Column("prepared_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payout_reference", sa.String(length=128), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_company_settlements_id", "company_settlements", ["id"])
    op.create_index("ix_company_settlements_settlement_number", "company_settlements", ["settlement_number"], unique=True)
    op.create_index("ix_company_settlements_organization_id", "company_settlements", ["organization_id"])
    op.create_index("ix_company_settlements_status", "company_settlements", ["status"])

    # 6. cash_remittances, cash_collections, cod_collections
    op.create_table(
        "cash_remittances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("remittance_ref", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("received_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("declared_shipping_cash", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("declared_cod_cash", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("declared_total", sa.Numeric(12, 2), nullable=False),
        sa.Column("verified_total", sa.Numeric(12, 2), nullable=True),
        sa.Column("variance_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="SUBMITTED", nullable=False),
        sa.Column("discrepancy_notes", sa.Text(), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_cash_remittances_id", "cash_remittances", ["id"])
    op.create_index("ix_cash_remittances_remittance_ref", "cash_remittances", ["remittance_ref"], unique=True)
    op.create_index("ix_cash_remittances_organization_id", "cash_remittances", ["organization_id"])
    op.create_index("ix_cash_remittances_branch_id", "cash_remittances", ["branch_id"])
    op.create_index("ix_cash_remittances_agent_id", "cash_remittances", ["agent_id"])
    op.create_index("ix_cash_remittances_status", "cash_remittances", ["status"])

    op.create_table(
        "cash_collections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collection_ref", sa.String(length=64), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("collected_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("collection_stage", sa.String(length=24), server_default="DELIVERY", nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("expected_shipping_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("collected_shipping_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("receipt_number", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="COLLECTED", nullable=False),
        sa.Column("remittance_id", sa.Integer(), sa.ForeignKey("cash_remittances.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("receipt_number", name="uq_cash_collections_receipt_number"),
    )
    op.create_index("ix_cash_collections_id", "cash_collections", ["id"])
    op.create_index("ix_cash_collections_collection_ref", "cash_collections", ["collection_ref"], unique=True)
    op.create_index("ix_cash_collections_parcel_id", "cash_collections", ["parcel_id"])
    op.create_index("ix_cash_collections_organization_id", "cash_collections", ["organization_id"])
    op.create_index("ix_cash_collections_branch_id", "cash_collections", ["branch_id"])
    op.create_index("ix_cash_collections_collected_by_id", "cash_collections", ["collected_by_id"])
    op.create_index("ix_cash_collections_status", "cash_collections", ["status"])
    op.create_index("ix_cash_collections_remittance_id", "cash_collections", ["remittance_id"])

    op.create_table(
        "cod_collections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cod_ref", sa.String(length=64), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("collected_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("expected_merchant_cod_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("collected_merchant_cod_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("expected_shipping_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("collected_shipping_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("payment_mode", sa.String(length=24), server_default="CASH", nullable=False),
        sa.Column("receipt_number", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="COLLECTED", nullable=False),
        sa.Column("remittance_id", sa.Integer(), sa.ForeignKey("cash_remittances.id", ondelete="SET NULL"), nullable=True),
        sa.Column("settlement_id", sa.Integer(), sa.ForeignKey("company_settlements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("receipt_number", name="uq_cod_collections_receipt_number"),
    )
    op.create_index("ix_cod_collections_id", "cod_collections", ["id"])
    op.create_index("ix_cod_collections_cod_ref", "cod_collections", ["cod_ref"], unique=True)
    op.create_index("ix_cod_collections_parcel_id", "cod_collections", ["parcel_id"], unique=True)
    op.create_index("ix_cod_collections_organization_id", "cod_collections", ["organization_id"])
    op.create_index("ix_cod_collections_branch_id", "cod_collections", ["branch_id"])
    op.create_index("ix_cod_collections_collected_by_id", "cod_collections", ["collected_by_id"])
    op.create_index("ix_cod_collections_status", "cod_collections", ["status"])
    op.create_index("ix_cod_collections_remittance_id", "cod_collections", ["remittance_id"])
    op.create_index("ix_cod_collections_settlement_id", "cod_collections", ["settlement_id"])

    # 7. ledger_accounts, journal_entries, journal_lines
    op.create_table(
        "ledger_accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_code", sa.String(length=24), nullable=False),
        sa.Column("account_name", sa.String(length=120), nullable=False),
        sa.Column("account_type", sa.String(length=24), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "account_code", name="uq_ledger_org_code"),
    )
    op.create_index("ix_ledger_accounts_id", "ledger_accounts", ["id"])
    op.create_index("ix_ledger_accounts_organization_id", "ledger_accounts", ["organization_id"])
    op.create_index("ix_ledger_accounts_account_code", "ledger_accounts", ["account_code"])

    op.create_table(
        "journal_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entry_number", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reference_type", sa.String(length=40), nullable=False),
        sa.Column("reference_id", sa.String(length=64), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("entry_status", sa.String(length=24), server_default="POSTED", nullable=False),
        sa.Column("reversed_entry_id", sa.Integer(), sa.ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("posted_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_journal_entries_id", "journal_entries", ["id"])
    op.create_index("ix_journal_entries_entry_number", "journal_entries", ["entry_number"], unique=True)
    op.create_index("ix_journal_entries_organization_id", "journal_entries", ["organization_id"])
    op.create_index("ix_journal_entries_reference_type", "journal_entries", ["reference_type"])
    op.create_index("ix_journal_entries_reference_id", "journal_entries", ["reference_id"])
    op.create_index("ix_journal_entries_parcel_id", "journal_entries", ["parcel_id"])
    op.create_index("ix_journal_entries_idempotency_key", "journal_entries", ["idempotency_key"], unique=True)

    op.create_table(
        "journal_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("journal_entry_id", sa.Integer(), sa.ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("ledger_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("line_type", sa.String(length=12), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("memo", sa.String(length=255), nullable=True),
        sa.CheckConstraint("amount >= 0", name="ck_journal_line_non_negative"),
    )
    op.create_index("ix_journal_lines_id", "journal_lines", ["id"])
    op.create_index("ix_journal_lines_journal_entry_id", "journal_lines", ["journal_entry_id"])
    op.create_index("ix_journal_lines_account_id", "journal_lines", ["account_id"])

    # 8. invoice_line_items, credit_notes, refunds
    op.create_table(
        "invoice_line_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_code", sa.String(length=40), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("hsn_sac_code", sa.String(length=16), server_default="996812", nullable=False),
        sa.Column("quantity", sa.Numeric(10, 3), server_default="1.000", nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("taxable_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("cgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("sgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("igst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_index("ix_invoice_line_items_id", "invoice_line_items", ["id"])
    op.create_index("ix_invoice_line_items_invoice_id", "invoice_line_items", ["invoice_id"])

    op.create_table(
        "credit_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("credit_note_number", sa.String(length=64), nullable=False),
        sa.Column("invoice_id", sa.Integer(), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("refund_id", sa.Integer(), nullable=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("subtotal_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("tax_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="ISSUED", nullable=False),
        sa.Column("issued_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_credit_notes_id", "credit_notes", ["id"])
    op.create_index("ix_credit_notes_credit_note_number", "credit_notes", ["credit_note_number"], unique=True)
    op.create_index("ix_credit_notes_invoice_id", "credit_notes", ["invoice_id"])
    op.create_index("ix_credit_notes_organization_id", "credit_notes", ["organization_id"])
    op.create_index("ix_credit_notes_parcel_id", "credit_notes", ["parcel_id"])

    op.create_table(
        "refunds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("refund_ref", sa.String(length=64), nullable=False),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("requested_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("approved_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("trigger_type", sa.String(length=40), server_default="CANCELLATION", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="REQUESTED", nullable=False),
        sa.Column("requires_maker_checker", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("provider_refund_id", sa.String(length=128), nullable=True),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.Column("credit_note_id", sa.Integer(), sa.ForeignKey("credit_notes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("requested_amount > 0", name="ck_refund_positive_requested"),
    )
    op.create_index("ix_refunds_id", "refunds", ["id"])
    op.create_index("ix_refunds_refund_ref", "refunds", ["refund_ref"], unique=True)
    op.create_index("ix_refunds_payment_id", "refunds", ["payment_id"])
    op.create_index("ix_refunds_parcel_id", "refunds", ["parcel_id"])
    op.create_index("ix_refunds_organization_id", "refunds", ["organization_id"])
    op.create_index("ix_refunds_status", "refunds", ["status"])
    op.create_index("ix_refunds_idempotency_key", "refunds", ["idempotency_key"], unique=True)

    # 9. expenses, company_settlement_lines, reconciliation_records
    op.create_table(
        "expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("expense_ref", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("manifest_id", sa.Integer(), sa.ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("tax_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("receipt_reference", sa.String(length=255), nullable=True),
        sa.Column("receipt_mime_type", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="RECORDED", nullable=False),
        sa.Column("recorded_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("incurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_expenses_id", "expenses", ["id"])
    op.create_index("ix_expenses_expense_ref", "expenses", ["expense_ref"], unique=True)
    op.create_index("ix_expenses_organization_id", "expenses", ["organization_id"])
    op.create_index("ix_expenses_branch_id", "expenses", ["branch_id"])
    op.create_index("ix_expenses_parcel_id", "expenses", ["parcel_id"])
    op.create_index("ix_expenses_manifest_id", "expenses", ["manifest_id"])
    op.create_index("ix_expenses_vehicle_id", "expenses", ["vehicle_id"])
    op.create_index("ix_expenses_category", "expenses", ["category"])
    op.create_index("ix_expenses_status", "expenses", ["status"])

    op.create_table(
        "company_settlement_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("settlement_id", sa.Integer(), sa.ForeignKey("company_settlements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payment_id", sa.Integer(), sa.ForeignKey("payments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("refund_id", sa.Integer(), sa.ForeignKey("refunds.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cod_collection_id", sa.Integer(), sa.ForeignKey("cod_collections.id", ondelete="SET NULL"), nullable=True),
        sa.Column("line_type", sa.String(length=32), nullable=False),
        sa.Column("gross_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("commission_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("tax_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False),
        sa.Column("net_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
    )
    op.create_index("ix_company_settlement_lines_id", "company_settlement_lines", ["id"])
    op.create_index("ix_company_settlement_lines_settlement_id", "company_settlement_lines", ["settlement_id"])
    op.create_index("ix_company_settlement_lines_parcel_id", "company_settlement_lines", ["parcel_id"])

    op.create_table(
        "reconciliation_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reconciliation_ref", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reconciliation_type", sa.String(length=40), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False),
        sa.Column("expected_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("actual_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("variance_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="BALANCED", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("resolved_notes", sa.Text(), nullable=True),
        sa.Column("performed_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_reconciliation_records_id", "reconciliation_records", ["id"])
    op.create_index("ix_reconciliation_records_reconciliation_ref", "reconciliation_records", ["reconciliation_ref"], unique=True)
    op.create_index("ix_reconciliation_records_organization_id", "reconciliation_records", ["organization_id"])
    op.create_index("ix_reconciliation_records_branch_id", "reconciliation_records", ["branch_id"])
    op.create_index("ix_reconciliation_records_reconciliation_type", "reconciliation_records", ["reconciliation_type"])
    op.create_index("ix_reconciliation_records_status", "reconciliation_records", ["status"])

    # 10. Extend invoices and parcels cleanly
    with op.batch_alter_table("quotations") as batch_op:
        batch_op.create_foreign_key(
            "fk_quotations_parcel", "parcels", ["parcel_id"], ["id"], ondelete="SET NULL"
        )

    with op.batch_alter_table("credit_notes") as batch_op:
        batch_op.create_foreign_key(
            "fk_credit_notes_refund", "refunds", ["refund_id"], ["id"], ondelete="SET NULL"
        )

    with op.batch_alter_table("invoices") as batch_op:
        batch_op.add_column(sa.Column("currency", sa.String(length=8), server_default="INR", nullable=False))
        batch_op.add_column(sa.Column("invoice_type", sa.String(length=32), server_default="TAX_INVOICE", nullable=False))
        batch_op.add_column(sa.Column("accounting_period", sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column("quotation_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("legal_entity_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("legal_entity_address", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("seller_gstin", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("buyer_gstin", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("place_of_supply", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("chargeable_weight_kg", sa.Numeric(10, 3), nullable=True))
        batch_op.add_column(sa.Column("taxable_subtotal", sa.Numeric(12, 2), nullable=True))
        batch_op.add_column(sa.Column("cgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("sgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("igst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("discount_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("additional_charges", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("cod_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("payment_reference", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("pdf_generated_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_invoices_accounting_period", ["accounting_period"])
        batch_op.create_foreign_key(
            "fk_invoices_quotation", "quotations", ["quotation_id"], ["id"], ondelete="SET NULL"
        )

    with op.batch_alter_table("parcels") as batch_op:
        batch_op.add_column(sa.Column("quotation_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("tariff_version_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("payment_method_preference", sa.String(length=40), server_default="ONLINE", nullable=False)
        )
        batch_op.add_column(sa.Column("is_cod", sa.Boolean(), server_default=sa.text("false"), nullable=False))
        batch_op.add_column(sa.Column("cod_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("cod_service_fee", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("discount_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("cgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("sgst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(sa.Column("igst_amount", sa.Numeric(12, 2), server_default="0.00", nullable=False))
        batch_op.add_column(
            sa.Column("dispatch_held_for_payment", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )
        batch_op.create_index("ix_parcels_quotation_id", ["quotation_id"])
        batch_op.create_foreign_key(
            "fk_parcels_quotation", "quotations", ["quotation_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_foreign_key(
            "fk_parcels_tariff_version", "tariff_versions", ["tariff_version_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("credit_notes") as batch_op:
        batch_op.drop_constraint("fk_credit_notes_refund", type_="foreignkey")

    with op.batch_alter_table("quotations") as batch_op:
        batch_op.drop_constraint("fk_quotations_parcel", type_="foreignkey")

    with op.batch_alter_table("parcels") as batch_op:
        batch_op.drop_constraint("fk_parcels_tariff_version", type_="foreignkey")
        batch_op.drop_constraint("fk_parcels_quotation", type_="foreignkey")
        batch_op.drop_index("ix_parcels_quotation_id")
        for col in (
            "dispatch_held_for_payment",
            "igst_amount",
            "sgst_amount",
            "cgst_amount",
            "discount_amount",
            "cod_service_fee",
            "cod_amount",
            "is_cod",
            "payment_method_preference",
            "tariff_version_id",
            "quotation_id",
        ):
            batch_op.drop_column(col)

    with op.batch_alter_table("invoices") as batch_op:
        batch_op.drop_constraint("fk_invoices_quotation", type_="foreignkey")
        batch_op.drop_index("ix_invoices_accounting_period")
        for col in (
            "pdf_generated_at",
            "payment_reference",
            "cod_amount",
            "additional_charges",
            "discount_amount",
            "igst_amount",
            "sgst_amount",
            "cgst_amount",
            "taxable_subtotal",
            "chargeable_weight_kg",
            "place_of_supply",
            "buyer_gstin",
            "seller_gstin",
            "legal_entity_address",
            "legal_entity_name",
            "quotation_id",
            "accounting_period",
            "invoice_type",
            "currency",
        ):
            batch_op.drop_column(col)

    for tbl in (
        "reconciliation_records",
        "company_settlement_lines",
        "expenses",
        "refunds",
        "credit_notes",
        "invoice_line_items",
        "journal_lines",
        "journal_entries",
        "ledger_accounts",
        "cod_collections",
        "cash_collections",
        "cash_remittances",
        "company_settlements",
        "payment_provider_health",
        "payment_provider_events",
        "payment_attempts",
        "payments",
        "quotation_line_items",
        "quotations",
        "tariff_versions",
        "tariff_policies",
        "tax_configurations",
    ):
        op.drop_table(tbl)
