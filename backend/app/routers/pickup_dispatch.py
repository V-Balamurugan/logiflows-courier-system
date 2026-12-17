"""Rapido-style agent presence, GPS geofence telemetry, pickup offers, last-mile auto-dispatch, and delivery attempt APIs."""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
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
from app.models.dispatch_network import AgentPresence, AssignmentOffer, PickupRequest
from app.models.enums import ParcelStatus, UserRole
from app.models.parcel import Parcel
from app.models.user import User
from app.services.journey_service import JourneyService
from app.services.pickup_assignment_service import PickupAssignmentService

router = APIRouter(tags=["Rapido Pickup & Delivery Dispatch"])


class AgentAvailabilityRequest(BaseModel):
    is_online: bool
    is_available: Optional[bool] = None
    auto_accept_dedicated: Optional[bool] = None
    vehicle_id: Optional[int] = None
    branch_id: Optional[int] = None
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)


class AgentLocationRequest(BaseModel):
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    gps_accuracy_m: float = Field(15.0, ge=0.0)
    heading_deg: Optional[float] = Field(None, ge=0.0, le=360.0)
    speed_kmh: Optional[float] = Field(None, ge=0.0)
    is_simulated: bool = False


class OfferRejectRequest(BaseModel):
    reason: str = Field("Agent declined offer", min_length=2, max_length=255)


class OfferArriveRequest(BaseModel):
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    override_reason: Optional[str] = None


class OfferVerifyPickupRequest(BaseModel):
    scanned_code: str = Field(..., min_length=3, max_length=300)
    actual_weight_kg: Optional[float] = Field(None, gt=0.0)
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    notes: Optional[str] = None


class OfferHandoverBranchRequest(BaseModel):
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    notes: Optional[str] = None


class ManualPickupAssignRequest(BaseModel):
    agent_id: int
    vehicle_id: Optional[int] = None
    reason: str = "Manual dispatcher escalation assignment"


class DeliveryCompleteRequest(BaseModel):
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    recipient_name: Optional[str] = None
    notes: Optional[str] = None
    override_geofence: bool = False


class DeliveryFailRequest(BaseModel):
    failure_reason: str = Field(..., min_length=3, max_length=255)
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    notes: Optional[str] = None


@router.post("/agents/availability", response_model=Dict[str, Any])
def set_agent_availability(
    payload: AgentAvailabilityRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Toggle driver/agent online/offline and dedicated auto-accept mode."""
    p = PickupAssignmentService.update_agent_availability(
        db=db,
        agent_user=current_user,
        is_online=payload.is_online,
        is_available=payload.is_available,
        auto_accept_dedicated=payload.auto_accept_dedicated,
        vehicle_id=payload.vehicle_id,
        branch_id=payload.branch_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    return PickupAssignmentService.serialize_presence(p)


@router.get("/agents/availability", response_model=Dict[str, Any])
def get_my_agent_availability(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Return current agent's online/availability status and presence record."""
    p = db.query(AgentPresence).filter(AgentPresence.user_id == current_user.id).first()
    if not p:
        p = PickupAssignmentService.update_agent_availability(db=db, agent_user=current_user, is_online=False, is_available=False)
    return PickupAssignmentService.serialize_presence(p)


@router.get("/agents/presence", response_model=Dict[str, Any])
def list_org_agent_presence(
    online_only: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List online, busy, and offline agents across the organization for live dispatch visibility."""
    org_id = scoped_org_id or current_user.organization_id
    q = db.query(AgentPresence)
    if org_id:
        q = q.filter(AgentPresence.organization_id == org_id)
    if online_only:
        q = q.filter(AgentPresence.is_online == True)
    rows = q.order_by(AgentPresence.is_online.desc(), AgentPresence.active_task_count.asc()).all()
    serialized = [PickupAssignmentService.serialize_presence(r) for r in rows]
    return {
        "count": len(serialized),
        "online_count": sum(1 for x in serialized if x["is_online"]),
        "available_count": sum(1 for x in serialized if x["is_online"] and x["is_available"]),
        "agents": serialized,
    }


@router.post("/agents/location", response_model=Dict[str, Any])
def update_agent_gps_location(
    payload: AgentLocationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Stream agent GPS location, trigger 75m geofence arrival events, and detect >50m deviations."""
    return PickupAssignmentService.update_agent_location(
        db=db,
        agent_user=current_user,
        latitude=payload.latitude,
        longitude=payload.longitude,
        gps_accuracy_m=payload.gps_accuracy_m,
        heading_deg=payload.heading_deg,
        speed_kmh=payload.speed_kmh,
        is_simulated=payload.is_simulated,
    )


@router.get("/agents/nearby", response_model=Dict[str, Any])
def find_nearby_agents_query(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    weight_kg: float = Query(1.0, gt=0.0),
    organization_id: Optional[int] = Query(None),
    branch_lat: Optional[float] = Query(None),
    branch_lng: Optional[float] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Find and rank nearby online agents within expanding 2/5/10/20 km rings."""
    org_id = organization_id or scoped_org_id or current_user.organization_id
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization ID required")
    return PickupAssignmentService.find_nearby_agents(
        db=db,
        organization_id=org_id,
        target_lat=lat,
        target_lng=lng,
        weight_kg=weight_kg,
        branch_lat=branch_lat,
        branch_lng=branch_lng,
    )


@router.get("/agents/offers", response_model=Dict[str, Any])
def list_my_agent_offers(
    status_filter: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Fetch pending 30s Rapido offers and active accepted jobs for the current agent (strictly masking PII pre-accept)."""
    PickupAssignmentService.expire_stale_offers(db, organization_id=current_user.organization_id)
    q = db.query(AssignmentOffer)
    if current_user.role == UserRole.DELIVERY_AGENT:
        q = q.filter(AssignmentOffer.agent_id == current_user.id)
    elif current_user.organization_id:
        q = q.filter(AssignmentOffer.organization_id == current_user.organization_id)

    if status_filter:
        q = q.filter(AssignmentOffer.status == status_filter.upper())
    else:
        q = q.filter(AssignmentOffer.status.in_(["OFFERED", "ACCEPTED"]))

    offers = q.order_by(AssignmentOffer.created_at.desc()).limit(25).all()
    return {
        "count": len(offers),
        "offers": [PickupAssignmentService.serialize_offer_for_user(db, o, current_user) for o in offers],
    }


@router.post("/pickups/{parcel_id}/dispatch", response_model=Dict[str, Any])
def trigger_pickup_dispatch(
    parcel_id: int,
    offer_ttl_seconds: int = Query(30, ge=5, le=300),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Trigger Rapido-style nearby pickup search and ranked agent offer dispatch for a parcel."""
    parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    branch = db.query(Branch).filter(Branch.id == parcel.origin_branch_id).first()
    s_lat = parcel.origin_latitude or (branch.latitude if branch else 13.0827)
    s_lng = parcel.origin_longitude or (branch.longitude if branch else 80.2707)

    res = PickupAssignmentService.create_and_dispatch_pickup(
        db=db,
        parcel=parcel,
        sender_lat=float(s_lat),
        sender_lng=float(s_lng),
        offer_ttl_seconds=offer_ttl_seconds,
    )
    return {
        "pickup_request_id": res["pickup_request"].id,
        "pickup_status": res["pickup_request"].status,
        "escalated": res.get("escalated", False),
        "escalated_reason": res["pickup_request"].escalated_reason,
        "offer": PickupAssignmentService.serialize_offer_for_user(db, res["offer"], current_user)
        if res.get("offer")
        else None,
    }


@router.get("/pickups/escalations", response_model=Dict[str, Any])
def list_pickup_escalations(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List pickup requests waiting in dispatcher manual override queue."""
    PickupAssignmentService.expire_stale_offers(db, organization_id=scoped_org_id or current_user.organization_id)
    org_id = scoped_org_id or current_user.organization_id
    q = db.query(PickupRequest).filter(PickupRequest.status == "ESCALATED_TO_DISPATCHER")
    if org_id:
        q = q.filter(PickupRequest.organization_id == org_id)
    rows = q.order_by(PickupRequest.created_at.desc()).all()
    items = []
    for pr in rows:
        p = db.query(Parcel).filter(Parcel.id == pr.parcel_id).first()
        items.append(
            {
                "pickup_request_id": pr.id,
                "parcel_id": pr.parcel_id,
                "tracking_number": p.tracking_number if p else None,
                "sender_city": p.sender_city if p else None,
                "sender_pincode": p.sender_pincode if p else None,
                "selected_branch_id": pr.selected_branch_id,
                "attempt_count": pr.attempt_count,
                "escalated_reason": pr.escalated_reason,
                "created_at": pr.created_at.isoformat() if pr.created_at else None,
            }
        )
    return {"count": len(items), "escalations": items}


@router.post("/pickups/{pickup_request_id}/manual-assign", response_model=Dict[str, Any])
def manual_assign_pickup(
    pickup_request_id: int,
    payload: ManualPickupAssignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Dispatcher manually assigns an escalated pickup to a specific agent."""
    res = PickupAssignmentService.manual_dispatcher_assign(
        db=db,
        pickup_request_id=pickup_request_id,
        agent_id=payload.agent_id,
        vehicle_id=payload.vehicle_id,
        dispatcher_user=current_user,
        reason=payload.reason,
    )
    return {
        "pickup_status": res["pickup_request"].status if res.get("pickup_request") else None,
        "offer": PickupAssignmentService.serialize_offer_for_user(db, res["offer"], current_user)
        if res.get("offer")
        else None,
    }


@router.post("/pickups/offers/{offer_id}/accept", response_model=Dict[str, Any])
def accept_pickup_offer(
    offer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Atomically claim a 30s Rapido pickup offer (double-accept returns HTTP 409 Conflict)."""
    res = PickupAssignmentService.accept_offer(db, offer_id, current_user)
    return {
        "status": "ACCEPTED",
        "offer": PickupAssignmentService.serialize_offer_for_user(db, res["offer"], current_user),
    }


@router.post("/pickups/offers/{offer_id}/reject", response_model=Dict[str, Any])
def reject_pickup_offer(
    offer_id: int,
    payload: OfferRejectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Decline an offered pickup and immediately cascade to next ranked candidate."""
    res = PickupAssignmentService.reject_or_expire_offer(db, offer_id, actor_user=current_user, reason=payload.reason)
    next_offer = res.get("offer")
    return {
        "status": "REJECTED_AND_CASCADED",
        "escalated": res.get("escalated", False),
        "next_offer_id": next_offer.id if next_offer else None,
    }


@router.post("/pickups/offers/{offer_id}/arrive", response_model=Dict[str, Any])
def arrive_at_sender_pin(
    offer_id: int,
    payload: OfferArriveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Verify agent is within 75m geofence of sender pin before allowing parcel verification."""
    return PickupAssignmentService.mark_arrived_at_sender(
        db=db,
        offer_id=offer_id,
        agent_user=current_user,
        latitude=payload.latitude,
        longitude=payload.longitude,
        override_reason=payload.override_reason,
    )


@router.post("/pickups/offers/{offer_id}/verify-pickup", response_model=Dict[str, Any])
def verify_pickup_and_switch_to_branch(
    offer_id: int,
    payload: OfferVerifyPickupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Verify QR/tracking at sender doorstep, log custody, and auto-switch route to Origin Branch."""
    return PickupAssignmentService.verify_and_pickup_parcel(
        db=db,
        offer_id=offer_id,
        agent_user=current_user,
        scanned_code=payload.scanned_code,
        actual_weight_kg=payload.actual_weight_kg,
        latitude=payload.latitude,
        longitude=payload.longitude,
        notes=payload.notes,
    )


@router.post("/pickups/offers/{offer_id}/handover-branch", response_model=Dict[str, Any])
def handover_pickup_at_origin_branch(
    offer_id: int,
    payload: OfferHandoverBranchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Confirm physical parcel handover at Origin Branch and release agent capacity."""
    return PickupAssignmentService.handover_at_origin_branch(
        db=db,
        offer_id=offer_id,
        actor_user=current_user,
        latitude=payload.latitude,
        longitude=payload.longitude,
        notes=payload.notes,
    )


@router.post("/assignments/auto-assign-delivery/{parcel_id}", response_model=Dict[str, Any])
def auto_assign_last_mile_delivery(
    parcel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Auto-select best nearby destination agent for last-mile delivery and move parcel OUT_FOR_DELIVERY."""
    parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    return JourneyService.auto_assign_last_mile(db, parcel, current_user)


@router.post("/deliveries/{parcel_id}/complete", response_model=Dict[str, Any])
def complete_last_mile_delivery(
    parcel_id: int,
    payload: DeliveryCompleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Record proof-of-delivery confirmation, close ShipmentJourney, and release agent slot."""
    parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    return JourneyService.record_delivery_outcome(
        db=db,
        parcel=parcel,
        actor_user=current_user,
        delivered=True,
        latitude=payload.latitude,
        longitude=payload.longitude,
        recipient_name=payload.recipient_name,
        notes=payload.notes,
        override_geofence=payload.override_geofence,
    )


@router.post("/deliveries/{parcel_id}/fail", response_model=Dict[str, Any])
def fail_last_mile_delivery(
    parcel_id: int,
    payload: DeliveryFailRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Record failed delivery attempt cleanly with reason and release active delivery slot."""
    parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    return JourneyService.record_delivery_outcome(
        db=db,
        parcel=parcel,
        actor_user=current_user,
        delivered=False,
        latitude=payload.latitude,
        longitude=payload.longitude,
        failure_reason=payload.failure_reason,
        notes=payload.notes,
    )
