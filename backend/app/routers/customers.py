from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.user import CustomerAdminCreate, CustomerAdminUpdate, UserResponse
from app.schemas.parcel import ParcelResponse
from app.schemas.auth import CustomerProfileUpdateRequest
from app.models.customer_ops import CustomerAddress
from app.models.user import User
from app.services.customer_service import CustomerService
from app.dependencies.auth_deps import require_branch_manager_or_higher, require_org_admin, require_staff, require_verified_customer_or_staff, get_current_user

router = APIRouter(prefix="/customers", tags=["Customers"])


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_customer(
    data: CustomerAdminCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Creates an individual customer account with optional saved address profile."""
    return CustomerService.create_customer_admin(db, current_user, data)


@router.get("", response_model=List[UserResponse])
def list_customers(
    search: Optional[str] = Query(None, description="Search by customer name, email, or phone"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """Lists registered customer profiles (Staff only)."""
    return CustomerService.list_customers(db, current_user, search=search)


@router.get("/me/profile", response_model=UserResponse)
def get_my_customer_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Retrieves profile and saved default addresses for currently authenticated customer."""
    return CustomerService.get_customer(db, current_user, current_user.id)


@router.put("/me/profile", response_model=UserResponse)
def update_my_customer_profile(
    data: CustomerProfileUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Updates profile details, company, and default addresses for currently authenticated customer."""
    return CustomerService.update_customer_profile(db, current_user, data)


class CustomerAddressPayload(BaseModel):
    label: str = Field(..., min_length=1, max_length=60)
    contact_name: str = Field(..., min_length=2, max_length=120)
    contact_phone: str = Field(..., min_length=5, max_length=32)
    address_line: str = Field(..., min_length=5, max_length=500)
    landmark: Optional[str] = Field(None, max_length=200)
    city: str = Field(..., min_length=2, max_length=100)
    district: Optional[str] = Field("Virudhunagar", max_length=80)
    state: str = Field("Tamil Nadu", min_length=2, max_length=80)
    pincode: str = Field(..., pattern=r"^\d{6}$")
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    is_default_pickup: bool = False
    is_default_delivery: bool = False


def _serialize_addr(a: CustomerAddress) -> Dict[str, Any]:
    return {
        "id": a.id,
        "user_id": a.user_id,
        "label": a.label,
        "contact_name": a.contact_name,
        "contact_phone": a.contact_phone,
        "address_line": a.address_line,
        "landmark": a.landmark,
        "city": a.city,
        "district": a.district,
        "state": a.state,
        "pincode": a.pincode,
        "latitude": float(a.latitude) if a.latitude is not None else None,
        "longitude": float(a.longitude) if a.longitude is not None else None,
        "is_default_pickup": bool(a.is_default_pickup),
        "is_default_delivery": bool(a.is_default_delivery),
    }


@router.get("/me/addresses", response_model=List[Dict[str, Any]])
def list_my_addresses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lists saved address-book entries for the authenticated customer."""
    rows = (
        db.query(CustomerAddress)
        .filter(CustomerAddress.user_id == current_user.id, CustomerAddress.is_active == True)
        .order_by(CustomerAddress.is_default_pickup.desc(), CustomerAddress.id.desc())
        .all()
    )
    return [_serialize_addr(a) for a in rows]


@router.post("/me/addresses", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_my_address(
    payload: CustomerAddressPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Creates a saved address in the authenticated user's address book."""
    if payload.is_default_pickup:
        db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).update({"is_default_pickup": False})
    if payload.is_default_delivery:
        db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id).update({"is_default_delivery": False})
    addr = CustomerAddress(user_id=current_user.id, **payload.model_dump())
    db.add(addr)
    db.commit()
    db.refresh(addr)
    return _serialize_addr(addr)


@router.put("/me/addresses/{address_id}", response_model=Dict[str, Any])
def update_my_address(
    address_id: int,
    payload: CustomerAddressPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Updates an existing address-book entry owned by the authenticated user."""
    addr = db.query(CustomerAddress).filter(CustomerAddress.id == address_id, CustomerAddress.user_id == current_user.id, CustomerAddress.is_active == True).first()
    if not addr:
        raise HTTPException(status_code=404, detail="Saved address not found.")
    if payload.is_default_pickup:
        db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id, CustomerAddress.id != addr.id).update({"is_default_pickup": False})
    if payload.is_default_delivery:
        db.query(CustomerAddress).filter(CustomerAddress.user_id == current_user.id, CustomerAddress.id != addr.id).update({"is_default_delivery": False})
    for k, v in payload.model_dump().items():
        setattr(addr, k, v)
    db.commit()
    db.refresh(addr)
    return _serialize_addr(addr)


@router.delete("/me/addresses/{address_id}", response_model=Dict[str, Any])
def delete_my_address(
    address_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Soft-deletes a saved address-book entry owned by the authenticated user."""
    addr = db.query(CustomerAddress).filter(CustomerAddress.id == address_id, CustomerAddress.user_id == current_user.id, CustomerAddress.is_active == True).first()
    if not addr:
        raise HTTPException(status_code=404, detail="Saved address not found.")
    addr.is_active = False
    db.commit()
    return {"deleted": True, "id": addr.id}


@router.get("/me/parcels", response_model=List[ParcelResponse])
def get_my_customer_parcels(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff)
):
    """Retrieves consignment history for currently authenticated customer."""
    return CustomerService.get_customer_parcels(db, current_user, current_user.id)


@router.get("/{customer_id}", response_model=UserResponse)
def get_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Retrieves customer profile and default addresses (scoped)."""
    return CustomerService.get_customer(db, current_user, customer_id)


@router.patch("/{customer_id}", response_model=UserResponse)
def update_customer_admin(
    customer_id: int,
    data: CustomerAdminUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Updates permitted customer contact, address book, or suspension state."""
    return CustomerService.update_customer_admin(db, current_user, customer_id, data)


@router.delete("/{customer_id}", response_model=Dict[str, Any])
def delete_or_anonymize_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Safely deletes unused customer accounts or anonymizes PII when parcel/invoice history exists."""
    return CustomerService.delete_or_anonymize_customer(db, current_user, customer_id)


@router.get("/{customer_id}/parcels", response_model=List[ParcelResponse])
def get_customer_parcels(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Retrieves shipment history for a customer."""
    return CustomerService.get_customer_parcels(db, current_user, customer_id)
