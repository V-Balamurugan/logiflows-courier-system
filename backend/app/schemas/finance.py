"""Pydantic v2 request and response schemas for Phase 18 intelligent billing, payments & financial management."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator


class TaxConfigurationCreate(BaseModel):
    organization_id: Optional[int] = None
    gst_registered: bool = True
    legal_entity_name: str = Field(..., min_length=2, max_length=255)
    legal_entity_address: Optional[str] = Field(None, max_length=1000)
    seller_gstin: Optional[str] = Field(None, max_length=32)
    place_of_supply_state: str = Field("Tamil Nadu", min_length=2, max_length=100)
    hsn_sac_code: str = Field("996812", min_length=4, max_length=16)
    cgst_rate_pct: Decimal = Field(Decimal("9.00"), ge=0, le=50)
    sgst_rate_pct: Decimal = Field(Decimal("9.00"), ge=0, le=50)
    igst_rate_pct: Decimal = Field(Decimal("18.00"), ge=0, le=50)
    default_tax_rate_pct: Decimal = Field(Decimal("18.00"), ge=0, le=50)
    is_tax_exempt: bool = False
    exempt_categories: List[str] = Field(default_factory=list)
    effective_from: Optional[datetime] = None
    effective_to: Optional[datetime] = None


class TaxConfigurationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    organization_id: int
    gst_registered: bool
    legal_entity_name: str
    legal_entity_address: Optional[str] = None
    seller_gstin: Optional[str] = None
    place_of_supply_state: str
    hsn_sac_code: str
    cgst_rate_pct: Decimal
    sgst_rate_pct: Decimal
    igst_rate_pct: Decimal
    default_tax_rate_pct: Decimal
    is_tax_exempt: bool
    is_active: bool
    is_demo: bool
    effective_from: datetime
    effective_to: Optional[datetime] = None
    created_at: datetime


class TariffCreateRequest(BaseModel):
    organization_id: Optional[int] = None
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=150)
    service_type: str = Field("STANDARD", pattern="^(STANDARD|EXPRESS|SAME_DAY|OVERNIGHT)$")
    base_charge: Decimal = Field(Decimal("50.00"), ge=0)
    minimum_charge: Decimal = Field(Decimal("50.00"), ge=0)
    per_km_rate: Decimal = Field(Decimal("1.50"), ge=0)
    per_kg_rate: Decimal = Field(Decimal("25.00"), ge=0)
    volumetric_divisor: int = Field(5000, ge=1000, le=10000)
    local_multiplier: Decimal = Field(Decimal("1.000"), ge=Decimal("0.1"), le=Decimal("10.0"))
    interdistrict_multiplier: Decimal = Field(Decimal("1.150"), ge=Decimal("0.1"), le=Decimal("10.0"))
    express_surcharge: Decimal = Field(Decimal("0.00"), ge=0)
    fragile_surcharge: Decimal = Field(Decimal("25.00"), ge=0)
    remote_area_surcharge: Decimal = Field(Decimal("30.00"), ge=0)
    handling_fee: Decimal = Field(Decimal("10.00"), ge=0)
    pickup_fee: Decimal = Field(Decimal("15.00"), ge=0)
    cod_fee_flat: Decimal = Field(Decimal("25.00"), ge=0)
    cod_fee_pct: Decimal = Field(Decimal("1.500"), ge=0, le=20)
    discount_pct: Decimal = Field(Decimal("0.00"), ge=0, le=80)
    max_discount_inr: Decimal = Field(Decimal("0.00"), ge=0)
    estimated_sla_days: int = Field(3, ge=1, le=30)
    tax_configuration_id: Optional[int] = None
    effective_from: Optional[datetime] = None
    effective_to: Optional[datetime] = None
    notes: Optional[str] = Field(None, max_length=1000)


class TariffVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tariff_policy_id: int
    version_number: int
    base_charge: Decimal
    minimum_charge: Decimal
    per_km_rate: Decimal
    per_kg_rate: Decimal
    volumetric_divisor: int
    local_multiplier: Decimal
    interdistrict_multiplier: Decimal
    express_surcharge: Decimal
    fragile_surcharge: Decimal
    remote_area_surcharge: Decimal
    handling_fee: Decimal
    pickup_fee: Decimal
    cod_fee_flat: Decimal
    cod_fee_pct: Decimal
    discount_pct: Decimal
    max_discount_inr: Decimal
    estimated_sla_days: int
    tax_configuration_id: Optional[int] = None
    effective_from: datetime
    effective_to: Optional[datetime] = None
    is_active: bool
    is_demo: bool
    notes: Optional[str] = None
    created_at: datetime


class TariffPolicyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    organization_id: int
    code: str
    name: str
    service_type: str
    currency: str
    is_active: bool
    is_demo: bool
    created_at: datetime
    active_version: Optional[TariffVersionResponse] = None


class QuotationRequest(BaseModel):
    organization_id: Optional[int] = None
    origin_branch_id: Optional[int] = None
    dest_branch_id: Optional[int] = None
    service_type: str = Field("STANDARD", pattern="^(STANDARD|EXPRESS|SAME_DAY|OVERNIGHT)$")
    parcel_category: str = Field("GENERAL", max_length=50)
    sender_city: Optional[str] = None
    sender_district: Optional[str] = None
    sender_state: str = Field("Tamil Nadu", max_length=100)
    receiver_city: Optional[str] = None
    receiver_district: Optional[str] = None
    receiver_state: str = Field("Tamil Nadu", max_length=100)
    origin_latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    origin_longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    dest_latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    dest_longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    weight_kg: Decimal = Field(..., gt=0, le=500)
    length_cm: Decimal = Field(..., ge=1, le=300)
    width_cm: Decimal = Field(..., ge=1, le=300)
    height_cm: Decimal = Field(..., ge=1, le=300)
    is_fragile: bool = False
    is_remote_area: bool = False
    is_cod: bool = False
    cod_amount: Decimal = Field(Decimal("0.00"), ge=0, le=200000)
    payment_method_preference: str = Field(
        "ONLINE",
        pattern="^(ONLINE|UPI|CARD|CASH_ON_PICKUP|CASH_ON_DELIVERY|COD|CORPORATE_CREDIT)$",
    )
    promo_discount_pct: Optional[Decimal] = Field(None, ge=0, le=50)


class QuotationLineItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    item_code: str
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    is_taxable: bool
    sort_order: int


class QuotationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    quotation_number: str
    customer_id: Optional[int] = None
    organization_id: int
    origin_branch_id: Optional[int] = None
    dest_branch_id: Optional[int] = None
    tariff_version_id: Optional[int] = None
    service_type: str
    parcel_category: str
    sender_city: Optional[str] = None
    sender_district: Optional[str] = None
    receiver_city: Optional[str] = None
    receiver_district: Optional[str] = None
    actual_weight_kg: Decimal
    volumetric_weight_kg: Decimal
    chargeable_weight_kg: Decimal
    distance_km: Decimal
    distance_provider: str
    distance_is_estimated: bool
    estimated_transit_minutes: int
    estimated_delivery_days: int
    currency: str
    base_charge: Decimal
    distance_charge: Decimal
    weight_charge: Decimal
    service_surcharge: Decimal
    handling_surcharge: Decimal
    cod_fee: Decimal
    additional_charges: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    is_cod: bool
    cod_amount: Decimal
    payment_method_preference: str
    status: str
    expires_at: datetime
    accepted_at: Optional[datetime] = None
    parcel_id: Optional[int] = None
    is_demo: bool
    created_at: datetime
    line_items: List[QuotationLineItemResponse] = Field(default_factory=list)


class PaymentCreateOrderRequest(BaseModel):
    parcel_id: int
    quotation_id: Optional[int] = None
    provider: Optional[str] = Field(None, pattern="^(DEMO|RAZORPAY|CASH|CORPORATE_CREDIT)$")
    payment_method: str = Field("UPI", pattern="^(ONLINE|UPI|CARD|CASH_ON_PICKUP|CASH_ON_DELIVERY|COD|CORPORATE_CREDIT)$")
    idempotency_key: Optional[str] = Field(None, min_length=4, max_length=128)


class PaymentVerifyRequest(BaseModel):
    provider_payment_id: Optional[str] = Field(None, max_length=128)
    provider_signature: Optional[str] = Field(None, max_length=256)
    amount: Optional[Decimal] = Field(None, gt=0)
    currency: str = Field("INR", min_length=3, max_length=8)
    simulate_outcome: Optional[str] = Field("CAPTURED", pattern="^(CAPTURED|AUTHORIZED|FAILED|CANCELLED)$")
    failure_reason: Optional[str] = Field(None, max_length=500)

    @field_validator("provider_payment_id")
    @classmethod
    def reject_raw_card_or_pin(cls, v: Optional[str]) -> Optional[str]:
        if v:
            digits = "".join(ch for ch in v if ch.isdigit())
            if len(digits) >= 13 and v.replace(" ", "").replace("-", "").isdigit():
                raise ValueError("Never transmit raw card numbers in payment references.")
        return v


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    payment_ref: str
    parcel_id: int
    quotation_id: Optional[int] = None
    organization_id: int
    customer_id: Optional[int] = None
    provider: str
    payment_method: str
    currency: str
    expected_amount: Decimal
    authorized_amount: Decimal
    captured_amount: Decimal
    refunded_amount: Decimal
    provider_order_id: Optional[str] = None
    provider_payment_id: Optional[str] = None
    status: str
    checkout_url: Optional[str] = None
    failure_reason: Optional[str] = None
    is_demo: bool
    authorized_at: Optional[datetime] = None
    captured_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: datetime

    @computed_field
    @property
    def is_simulated(self) -> bool:
        return bool(self.is_demo or (self.provider or "").upper() in {"DEMO", "CASH"})

    @computed_field
    @property
    def simulation_label(self) -> Optional[str]:
        if self.is_demo or (self.provider or "").upper() == "DEMO":
            return "TEST_TRANSACTION"
        return None


class CashCollectionRequest(BaseModel):
    parcel_id: int
    collected_shipping_amount: Decimal = Field(..., ge=0)
    collection_stage: str = Field("DELIVERY", pattern="^(PICKUP|DELIVERY)$")
    notes: Optional[str] = Field(None, max_length=500)


class CODCollectionRequest(BaseModel):
    parcel_id: int
    collected_merchant_cod_amount: Decimal = Field(..., ge=0)
    collected_shipping_amount: Decimal = Field(Decimal("0.00"), ge=0)
    payment_mode: str = Field("CASH", pattern="^(CASH|UPI_QR|POS_CARD)$")
    notes: Optional[str] = Field(None, max_length=500)


class CashRemittanceCreateRequest(BaseModel):
    branch_id: int
    cash_collection_ids: List[int] = Field(default_factory=list)
    cod_collection_ids: List[int] = Field(default_factory=list)
    declared_shipping_cash: Decimal = Field(Decimal("0.00"), ge=0)
    declared_cod_cash: Decimal = Field(Decimal("0.00"), ge=0)
    notes: Optional[str] = Field(None, max_length=1000)


class CashRemittanceAcknowledgeRequest(BaseModel):
    verified_total: Decimal = Field(..., ge=0)
    discrepancy_notes: Optional[str] = Field(None, max_length=1000)


class RefundRequestCreate(BaseModel):
    payment_id: Optional[int] = None
    parcel_id: int
    requested_amount: Decimal = Field(..., gt=0)
    reason: str = Field(..., min_length=3, max_length=500)
    trigger_type: str = Field("CANCELLATION", pattern="^(CANCELLATION|FAILED_DELIVERY|OVERCHARGE|DUPLICATE_PAYMENT|MANUAL|COMPENSATION)$")
    idempotency_key: Optional[str] = Field(None, min_length=4, max_length=128)


class RefundActionRequest(BaseModel):
    action: str = Field(..., pattern="^(REVIEW|APPROVE|REJECT|EXECUTE)$")
    approved_amount: Optional[Decimal] = Field(None, gt=0)
    notes: Optional[str] = Field(None, max_length=500)


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    refund_ref: str
    payment_id: int
    parcel_id: int
    organization_id: int
    requested_by_id: Optional[int] = None
    reviewed_by_id: Optional[int] = None
    approved_by_id: Optional[int] = None
    currency: str
    requested_amount: Decimal
    approved_amount: Optional[Decimal] = None
    reason: str
    trigger_type: str
    status: str
    requires_maker_checker: bool
    provider_refund_id: Optional[str] = None
    failure_reason: Optional[str] = None
    credit_note_id: Optional[int] = None
    is_demo: bool
    requested_at: datetime
    approved_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class ExpenseCreateRequest(BaseModel):
    organization_id: Optional[int] = None
    branch_id: Optional[int] = None
    parcel_id: Optional[int] = None
    manifest_id: Optional[int] = None
    vehicle_id: Optional[int] = None
    driver_id: Optional[int] = None
    category: str = Field(..., pattern="^(FUEL|TOLL|VEHICLE_MAINTENANCE|AGENT_ALLOWANCE|BRANCH_HANDLING|PACKAGING|DAMAGE_CLAIM|OTHER)$")
    amount: Decimal = Field(..., gt=0)
    tax_amount: Decimal = Field(Decimal("0.00"), ge=0)
    description: str = Field(..., min_length=3, max_length=500)
    receipt_reference: Optional[str] = Field(None, max_length=255)
    receipt_mime_type: Optional[str] = Field(None, max_length=80)
    incurred_at: Optional[datetime] = None

    @field_validator("receipt_mime_type")
    @classmethod
    def validate_receipt_mime(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            allowed = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
            if v.lower() not in allowed:
                raise ValueError(f"Unsupported receipt MIME type '{v}'. Allowed: {sorted(allowed)}")
        return v


class ExpenseActionRequest(BaseModel):
    action: str = Field(..., pattern="^(APPROVE|REJECT)$")
    notes: Optional[str] = Field(None, max_length=500)


class SettlementPrepareRequest(BaseModel):
    organization_id: Optional[int] = None
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    platform_commission_pct: Decimal = Field(Decimal("5.00"), ge=0, le=50)
    gateway_fee_pct: Decimal = Field(Decimal("2.00"), ge=0, le=15)
    notes: Optional[str] = Field(None, max_length=1000)


class SettlementActionRequest(BaseModel):
    action: str = Field(..., pattern="^(APPROVE|MARK_PAID|DISPUTE)$")
    payout_reference: Optional[str] = Field(None, max_length=128)
    notes: Optional[str] = Field(None, max_length=1000)


class ReconciliationRunRequest(BaseModel):
    organization_id: Optional[int] = None
    branch_id: Optional[int] = None
    reconciliation_type: str = Field(
        "CASH_REMITTANCE",
        pattern="^(CASH_REMITTANCE|COD_SETTLEMENT|GATEWAY_BATCH|INVOICE_LEDGER)$",
    )
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    actual_amount: Optional[Decimal] = Field(None, ge=0)
    notes: Optional[str] = Field(None, max_length=1000)


class ReconciliationResolveRequest(BaseModel):
    resolved_notes: str = Field(..., min_length=3, max_length=1000)


class FinanceOverviewResponse(BaseModel):
    organization_id: Optional[int] = None
    currency: str = "INR"
    total_invoiced_inr: Decimal
    captured_payments_inr: Decimal
    pending_payments_inr: Decimal
    refunded_inr: Decimal
    cod_collected_liability_inr: Decimal
    cod_pending_remittance_inr: Decimal
    shipping_cash_collected_inr: Decimal
    approved_expenses_inr: Decimal
    net_shipping_margin_inr: Decimal
    pending_refunds_count: int
    pending_settlements_count: int
    open_reconciliation_discrepancies: int
    generated_at: datetime
    metadata: Dict[str, Any] = Field(default_factory=dict)
