"""Booking orchestration, connected ShipmentJourney timeline, leg alternative selection, and linehaul APIs."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import (
    get_current_user,
    require_branch_manager_or_higher,
    require_staff,
    resolve_scoped_org_id,
)
from app.models.branch import Branch
from app.models.enums import OperatingStatus, ServiceType, UserRole
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.parcel import ParcelCreate
from app.services.geography_service import point_in_tamil_nadu
from app.services.journey_service import JourneyService
from app.services.location_service import TamilNaduLocationService
from app.services.parcel_service import ParcelService
from app.services.pickup_assignment_service import PickupAssignmentService
from app.services.routing.local import haversine_km
from app.services.service_area_service import ServiceAreaService

router = APIRouter(tags=["Doorstep Bookings & Shipment Journeys"])


class DoorstepBookingRequest(BaseModel):
    organization_id: Optional[int] = None
    sender_name: str = Field(..., min_length=2, max_length=150)
    sender_phone: str = Field(..., min_length=7, max_length=30)
    sender_email: Optional[str] = None
    sender_address: str = Field(..., min_length=4, max_length=500)
    sender_city: str = Field(..., min_length=2, max_length=100)
    sender_district: Optional[str] = None
    sender_state: str = "Tamil Nadu"
    sender_pincode: str = Field(..., min_length=6, max_length=10)
    origin_latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    origin_longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)

    receiver_name: str = Field(..., min_length=2, max_length=150)
    receiver_phone: str = Field(..., min_length=7, max_length=30)
    receiver_email: Optional[str] = None
    receiver_address: str = Field(..., min_length=4, max_length=500)
    receiver_city: str = Field(..., min_length=2, max_length=100)
    receiver_district: Optional[str] = None
    receiver_state: str = "Tamil Nadu"
    receiver_pincode: str = Field(..., min_length=6, max_length=10)
    dest_latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    dest_longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)

    origin_branch_id: Optional[int] = None
    dest_branch_id: Optional[int] = None
    weight_kg: float = Field(2.0, gt=0.0, le=5000.0)
    length_cm: float = Field(25.0, gt=0.0)
    width_cm: float = Field(20.0, gt=0.0)
    height_cm: float = Field(15.0, gt=0.0)
    service_type: ServiceType = ServiceType.EXPRESS
    pickup_window_start: Optional[datetime] = None
    pickup_window_end: Optional[datetime] = None
    delivery_window_start: Optional[datetime] = None
    delivery_window_end: Optional[datetime] = None
    special_instructions: Optional[str] = None
    location_confirmed: bool = True
    auto_dispatch_pickup: bool = True
    quotation_id: Optional[int] = None
    payment_method_preference: str = Field(
        "ONLINE",
        pattern="^(ONLINE|UPI|CARD|CASH_ON_PICKUP|CASH_ON_DELIVERY|COD|CORPORATE_CREDIT)$",
    )
    is_cod: bool = False
    cod_amount: float = Field(0.0, ge=0.0, le=200000.0)
    idempotency_key: Optional[str] = None


class SelectAlternativeRequest(BaseModel):
    alternative_id: str = Field(..., min_length=2, max_length=64)
    reason: Optional[str] = None


def _lookup_parcel_or_404(db: Session, tracking_or_id: str) -> Parcel:
    if tracking_or_id.isdigit():
        parcel = db.query(Parcel).filter(Parcel.id == int(tracking_or_id)).first()
    else:
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_or_id.strip()).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    return parcel


@router.post("/bookings", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_doorstep_booking(
    payload: DoorstepBookingRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """
    Create a Tamil Nadu doorstep shipment booking with geocoding, TN boundary enforcement,
    automatic nearest feasible origin branch + destination branch selection, multi-leg journey,
    and Rapido-style nearby pickup dispatch.
    """
    org_id = payload.organization_id or scoped_org_id or current_user.organization_id
    if not org_id:
        first_org = db.query(Organization).filter(Organization.is_active == True).order_by(Organization.id.asc()).first()
        if not first_org:
            raise HTTPException(status_code=400, detail="No active courier organization available")
        org_id = first_org.id

    # Geocode missing sender/receiver coordinates
    s_lat, s_lng = payload.origin_latitude, payload.origin_longitude
    s_dist = payload.sender_district
    if s_lat is None or s_lng is None:
        geo_s = TamilNaduLocationService.geocode(
            address=payload.sender_address,
            city=payload.sender_city,
            district=payload.sender_district or "",
            pincode=payload.sender_pincode,
            db=db,
        )
        if not geo_s.get("inside_tamil_nadu") or geo_s.get("latitude") is None:
            raise HTTPException(status_code=422, detail="Sender pickup address could not be verified inside Tamil Nadu.")
        s_lat, s_lng = float(geo_s["latitude"]), float(geo_s["longitude"])
        s_dist = s_dist or geo_s.get("district")

    r_lat, r_lng = payload.dest_latitude, payload.dest_longitude
    r_dist = payload.receiver_district
    if r_lat is None or r_lng is None:
        geo_r = TamilNaduLocationService.geocode(
            address=payload.receiver_address,
            city=payload.receiver_city,
            district=payload.receiver_district or "",
            pincode=payload.receiver_pincode,
            db=db,
        )
        if not geo_r.get("inside_tamil_nadu") or geo_r.get("latitude") is None:
            raise HTTPException(status_code=422, detail="Receiver destination address could not be verified inside Tamil Nadu.")
        r_lat, r_lng = float(geo_r["latitude"]), float(geo_r["longitude"])
        r_dist = r_dist or geo_r.get("district")

    if not point_in_tamil_nadu(s_lat, s_lng):
        raise HTTPException(status_code=422, detail="Sender pickup pin is outside Tamil Nadu boundary.")
    if not point_in_tamil_nadu(r_lat, r_lng):
        raise HTTPException(status_code=422, detail="Receiver destination pin is outside Tamil Nadu boundary.")

    from app.services.regional_service import RegionalActivationService

    sender_chk = RegionalActivationService.validate_point_serviceable(db, s_lat, s_lng, role_label="Sender pickup location")
    if not sender_chk["serviceable"]:
        raise HTTPException(status_code=422, detail=sender_chk["message_en"])
    receiver_chk = RegionalActivationService.validate_point_serviceable(db, r_lat, r_lng, role_label="Receiver destination")
    if not receiver_chk["serviceable"]:
        raise HTTPException(status_code=422, detail=receiver_chk["message_en"])
    if sender_chk.get("district_name"):
        s_dist = s_dist or sender_chk["district_name"]
    if receiver_chk.get("district_name"):
        r_dist = r_dist or receiver_chk["district_name"]

    # Auto-select feasible nearest origin branch
    branch_selection_meta = None
    if payload.origin_branch_id:
        origin_branch = db.query(Branch).filter(Branch.id == payload.origin_branch_id, Branch.is_active == True).first()
        if not origin_branch:
            raise HTTPException(status_code=400, detail="Selected origin branch not found")
        org_id = origin_branch.organization_id
    else:
        branch_selection_meta = ServiceAreaService.select_nearest_branch(
            db=db,
            organization_id=org_id,
            sender_lat=s_lat,
            sender_lng=s_lng,
            pincode=payload.sender_pincode,
            district=s_dist,
            weight_kg=payload.weight_kg,
        )
        origin_branch = branch_selection_meta["selected_branch"]

    # Auto-select nearest active destination branch in same org
    if payload.dest_branch_id:
        dest_branch = db.query(Branch).filter(Branch.id == payload.dest_branch_id, Branch.is_active == True).first()
        if not dest_branch:
            raise HTTPException(status_code=400, detail="Selected destination branch not found")
    else:
        dest_candidates = (
            db.query(Branch)
            .filter(
                Branch.organization_id == org_id,
                Branch.is_active == True,
                Branch.operating_status == OperatingStatus.ACTIVE,
                Branch.latitude.isnot(None),
                Branch.longitude.isnot(None),
            )
            .all()
        )
        if not dest_candidates:
            raise HTTPException(status_code=409, detail="No active destination branches available in courier network")
        dest_branch = min(
            dest_candidates,
            key=lambda b: haversine_km(r_lat, r_lng, float(b.latitude), float(b.longitude)),
        )

    parcel_req = ParcelCreate(
        origin_branch_id=origin_branch.id,
        dest_branch_id=dest_branch.id,
        sender_name=payload.sender_name,
        sender_phone=payload.sender_phone,
        sender_email=payload.sender_email,
        sender_address=payload.sender_address,
        sender_city=payload.sender_city,
        sender_state=payload.sender_state,
        sender_pincode=payload.sender_pincode,
        receiver_name=payload.receiver_name,
        receiver_phone=payload.receiver_phone,
        receiver_email=payload.receiver_email,
        receiver_address=payload.receiver_address,
        receiver_city=payload.receiver_city,
        receiver_state=payload.receiver_state,
        receiver_pincode=payload.receiver_pincode,
        origin_latitude=s_lat,
        origin_longitude=s_lng,
        dest_latitude=r_lat,
        dest_longitude=r_lng,
        location_confirmed=payload.location_confirmed,
        pickup_window_start=payload.pickup_window_start,
        pickup_window_end=payload.pickup_window_end,
        weight_kg=payload.weight_kg,
        length_cm=payload.length_cm,
        width_cm=payload.width_cm,
        height_cm=payload.height_cm,
        service_type=payload.service_type,
        quotation_id=payload.quotation_id,
        payment_method_preference=payload.payment_method_preference,
        is_cod=payload.is_cod,
        cod_amount=payload.cod_amount,
        notes=payload.special_instructions,
        idempotency_key=payload.idempotency_key,
    )
    parcel = ParcelService.create_parcel(db, current_user, parcel_req)
    parcel.sender_district = s_dist
    parcel.receiver_district = r_dist
    parcel.delivery_window_start = payload.delivery_window_start
    parcel.delivery_window_end = payload.delivery_window_end
    parcel.special_instructions = payload.special_instructions
    db.commit()
    db.refresh(parcel)

    JourneyService.create_journey_for_parcel(
        db=db,
        parcel=parcel,
        sender_lat=s_lat,
        sender_lng=s_lng,
        receiver_lat=r_lat,
        receiver_lng=r_lng,
    )

    from app.services.gpfd.dispatch_service import DispatchService
    gpfd_policy = DispatchService.get_effective_policy(db, org_id)
    gpfd_req = (
        None
        if parcel.dispatch_held_for_payment
        else DispatchService.enqueue_for_parcel(
            db=db,
            parcel=parcel,
            idempotency_key=payload.idempotency_key,
            commit=True,
        )
    )

    pickup_result = None
    if payload.auto_dispatch_pickup and not gpfd_policy.auto_dispatch_enabled and not parcel.dispatch_held_for_payment:
        pickup_result = PickupAssignmentService.create_and_dispatch_pickup(
            db=db,
            parcel=parcel,
            sender_lat=s_lat,
            sender_lng=s_lng,
            selected_branch=origin_branch,
            branch_selection_reason=branch_selection_meta["selection_reason"] if branch_selection_meta else "Dispatcher selected origin branch",
            branch_candidates=branch_selection_meta["candidates"] if branch_selection_meta else [],
            idempotency_key=payload.idempotency_key,
        )

    journey_view = JourneyService.serialize_journey(db, parcel, viewer=current_user)
    return {
        "parcel_id": parcel.id,
        "tracking_number": parcel.tracking_number,
        "total_charge": parcel.total_charge,
        "origin_branch": {
            "id": origin_branch.id,
            "branch_name": origin_branch.branch_name,
            "city": origin_branch.city,
        },
        "dest_branch": {
            "id": dest_branch.id,
            "branch_name": dest_branch.branch_name,
            "city": dest_branch.city,
        },
        "branch_selection_reason": branch_selection_meta["selection_reason"] if branch_selection_meta else None,
        "gpfd_dispatch_request": DispatchService.serialize_request(db, gpfd_req, include_offers=False)
        if gpfd_req
        else None,
        "pickup_dispatch": {
            "pickup_request_id": pickup_result["pickup_request"].id,
            "status": pickup_result["pickup_request"].status,
            "escalated": pickup_result.get("escalated", False),
            "offered_agent_id": pickup_result["offer"].agent_id if pickup_result.get("offer") else None,
            "offer_id": pickup_result["offer"].id if pickup_result.get("offer") else None,
        }
        if pickup_result
        else None,
        "journey": journey_view,
    }


@router.get("/shipments/{tracking_or_id}/journey", response_model=Dict[str, Any])
def get_shipment_journey(
    tracking_or_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve end-to-end connected ShipmentJourney legs with role-appropriate privacy."""
    parcel = _lookup_parcel_or_404(db, tracking_or_id)
    if current_user.role == UserRole.CUSTOMER and parcel.customer_id and parcel.customer_id != current_user.id:
        raise HTTPException(status_code=404, detail="Parcel not found")
    return JourneyService.serialize_journey(db, parcel, viewer=current_user, is_public=False)


@router.get("/tracking/public/{tracking_number}/journey", response_model=Dict[str, Any])
def get_public_shipment_journey(
    tracking_number: str,
    db: Session = Depends(get_db),
):
    """Public privacy-safe tracking journey endpoint hiding driver identities, phones, and street PII."""
    parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number.strip()).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Tracking number not found")
    return JourneyService.serialize_journey(db, parcel, viewer=None, is_public=True)


@router.post("/journeys/{journey_id}/legs/{leg_id}/select-alternative", response_model=Dict[str, Any])
def select_leg_route_alternative(
    journey_id: int,
    leg_id: int,
    payload: SelectAlternativeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Switch active alternative road route on a specific journey leg."""
    return JourneyService.select_leg_alternative(
        db=db,
        journey_id=journey_id,
        leg_id=leg_id,
        alternative_id=payload.alternative_id,
        actor_user=current_user,
        reason=payload.reason,
    )


@router.post("/shipments/{tracking_or_id}/dispatch-linehaul", response_model=Dict[str, Any])
def dispatch_interhub_linehaul_endpoint(
    tracking_or_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Advance shipment across Origin Hub -> A* Dijkstra Linehaul -> Destination Hub -> Destination Branch."""
    parcel = _lookup_parcel_or_404(db, tracking_or_id)
    return JourneyService.dispatch_interhub_linehaul(db, parcel, current_user)
