"""GPFD Automatic Dispatch APIs: Agent Presence, Real-Time SSE Offers, Manager Control Center & Policies."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.dependencies.auth_deps import (
    get_current_user,
    require_branch_manager_or_higher,
    require_org_admin,
    require_staff,
    resolve_scoped_org_id,
)
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import (
    AgentDispatchStatistics,
    DispatchJob,
    DispatchOffer,
    DispatchPolicy,
    DispatchRequest,
)
from app.models.dispatch_network import AgentPresence
from app.models.enums import AssignmentStatus, UserRole, VehicleType
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute
from app.models.user import User
from app.services.broadcaster import route_event_broadcaster, verify_and_consume_stream_token
from app.services.gpfd.dispatch_service import ACTIVE_DISPATCH_STATUSES, DispatchService
from app.services.gpfd.presence_service import AgentPresenceService, ensure_utc
from app.services.parcel_service import ParcelService
from app.services.route_service import RouteService

router = APIRouter(tags=["GPFD Intelligent Auto-Dispatch"])


class AvailabilityUpdateRequest(BaseModel):
    availability_state: Optional[str] = Field(
        None, description="OFFLINE | AVAILABLE | BUSY | ON_TRIP | ON_BREAK | UNAVAILABLE"
    )
    is_online: Optional[bool] = None
    is_available: Optional[bool] = None
    shift_active: Optional[bool] = None
    vehicle_id: Optional[int] = None
    branch_id: Optional[int] = None
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)
    accuracy_m: Optional[float] = Field(None, ge=0.0, le=5000.0)
    location_source: str = "BROWSER_GPS"
    is_simulated: bool = False


class PresenceLocationRequest(BaseModel):
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    accuracy_m: float = Field(15.0, ge=0.0, le=5000.0)
    heading_deg: Optional[float] = Field(None, ge=0.0, le=360.0)
    speed_kmh: Optional[float] = Field(None, ge=0.0)
    device_timestamp: Optional[datetime] = None
    location_source: str = "BROWSER_GPS"
    is_simulated: bool = False


class OfferDeclineRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=255)


class ManualAssignRequest(BaseModel):
    agent_id: int
    vehicle_id: Optional[int] = None
    reason: str = Field("Manual dispatch override", min_length=3, max_length=255)


class CancelDispatchRequest(BaseModel):
    reason: str = Field("Cancelled by authorized dispatcher", min_length=3, max_length=255)


class WithdrawDispatchRequest(BaseModel):
    reason: str = Field("Agent unavailable prior to pickup", min_length=3, max_length=255)
    requeue: bool = True


class PolicyUpdateRequest(BaseModel):
    auto_dispatch_enabled: Optional[bool] = None
    initial_radius_meters: Optional[int] = Field(None, ge=100, le=50000)
    radius_steps_meters: Optional[str] = None
    max_radius_meters: Optional[int] = Field(None, ge=100, le=50000)
    offer_batch_size: Optional[int] = Field(None, ge=1, le=25)
    offer_timeout_seconds: Optional[int] = Field(None, ge=5, le=300)
    max_dispatch_duration_seconds: Optional[int] = Field(None, ge=15, le=3600)
    location_max_age_seconds: Optional[int] = Field(None, ge=10, le=600)
    location_max_accuracy_meters: Optional[float] = Field(None, ge=5.0, le=500.0)
    heartbeat_timeout_seconds: Optional[int] = Field(None, ge=30, le=3600)
    retry_cooldown_seconds: Optional[int] = Field(None, ge=5, le=300)
    max_offers_per_agent: Optional[int] = Field(None, ge=1, le=20)
    max_agent_workload: Optional[int] = Field(None, ge=1, le=20)
    eta_cap_seconds: Optional[int] = Field(None, ge=60, le=7200)
    idle_cap_seconds: Optional[int] = Field(None, ge=60, le=86400)
    scheduled_pickup_lead_minutes: Optional[int] = Field(None, ge=5, le=1440)
    eta_weight: Optional[float] = Field(None, ge=0.0, le=10.0)
    workload_weight: Optional[float] = Field(None, ge=0.0, le=10.0)
    idle_weight: Optional[float] = Field(None, ge=0.0, le=10.0)
    fairness_weight: Optional[float] = Field(None, ge=0.0, le=10.0)
    allow_cross_branch: Optional[bool] = None
    allow_cross_company: Optional[bool] = None
    allow_direct_delivery: Optional[bool] = None
    workflow_mode_override: Optional[str] = Field(None, pattern="^(MANUAL_FIRST|ASSISTED_MANUAL|AUTO_DISPATCH)$")
    operating_hours_start: Optional[str] = Field(None, max_length=8)
    operating_hours_end: Optional[str] = Field(None, max_length=8)
    escalation_notify_roles_json: Optional[str] = None
    customer_eta_visibility: Optional[bool] = None
    linehaul_auto_recommend: Optional[bool] = None
    notification_channels_json: Optional[str] = None


# --- AGENT PRESENCE & REAL-TIME SSE STREAM ---


@router.post("/agents/me/availability", response_model=Dict[str, Any])
def set_my_availability(
    payload: AvailabilityUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Update authenticated agent availability state (identity derived strictly from JWT)."""
    if current_user.role not in {UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN}:
        raise HTTPException(status_code=403, detail="Unauthorized role for agent presence")
    presence = AgentPresenceService.set_availability(
        db=db,
        agent_user=current_user,
        availability_state=payload.availability_state,
        is_online=payload.is_online,
        is_available=payload.is_available,
        shift_active=payload.shift_active,
        vehicle_id=payload.vehicle_id,
        branch_id=payload.branch_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_m=payload.accuracy_m,
        location_source=payload.location_source,
        is_simulated=payload.is_simulated,
    )
    stats = AgentPresenceService.get_or_create_stats(db, current_user)
    return AgentPresenceService.serialize_presence(presence, stats)


@router.get("/agents/me/availability", response_model=Dict[str, Any])
def get_my_availability(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Return authenticated agent's current availability state, presence GPS, and 24h fairness stats."""
    presence = db.query(AgentPresence).filter(AgentPresence.user_id == current_user.id).first()
    if not presence:
        presence = AgentPresenceService.set_availability(
            db=db, agent_user=current_user, availability_state="OFFLINE"
        )
    stats = AgentPresenceService.get_or_create_stats(db, current_user)
    return AgentPresenceService.serialize_presence(presence, stats)


@router.post("/agents/me/location", response_model=Dict[str, Any])
def submit_my_location(
    payload: PresenceLocationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Submit authenticated pre-assignment or active-trip GPS coordinates."""
    presence = AgentPresenceService.update_location(
        db=db,
        agent_user=current_user,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_m=payload.accuracy_m,
        heading_deg=payload.heading_deg,
        speed_kmh=payload.speed_kmh,
        device_timestamp=payload.device_timestamp,
        location_source=payload.location_source,
        is_simulated=payload.is_simulated,
    )
    stats = AgentPresenceService.get_or_create_stats(db, current_user)
    return AgentPresenceService.serialize_presence(presence, stats)


@router.get("/agents/me/stream")
async def stream_my_dispatch_events(
    request: Request,
    token: Optional[str] = Query(None),
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
    auth_db: Session = Depends(get_db),
):
    """
    Authenticated Server-Sent Events (SSE) stream for agent pickup offers & confirmation notifications.
    Reconciles seamlessly via GET /api/v1/dispatch/offers/me and Last-Event-ID replay after reconnect.
    Closes DB session immediately after initial auth lookup and outbox replay before streaming.
    """
    from app.services.broadcaster import format_sse_frame, replay_outbox_events_since

    user_id: Optional[int] = None
    try:
        if token and token.startswith("st_"):
            payload = verify_and_consume_stream_token(token)
            if not payload:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired stream token")
            user_id = int(payload["user_id"])
        else:
            raw_jwt = token
            if not raw_jwt:
                auth_header = request.headers.get("Authorization") or ""
                if not auth_header.lower().startswith("bearer "):
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
                raw_jwt = auth_header.split(" ", 1)[1].strip()
            user = get_current_user(token=raw_jwt, db=auth_db)
            user_id = user.id

        replay = replay_outbox_events_since(last_event_id, target_user_id=user_id, db=auth_db, limit=50)
    finally:
        auth_db.close()

    queue = route_event_broadcaster.subscribe_user(user_id)

    async def event_generator():
        seen_ids: set[str] = set()
        initial_data = {
            "type": "DISPATCH_STREAM_CONNECTED",
            "user_id": user_id,
            "resync_required": replay["resync_required"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        yield format_sse_frame(initial_data)
        for evt in replay["events"]:
            eid = str(evt.get("event_id") or "")
            if eid:
                seen_ids.add(eid)
            yield format_sse_frame(evt)
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    eid = str(evt.get("event_id") or "")
                    if eid and eid in seen_ids:
                        continue
                    if eid:
                        if len(seen_ids) > 500:
                            seen_ids.clear()
                        seen_ids.add(eid)
                    yield format_sse_frame(evt)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            route_event_broadcaster.unsubscribe_user(user_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# --- DELIVERY OFFERS (AGENT AUTHENTICATED OWN-SCOPE ONLY) ---


@router.get("/dispatch/offers/me", response_model=Dict[str, Any])
def list_my_dispatch_offers(
    include_closed: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve agent's active pending, awaiting-confirmation, and recent resolved GPFD offers."""
    statuses = (
        ["PENDING", "ACCEPTED_PENDING_CONFIRMATION", "SELECTED", "NOT_SELECTED", "EXPIRED", "REVOKED"]
        if include_closed
        else ["PENDING", "ACCEPTED_PENDING_CONFIRMATION", "SELECTED"]
    )
    rows = (
        db.query(DispatchOffer)
        .filter(
            DispatchOffer.agent_user_id == current_user.id,
            DispatchOffer.offer_status.in_(statuses),
        )
        .order_by(DispatchOffer.offered_at.desc())
        .limit(25)
        .all()
    )
    serialized = [DispatchService.serialize_offer_for_agent(db, o) for o in rows]
    return {
        "count": len(serialized),
        "offers": serialized,
    }


@router.get("/dispatch/offers/{offer_id}", response_model=Dict[str, Any])
def get_dispatch_offer(
    offer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    offer = db.query(DispatchOffer).filter(DispatchOffer.id == offer_id).first()
    if not offer:
        raise HTTPException(status_code=404, detail="Dispatch offer not found")
    if current_user.role == UserRole.DELIVERY_AGENT and offer.agent_user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized to view another agent's offer")
    if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != offer.organization_id:
        raise HTTPException(status_code=404, detail="Dispatch offer not found")
    return DispatchService.serialize_offer_for_agent(db, offer)


@router.post("/dispatch/offers/{offer_id}/accept", response_model=Dict[str, Any])
def accept_dispatch_offer(
    offer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Record idempotent agent acceptance; assignment is finalized fairly at wave close."""
    return DispatchService.accept_offer(db, current_user, offer_id)


@router.post("/dispatch/offers/{offer_id}/decline", response_model=Dict[str, Any])
def decline_dispatch_offer(
    offer_id: int,
    payload: Optional[OfferDeclineRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Neutrally decline a pickup offer without impacting future fairness scores."""
    return DispatchService.decline_offer(db, current_user, offer_id, reason=payload.reason if payload else None)


@router.post("/dispatch/assignments/{assignment_id}/optimize-pickup-route", response_model=Dict[str, Any])
def prepare_and_optimize_pickup_route(
    assignment_id: int,
    objective: str = Query("FASTEST"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """
    Create or optimize a pickup DeliveryRoute (Agent GPS -> Verified Pickup Pin -> Origin Branch)
    for an assignment without creating conflicting active RouteStop locks.
    """
    da = db.query(DeliveryAssignment).filter(DeliveryAssignment.id == assignment_id).first()
    if not da:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if current_user.role == UserRole.DELIVERY_AGENT and da.employee_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized assignment route access")

    parcel = db.query(Parcel).filter(Parcel.id == da.parcel_id).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")

    pres = db.query(AgentPresence).filter(AgentPresence.user_id == da.employee_id).first()
    start_lat = float(pres.current_latitude) if (pres and pres.current_latitude is not None) else float(parcel.origin_latitude or 13.0827)
    start_lng = float(pres.current_longitude) if (pres and pres.current_longitude is not None) else float(parcel.origin_longitude or 80.2707)
    pickup_lat = float(parcel.origin_latitude or parcel.origin_branch.latitude or 13.0827)
    pickup_lng = float(parcel.origin_longitude or parcel.origin_branch.longitude or 80.2707)
    branch = parcel.origin_branch
    branch_lat = float(branch.latitude or pickup_lat) if branch else pickup_lat
    branch_lng = float(branch.longitude or pickup_lng) if branch else pickup_lng

    from app.services.routing.alternatives import compute_alternative_road_routes

    veh_type = da.vehicle.vehicle_type if da.vehicle else VehicleType.VAN
    leg_to_sender = compute_alternative_road_routes(
        start_lat,
        start_lng,
        pickup_lat,
        pickup_lng,
        vehicle_type=veh_type,
        max_alternatives=3,
    )
    leg_to_branch = compute_alternative_road_routes(
        pickup_lat,
        pickup_lng,
        branch_lat,
        branch_lng,
        vehicle_type=veh_type,
        max_alternatives=3,
    )
    to_pickup_alts = list(leg_to_sender.get("alternatives", []))
    to_branch_alts = list(leg_to_branch.get("alternatives", []))
    if objective.upper() == "SHORTEST":
        to_pickup_alts.sort(key=lambda r: float(r.get("distance_km", 0)))
        to_branch_alts.sort(key=lambda r: float(r.get("distance_km", 0)))
    elif objective.upper() == "FASTEST":
        to_pickup_alts.sort(key=lambda r: float(r.get("duration_min", 0)))
        to_branch_alts.sort(key=lambda r: float(r.get("duration_min", 0)))

    return {
        "assignment_id": da.id,
        "parcel_id": parcel.id,
        "tracking_number": parcel.tracking_number,
        "objective": objective,
        "origin_gps": {"latitude": start_lat, "longitude": start_lng},
        "pickup_stop": {
            "label": parcel.sender_name,
            "address": parcel.sender_address,
            "city": parcel.sender_city,
            "latitude": pickup_lat,
            "longitude": pickup_lng,
        },
        "branch_stop": {
            "branch_id": branch.id if branch else None,
            "branch_name": branch.branch_name if branch else "Origin Branch",
            "latitude": branch_lat,
            "longitude": branch_lng,
        },
        "to_pickup_alternatives": to_pickup_alts,
        "to_branch_alternatives": to_branch_alts,
    }


# --- ADMINISTRATIVE DISPATCH CONTROL CENTER ---


@router.get("/dispatch/requests", response_model=Dict[str, Any])
def list_dispatch_requests(
    company_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    dispatch_status: Optional[str] = Query(None),
    agent_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List dispatch requests, active waves, manual escalations, and confirmed auto-assignments."""
    eff_org = company_id if current_user.role == UserRole.SUPER_ADMIN else (scoped_org_id or current_user.organization_id)
    q = db.query(DispatchRequest)
    if eff_org is not None:
        q = q.filter(DispatchRequest.organization_id == eff_org)
    if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
        q = q.filter(DispatchRequest.origin_branch_id == current_user.branch_id)
    elif branch_id is not None:
        q = q.filter(DispatchRequest.origin_branch_id == branch_id)
    if dispatch_status:
        q = q.filter(DispatchRequest.dispatch_status == dispatch_status.strip().upper())
    if agent_id is not None:
        q = q.filter(DispatchRequest.winning_agent_id == agent_id)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        q = q.join(Parcel, Parcel.id == DispatchRequest.parcel_id).filter(
            (Parcel.tracking_number.ilike(pat)) | (Parcel.sender_city.ilike(pat))
        )

    total = q.count()
    rows = (
        q.order_by(DispatchRequest.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [DispatchService.serialize_request(db, r, include_offers=True) for r in rows],
    }


@router.get("/dispatch/requests/{request_id}", response_model=Dict[str, Any])
def get_dispatch_request_detail(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    req = db.query(DispatchRequest).filter(DispatchRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    if current_user.role != UserRole.SUPER_ADMIN and req.organization_id != current_user.organization_id:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id and req.origin_branch_id != current_user.branch_id:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    return DispatchService.serialize_request(db, req, include_offers=True)


@router.post("/dispatch/requests/{request_id}/retry", response_model=Dict[str, Any])
def retry_dispatch_request_endpoint(
    request_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    req = DispatchService.retry_dispatch_request(db, current_user, request_id)
    return DispatchService.serialize_request(db, req, include_offers=True)


@router.post("/dispatch/requests/{request_id}/cancel", response_model=Dict[str, Any])
def cancel_dispatch_request_endpoint(
    request_id: int,
    payload: CancelDispatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    req = db.query(DispatchRequest).filter(DispatchRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    if current_user.role != UserRole.SUPER_ADMIN and req.organization_id != current_user.organization_id:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    parcel = db.query(Parcel).filter(Parcel.id == req.parcel_id).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    cancelled = DispatchService.cancel_dispatch_for_parcel(db, parcel, current_user, reason=payload.reason, commit=True)
    return DispatchService.serialize_request(db, cancelled, include_offers=True)


@router.post("/dispatch/requests/{request_id}/manual-assign", response_model=Dict[str, Any])
def manual_assign_dispatch_request_endpoint(
    request_id: int,
    payload: ManualAssignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return DispatchService.manual_assign_dispatch_request(
        db=db,
        current_user=current_user,
        dispatch_request_id=request_id,
        agent_id=payload.agent_id,
        vehicle_id=payload.vehicle_id,
        reason=payload.reason,
    )


@router.post("/dispatch/requests/{request_id}/withdraw", response_model=Dict[str, Any])
def withdraw_and_requeue_pickup(
    request_id: int,
    payload: WithdrawDispatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Release an assigned pre-pickup agent and safely requeue dispatch."""
    req = db.query(DispatchRequest).filter(DispatchRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Dispatch request not found")
    if current_user.role == UserRole.DELIVERY_AGENT and req.winning_agent_id != current_user.id:
        raise HTTPException(status_code=403, detail="Unauthorized to withdraw another agent's assignment")
    if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.DELIVERY_AGENT} and req.organization_id != current_user.organization_id:
        raise HTTPException(status_code=404, detail="Dispatch request not found")

    parcel = db.query(Parcel).filter(Parcel.id == req.parcel_id).first()
    if not parcel or parcel.delivery_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
        raise HTTPException(status_code=409, detail="Cannot withdraw dispatch after physical parcel pickup")

    DispatchService.cancel_dispatch_for_parcel(db, parcel, current_user, reason=payload.reason, commit=True)
    if parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED:
        from app.services.state_machine import ShipmentStateMachine

        ShipmentStateMachine.transition(
            db=db,
            current_user=None,
            parcel=parcel,
            to_status=ParcelStatus.BOOKED,
            remarks=f"Requeued prior to pickup: {payload.reason}",
            source="DISPATCH_WITHDRAWAL",
            commit=True,
            allow_system_transition=True,
        )

    if payload.requeue:
        new_req = DispatchService.enqueue_for_parcel(db, parcel, force_enable=True, commit=True)
        return {
            "status": "REQUEUED",
            "dispatch_request": DispatchService.serialize_request(db, new_req) if new_req else None,
        }
    return {"status": "WITHDRAWN"}


@router.get("/dispatch/metrics", response_model=Dict[str, Any])
def get_dispatch_operational_metrics(
    company_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Operational monitoring metrics: queue depth, auto success rate, wave averages, and fairness stats."""
    eff_org = company_id if current_user.role == UserRole.SUPER_ADMIN else (scoped_org_id or current_user.organization_id)
    q = db.query(DispatchRequest)
    if eff_org is not None:
        q = q.filter(DispatchRequest.organization_id == eff_org)
    if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
        q = q.filter(DispatchRequest.origin_branch_id == current_user.branch_id)

    total = q.count()
    assigned = q.filter(DispatchRequest.dispatch_status == "ASSIGNED").count()
    manual_req = q.filter(DispatchRequest.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED").count()
    active_q = q.filter(DispatchRequest.dispatch_status.in_(list(ACTIVE_DISPATCH_STATUSES))).count()
    avg_waves = q.with_entities(func.avg(DispatchRequest.current_wave_number)).scalar() or 0.0
    expanded_count = q.filter(DispatchRequest.current_search_radius_m > 1000).count()

    queued_jobs = db.query(DispatchJob.id).filter(DispatchJob.status == "QUEUED").count()
    failed_jobs = db.query(DispatchJob.id).filter(DispatchJob.status == "FAILED").count()

    pres_q = db.query(AgentPresence)
    if eff_org is not None:
        pres_q = pres_q.filter(AgentPresence.organization_id == eff_org)
    available_agents = pres_q.filter(AgentPresence.availability_state == "AVAILABLE").count()
    offline_agents = pres_q.filter(AgentPresence.availability_state == "OFFLINE").count()

    return {
        "total_requests": total,
        "assigned_count": assigned,
        "manual_fallback_count": manual_req,
        "active_queue_count": active_q,
        "auto_assignment_rate_pct": round((assigned / total) * 100.0, 1) if total > 0 else 0.0,
        "manual_fallback_rate_pct": round((manual_req / total) * 100.0, 1) if total > 0 else 0.0,
        "avg_waves_per_request": round(float(avg_waves), 2),
        "radius_expansion_count": expanded_count,
        "worker_queued_jobs": queued_jobs,
        "worker_failed_jobs": failed_jobs,
        "available_agents_count": available_agents,
        "offline_agents_count": offline_agents,
    }


# --- POLICY CONFIGURATION ---


@router.get("/dispatch/policies", response_model=Dict[str, Any])
def list_dispatch_policies(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    items = DispatchService.list_policies(db, current_user)
    return {"count": len(items), "items": items}


@router.patch("/dispatch/policies/{policy_id}", response_model=Dict[str, Any])
def update_dispatch_policy(
    policy_id: int,
    payload: PolicyUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    return DispatchService.update_policy(
        db=db,
        current_user=current_user,
        policy_id=policy_id,
        updates=payload.model_dump(exclude_unset=True),
    )


# --- CUSTOMER PICKUP PROGRESS & LIVE TRACKING ---


@router.get("/parcels/{tracking_number}/pickup-status", response_model=Dict[str, Any])
def get_parcel_pickup_status(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    parcel = ParcelService.get_parcel_by_tracking(db, tracking_number, current_user=current_user)
    return DispatchService.get_customer_pickup_status(db, parcel)
