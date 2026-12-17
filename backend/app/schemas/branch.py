import math
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Any, Dict, List, Optional
from datetime import datetime
from app.models.enums import OperatingStatus


class BranchBase(BaseModel):
    branch_code: str = Field(..., min_length=2, max_length=50)
    branch_name: str = Field(..., min_length=2, max_length=255)
    is_hub: bool = False
    hub_type: Optional[str] = None
    parent_hub_id: Optional[int] = None
    manager_id: Optional[int] = None
    handling_capacity_kg: Optional[float] = Field(None, gt=0)
    address: str = Field(..., min_length=5)
    pincode: str = Field(..., min_length=3, max_length=20)
    city: str = Field(..., min_length=2, max_length=100)
    district: Optional[str] = None
    state: str = Field(..., min_length=2, max_length=100)
    country: str = "India"
    contact_email: EmailStr
    contact_phone: str = Field(..., min_length=5, max_length=50)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    operating_status: OperatingStatus = OperatingStatus.ACTIVE
    is_active: bool = True
    source_type: str = "VERIFIED_OPERATIONAL"
    source_reference: Optional[str] = None
    verification_status: str = "VERIFIED"
    is_demo: bool = False

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v):
                raise ValueError("Latitude must be a finite number")
            if not (-90.0 <= v <= 90.0):
                raise ValueError("Latitude must be between -90.0 and 90.0 degrees")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v):
                raise ValueError("Longitude must be a finite number")
            if not (-180.0 <= v <= 180.0):
                raise ValueError("Longitude must be between -180.0 and 180.0 degrees")
        return v


class BranchCreate(BranchBase):
    organization_id: Optional[int] = None


class BranchUpdate(BaseModel):
    branch_name: Optional[str] = None
    is_hub: Optional[bool] = None
    hub_type: Optional[str] = None
    parent_hub_id: Optional[int] = None
    manager_id: Optional[int] = None
    handling_capacity_kg: Optional[float] = None
    address: Optional[str] = None
    pincode: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    contact_email: Optional[EmailStr] = None
    contact_phone: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    operating_status: Optional[OperatingStatus] = None
    is_active: Optional[bool] = None
    verification_status: Optional[str] = None

    @field_validator("latitude")
    @classmethod
    def validate_latitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v):
                raise ValueError("Latitude must be a finite number")
            if not (-90.0 <= v <= 90.0):
                raise ValueError("Latitude must be between -90.0 and 90.0 degrees")
        return v

    @field_validator("longitude")
    @classmethod
    def validate_longitude(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if math.isnan(v) or math.isinf(v):
                raise ValueError("Longitude must be a finite number")
            if not (-180.0 <= v <= 180.0):
                raise ValueError("Longitude must be between -180.0 and 180.0 degrees")
        return v


class BranchResponse(BranchBase):
    id: int
    organization_id: int
    parent_hub_name: Optional[str] = None
    manager_name: Optional[str] = None
    employee_count: int = 0
    vehicle_count: int = 0
    active_shipment_count: int = 0
    connected_branches_count: int = 0
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AssignHubRequest(BaseModel):
    parent_hub_id: Optional[int] = Field(None, description="Hub ID to assign branch under, or null to detach")


class HubSuggestionItem(BaseModel):
    hub_id: int
    hub_code: str
    hub_name: str
    hub_type: Optional[str] = None
    city: str
    road_distance_km: float
    duration_min: float
    distance_source: str
    handling_capacity_kg: Optional[float] = None
    connected_branches_count: int
    score: float
    reason: str


class BranchDetailResponse(BaseModel):
    branch: BranchResponse
    connected_hub: Optional[BranchResponse] = None
    connected_branches: List[BranchResponse] = []
    employees: List[Dict[str, Any]] = []
    vehicles: List[Dict[str, Any]] = []
    shipments: List[Dict[str, Any]] = []
    active_transfers: List[Dict[str, Any]] = []


class BranchDashboardResponse(BaseModel):
    branch_id: int
    branch_code: str
    branch_name: str
    city: str
    operating_status: OperatingStatus
    is_active: bool
    total_assigned_employees: int
    stationed_vehicles: int
    active_inbound_parcels: int
    active_outbound_parcels: int
