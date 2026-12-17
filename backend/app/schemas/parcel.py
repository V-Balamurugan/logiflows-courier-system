import math
import re
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List
from datetime import datetime
from app.models.enums import ServiceType, PaymentStatus, ParcelStatus

PROHIBITED_CARGO_KEYWORDS = {
    "explosive", "explosives", "firearm", "firearms", "hazardous",
    "flammable", "contraband", "radioactive", "biohazard", "ammunition"
}


class ParcelQuoteRequest(BaseModel):
    weight_kg: float = Field(..., ge=0.01, le=500.0, description="Actual physical weight in kg (0.01 - 500.0)")
    length_cm: float = Field(..., ge=1.0, le=300.0, description="Package length in cm (1.0 - 300.0)")
    width_cm: float = Field(..., ge=1.0, le=300.0, description="Package width in cm (1.0 - 300.0)")
    height_cm: float = Field(..., ge=1.0, le=300.0, description="Package height in cm (1.0 - 300.0)")
    service_type: ServiceType = ServiceType.STANDARD
    origin_pincode: Optional[str] = None
    dest_pincode: Optional[str] = None

    @field_validator("weight_kg", "length_cm", "width_cm", "height_cm")
    @classmethod
    def validate_finite(cls, v: float, info) -> float:
        if math.isnan(v) or math.isinf(v):
            raise ValueError(f"{info.field_name} must be a valid finite number")
        return v

    @field_validator("origin_pincode", "dest_pincode")
    @classmethod
    def validate_pincodes(cls, v: Optional[str], info) -> Optional[str]:
        if v:
            clean = v.strip()
            if not re.match(r"^\d{4,10}$", clean):
                raise ValueError(f"{info.field_name} must be a valid 4-10 digit numeric postal code")
            return clean
        return v


class ParcelQuoteResponse(BaseModel):
    weight_kg: float
    volumetric_weight_kg: float
    chargeable_weight_kg: float
    base_charge: float
    weight_charge: float
    service_charge: float
    tax_amount: float
    total_charge: float
    estimated_delivery_days: int


class ParcelCreate(BaseModel):
    origin_branch_id: int
    dest_branch_id: int
    origin_hub_id: Optional[int] = None
    dest_hub_id: Optional[int] = None
    company_name: Optional[str] = None
    company_code: Optional[str] = None
    origin_branch_name: Optional[str] = None
    origin_branch_code: Optional[str] = None
    dest_branch_name: Optional[str] = None
    dest_branch_code: Optional[str] = None
    origin_hub_name: Optional[str] = None
    dest_hub_name: Optional[str] = None

    sender_name: str = Field(..., min_length=2, max_length=255)
    sender_phone: str = Field(..., min_length=5, max_length=50)
    sender_email: Optional[EmailStr] = None
    sender_address: str = Field(..., min_length=5)
    sender_city: str = Field(..., min_length=2)
    sender_state: str = Field(..., min_length=2)
    sender_pincode: str = Field(..., min_length=3)

    receiver_name: str = Field(..., min_length=2, max_length=255)
    receiver_phone: str = Field(..., min_length=5, max_length=50)
    receiver_email: Optional[EmailStr] = None
    receiver_address: str = Field(..., min_length=5)
    receiver_city: str = Field(..., min_length=2)
    receiver_state: str = Field(..., min_length=2)
    receiver_pincode: str = Field(..., min_length=3)
    origin_latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    origin_longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    dest_latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    dest_longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)

    weight_kg: float = Field(..., ge=0.01, le=500.0, description="Weight in kg (0.01 - 500.0)")
    length_cm: float = Field(..., ge=1.0, le=300.0, description="Length in cm (1.0 - 300.0)")
    width_cm: float = Field(..., ge=1.0, le=300.0, description="Width in cm (1.0 - 300.0)")
    height_cm: float = Field(..., ge=1.0, le=300.0, description="Height in cm (1.0 - 300.0)")
    service_type: ServiceType = ServiceType.STANDARD
    category: Optional[str] = Field("GENERAL", description="Shipment category: GENERAL, ELECTRONICS, APPAREL, DOCUMENTS")
    idempotency_key: Optional[str] = Field(None, description="Optional client idempotency key to prevent double-booking")
    location_confirmed: bool = False
    direct_delivery_requested: bool = False
    pickup_window_start: Optional[datetime] = None
    pickup_window_end: Optional[datetime] = None
    quotation_id: Optional[int] = None
    payment_method_preference: str = Field(
        "ONLINE",
        pattern="^(ONLINE|UPI|CARD|CASH_ON_PICKUP|CASH_ON_DELIVERY|COD|CORPORATE_CREDIT)$",
    )
    is_cod: bool = False
    cod_amount: float = Field(0.0, ge=0.0, le=200000.0)
    notes: Optional[str] = None

    @field_validator("weight_kg", "length_cm", "width_cm", "height_cm", "origin_latitude", "origin_longitude", "dest_latitude", "dest_longitude")
    @classmethod
    def validate_finite(cls, v: Optional[float], info) -> Optional[float]:
        if v is not None and (math.isnan(v) or math.isinf(v)):
            raise ValueError(f"{info.field_name} must be a valid finite number")
        return v

    @field_validator("sender_pincode", "receiver_pincode")
    @classmethod
    def validate_postal_codes(cls, v: str, info) -> str:
        clean = v.strip()
        if not re.match(r"^\d{4,10}$", clean):
            raise ValueError(f"{info.field_name} must be a valid 4-10 digit numeric postal code")
        return clean

    @field_validator("notes")
    @classmethod
    def validate_prohibited_items(cls, v: Optional[str]) -> Optional[str]:
        if v:
            lower = v.lower()
            for kw in PROHIBITED_CARGO_KEYWORDS:
                if re.search(rf"\b{kw}\b", lower):
                    raise ValueError(f"Prohibited cargo declaration detected: '{kw}'. Consignment cannot be booked.")
        return v


class ParcelUpdate(BaseModel):
    dest_branch_id: Optional[int] = None
    receiver_name: Optional[str] = None
    receiver_phone: Optional[str] = None
    receiver_address: Optional[str] = None
    receiver_city: Optional[str] = None
    receiver_state: Optional[str] = None
    receiver_pincode: Optional[str] = None
    notes: Optional[str] = None


class ParcelCancelRequest(BaseModel):
    cancellation_reason: str = Field(..., min_length=3, max_length=500)


class ParcelReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(APPROVE|REQUEST_CORRECTION|REJECT)$")
    origin_branch_id: Optional[int] = None
    dest_branch_id: Optional[int] = None
    origin_hub_id: Optional[int] = None
    dest_hub_id: Optional[int] = None
    confirm_shipment_plan: bool = True
    notes: Optional[str] = Field(None, max_length=1000)


class PaymentRecordRequest(BaseModel):
    amount: float = Field(..., gt=0, description="Payment transaction amount")
    payment_method: str = Field(..., min_length=2, max_length=50, description="Payment method: CARD, UPI, NET_BANKING, CASH")
    transaction_reference: str = Field(..., min_length=3, max_length=100, description="External transaction ID or receipt reference")
    is_success: bool = Field(True, description="Whether the payment was successfully captured")
    failure_reason: Optional[str] = Field(None, description="Reason if payment failed")


class TrackingEventResponse(BaseModel):
    id: int
    status: ParcelStatus
    location_name: Optional[str] = None
    remarks: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ParcelResponse(BaseModel):
    id: int
    tracking_number: str
    customer_id: Optional[int] = None
    origin_branch_id: int
    dest_branch_id: int
    origin_hub_id: Optional[int] = None
    dest_hub_id: Optional[int] = None
    company_name: Optional[str] = None
    company_code: Optional[str] = None
    origin_branch_name: Optional[str] = None
    origin_branch_code: Optional[str] = None
    dest_branch_name: Optional[str] = None
    dest_branch_code: Optional[str] = None
    origin_hub_name: Optional[str] = None
    dest_hub_name: Optional[str] = None

    sender_name: str
    sender_phone: str
    sender_email: Optional[str] = None
    sender_address: str
    sender_city: str
    sender_state: str
    sender_pincode: str
    sender_district: Optional[str] = None

    receiver_name: str
    receiver_phone: str
    receiver_email: Optional[str] = None
    receiver_address: str
    receiver_city: str
    receiver_state: str
    receiver_pincode: str
    receiver_district: Optional[str] = None
    origin_latitude: Optional[float] = None
    origin_longitude: Optional[float] = None
    dest_latitude: Optional[float] = None
    dest_longitude: Optional[float] = None

    weight_kg: float
    length_cm: float
    width_cm: float
    height_cm: float
    volumetric_weight_kg: float

    service_type: ServiceType
    base_charge: float
    weight_charge: float
    service_charge: float
    tax_amount: float
    total_charge: float
    payment_status: PaymentStatus
    payment_method: Optional[str] = None
    payment_method_preference: Optional[str] = None
    quotation_id: Optional[int] = None
    is_cod: bool = False
    cod_amount: float = 0.0
    cod_service_fee: float = 0.0
    discount_amount: float = 0.0
    cgst_amount: float = 0.0
    sgst_amount: float = 0.0
    igst_amount: float = 0.0
    dispatch_held_for_payment: bool = False
    transaction_reference: Optional[str] = None
    paid_at: Optional[datetime] = None

    delivery_status: ParcelStatus
    direct_delivery_authorized: bool = False
    direct_delivery_reason: Optional[str] = None
    review_status: str = "PENDING_REVIEW"
    reviewed_by_id: Optional[int] = None
    reviewed_by_name: Optional[str] = None
    reviewed_by_employee_code: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    approved_by_id: Optional[int] = None
    approved_by_name: Optional[str] = None
    approved_by_employee_code: Optional[str] = None
    approved_at: Optional[datetime] = None
    review_notes: Optional[str] = None
    shipment_plan_confirmed: bool = False
    sorted_by_id: Optional[int] = None
    sorted_by_name: Optional[str] = None
    sorted_by_employee_code: Optional[str] = None
    sorted_at: Optional[datetime] = None
    assigned_agent_id: Optional[int] = None
    assigned_agent_name: Optional[str] = None
    assigned_agent_employee_code: Optional[str] = None
    assigned_vehicle_number: Optional[str] = None
    assigned_vehicle_type: Optional[str] = None
    active_assignment_id: Optional[int] = None
    active_assignment_type: Optional[str] = None
    active_assignment_stage: Optional[str] = None
    current_location: Optional[str] = None
    qr_code_data: Optional[str] = None
    notes: Optional[str] = None

    booking_date: datetime
    expected_delivery_date: Optional[datetime] = None
    actual_delivery_date: Optional[datetime] = None
    cancellation_reason: Optional[str] = None

    created_at: datetime
    updated_at: Optional[datetime] = None
    tracking_history: Optional[List[TrackingEventResponse]] = []

    class Config:
        from_attributes = True


class PublicParcelResponse(BaseModel):
    tracking_number: str
    origin_city: str
    dest_city: str
    service_type: ServiceType
    delivery_status: ParcelStatus
    direct_delivery_authorized: bool = False
    direct_delivery_reason: Optional[str] = None
    review_status: str = "PENDING_REVIEW"
    reviewed_by_id: Optional[int] = None
    reviewed_by_name: Optional[str] = None
    reviewed_by_employee_code: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    approved_by_id: Optional[int] = None
    approved_by_name: Optional[str] = None
    approved_by_employee_code: Optional[str] = None
    approved_at: Optional[datetime] = None
    review_notes: Optional[str] = None
    shipment_plan_confirmed: bool = False
    sorted_by_id: Optional[int] = None
    sorted_by_name: Optional[str] = None
    sorted_by_employee_code: Optional[str] = None
    sorted_at: Optional[datetime] = None
    assigned_agent_id: Optional[int] = None
    assigned_agent_name: Optional[str] = None
    assigned_agent_employee_code: Optional[str] = None
    assigned_vehicle_number: Optional[str] = None
    assigned_vehicle_type: Optional[str] = None
    active_assignment_id: Optional[int] = None
    active_assignment_type: Optional[str] = None
    active_assignment_stage: Optional[str] = None
    current_location: Optional[str] = None
    booking_date: datetime
    expected_delivery_date: Optional[datetime] = None
    actual_delivery_date: Optional[datetime] = None
    tracking_history: List[TrackingEventResponse] = []
