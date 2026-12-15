"""Phase 20 IELOE API Router: Hub Network Graph, Inventory, FFD Consolidation, Pickup OTP, Journey Replanning, and Reverse Logistics."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional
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
from app.models.dispatch_network import HubConnection, HubInventory, ShipmentJourney
from app.models.enums import UserRole
from app.models.linehaul import DispatchBatch, VehicleCapacityReservation
from app.models.parcel import Parcel
from app.models.user import User
from app.services.assignment_service import _lock_row
from app.services.batch_consolidation_service import BatchConsolidationService
from app.services.gpfd.dispatch_service import DispatchService
from app.services.hub_orchestration_service import HubOrchestrationService
from app.services.journey_service import JourneyService
from app.services.pickup_otp_service import PickupOtpService
from app.services.reverse_logistics_service import ReverseLogisticsService
from app.services.virudhunagar_seed import seed_virudhunagar_8hub_topology

router = APIRouter(prefix="/orchestration", tags=["IELOE Hub Network & Consolidation"])


class HubConnectionCreateRequest(BaseModel):
    organization_id: Optional[int] = None
    origin_hub_id: int
    dest_hub_id: int
    road_distance_km: float = Field(..., gt=0.0, le=5000.0)
    estimated_duration_min: float = Field(..., gt=0.0, le=10080.0)
    transportation_cost_inr: float = Field(0.0, ge=0.0)
    handling_delay_min: float = Field(20.0, ge=0.0)
    departure_times: List[str] = Field(default_factory=lambda: ["07:30", "11:30", "15:30", "19:30"])
    max_weight_kg: float = Field(1800.0, gt=0.0)
    max_volume_cbm: float = Field(14.0, gt=0.0)
    reliability_score: float = Field(0.96, ge=0.0, le=1.0)


class HubReceiveRequest(BaseModel):
    tracking_or_id: str
    hub_id: int
    scan_qr: Optional[str] = None
    measured_weight_kg: Optional[float] = Field(None, gt=0.0, le=5000.0)
    condition_notes: Optional[str] = Field(None, max_length=500)
    vehicle_id: Optional[int] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class HubSortRequest(BaseModel):
    tracking_or_id: str
    hub_id: int


class BatchPackRequest(BaseModel):
    hub_id: int
    next_hub_id: Optional[int] = None
    max_weight_kg: Optional[float] = Field(None, gt=0.0)
    max_volume_cbm: Optional[float] = Field(None, gt=0.0)


class BatchSplitRequest(BaseModel):
    parcel_ids: List[int] = Field(..., min_length=1)
    reason: str = Field("Manager split dispatch batch", min_length=3, max_length=255)


class BatchMergeRequest(BaseModel):
    source_batch_id: int
    reason: str = Field("Manager merged compatible dispatch batches", min_length=3, max_length=255)


class BatchAllocateRequest(BaseModel):
    vehicle_id: Optional[int] = None
    driver_id: Optional[int] = None
    manual_override_reason: Optional[str] = Field(None, max_length=255)


class BatchLoadScanRequest(BaseModel):
    qr_payload: str = Field(..., min_length=3)


class BatchDispatchRequest(BaseModel):
    stop_hub_ids: Optional[List[int]] = None
    require_load_scan: bool = True


class BatchUnloadRequest(BaseModel):
    hub_id: int
    tracking_numbers: Optional[List[str]] = None
    measured_weights: Optional[Dict[str, float]] = None


class PickupOtpVerifyRequest(BaseModel):
    otp_code: str = Field(..., min_length=6, max_length=6)
    verified_weight_kg: Optional[float] = Field(None, gt=0.0)
    condition_notes: Optional[str] = Field(None, max_length=500)


class ReplanJourneyRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=255)
    objective: str = Field("EARLIEST_ARRIVAL", pattern="^(EARLIEST_ARRIVAL|LOWEST_COST|SHORTEST_DISTANCE)$")


class ReverseRtoRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=255)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    force_rto: bool = False


def _resolve_authorized_parcel(db: Session, current_user: User, tracking_or_id: str, lock: bool = False) -> Parcel:
    parcel = HubOrchestrationService._resolve_parcel(db, tracking_or_id, lock=lock)
    org_id = HubOrchestrationService._parcel_org_id(parcel)
    if current_user.role == UserRole.CUSTOMER:
        if parcel.customer_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied for parcel")
    else:
        HubOrchestrationService._assert_org_access(current_user, org_id)
    return parcel


# --- Hub Graph & Topology ---


@router.get("/hubs/connections", response_model=List[Dict[str, Any]])
def list_hub_connections(
    organization_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    org_id = resolve_scoped_org_id(current_user, organization_id)
    q = db.query(HubConnection).filter(HubConnection.is_active == True)
    if org_id is not None:
        q = q.filter(HubConnection.organization_id == org_id)
    rows = q.order_by(HubConnection.origin_hub_id.asc(), HubConnection.dest_hub_id.asc()).all()
    return [
        {
            "id": r.id,
            "organization_id": r.organization_id,
            "origin_hub_id": r.origin_hub_id,
            "origin_hub_name": r.origin_hub.branch_name if r.origin_hub else None,
            "dest_hub_id": r.dest_hub_id,
            "dest_hub_name": r.dest_hub.branch_name if r.dest_hub else None,
            "road_distance_km": r.road_distance_km,
            "estimated_duration_min": r.estimated_duration_min,
            "transportation_cost_inr": float(r.transportation_cost_inr or 0.0),
            "handling_delay_min": r.handling_delay_min,
            "departure_times": json.loads(r.departure_times_json) if r.departure_times_json else [],
            "max_weight_kg": r.max_weight_kg,
            "max_volume_cbm": r.max_volume_cbm,
            "reliability_score": r.reliability_score,
        }
        for r in rows
    ]


@router.post("/hubs/connections", status_code=status.HTTP_201_CREATED, response_model=Dict[str, Any])
def upsert_hub_connection(
    payload: HubConnectionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    org_id = resolve_scoped_org_id(current_user, payload.organization_id)
    if org_id is None:
        raise HTTPException(status_code=400, detail="organization_id is required")
    if payload.origin_hub_id == payload.dest_hub_id:
        raise HTTPException(status_code=400, detail="origin_hub_id and dest_hub_id must differ")

    existing = (
        db.query(HubConnection)
        .filter(
            HubConnection.organization_id == org_id,
            HubConnection.origin_hub_id == payload.origin_hub_id,
            HubConnection.dest_hub_id == payload.dest_hub_id,
        )
        .first()
    )
    if existing:
        existing.road_distance_km = payload.road_distance_km
        existing.estimated_duration_min = payload.estimated_duration_min
        existing.transportation_cost_inr = payload.transportation_cost_inr
        existing.handling_delay_min = payload.handling_delay_min
        existing.departure_times_json = json.dumps(payload.departure_times)
        existing.max_weight_kg = payload.max_weight_kg
        existing.max_volume_cbm = payload.max_volume_cbm
        existing.reliability_score = payload.reliability_score
        existing.is_active = True
        conn = existing
    else:
        conn = HubConnection(
            organization_id=org_id,
            origin_hub_id=payload.origin_hub_id,
            dest_hub_id=payload.dest_hub_id,
            road_distance_km=payload.road_distance_km,
            estimated_duration_min=payload.estimated_duration_min,
            transportation_cost_inr=payload.transportation_cost_inr,
            handling_delay_min=payload.handling_delay_min,
            departure_times_json=json.dumps(payload.departure_times),
            max_weight_kg=payload.max_weight_kg,
            max_volume_cbm=payload.max_volume_cbm,
            reliability_score=payload.reliability_score,
            is_active=True,
        )
        db.add(conn)
    db.commit()
    db.refresh(conn)
    return {"id": conn.id, "origin_hub_id": conn.origin_hub_id, "dest_hub_id": conn.dest_hub_id, "road_distance_km": conn.road_distance_km}


@router.get("/hubs/paths", response_model=Dict[str, Any])
def query_k_shortest_hub_paths(
    origin_hub_id: int,
    dest_hub_id: int,
    k: int = Query(3, ge=1, le=5),
    objective: str = Query("EARLIEST_ARRIVAL", pattern="^(EARLIEST_ARRIVAL|LOWEST_COST|SHORTEST_DISTANCE)$"),
    organization_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    org_id = resolve_scoped_org_id(current_user, organization_id)
    if org_id is None:
        oh = db.query(Branch).filter(Branch.id == origin_hub_id).first()
        if not oh:
            raise HTTPException(status_code=404, detail="Origin hub not found")
        org_id = oh.organization_id
    HubOrchestrationService._assert_org_access(current_user, org_id)

    scheduled = HubOrchestrationService.plan_hub_network_hops(
        db, org_id, origin_hub_id, dest_hub_id, objective=objective
    )
    k_paths = HubOrchestrationService.get_k_shortest_hub_paths(
        db,
        org_id,
        origin_hub_id,
        dest_hub_id,
        k=k,
        objective="FASTEST" if objective == "EARLIEST_ARRIVAL" else "SHORTEST_DISTANCE",
    )
    return {
        "model_type": scheduled.model_type,
        "recommended_hops": [
            {
                "origin_hub_id": h.origin_hub_id,
                "dest_hub_id": h.dest_hub_id,
                "road_distance_km": h.road_distance_km,
                "estimated_duration_min": h.estimated_duration_min,
                "handling_delay_min": h.handling_delay_min,
                "transportation_cost_inr": h.transportation_cost_inr,
                "scheduled_departure_at": h.scheduled_departure_at.isoformat(),
                "scheduled_arrival_at": h.scheduled_arrival_at.isoformat(),
            }
            for h in scheduled.hops
        ],
        "k_shortest_paths": k_paths,
    }


@router.post("/hubs/seed-virudhunagar-network", response_model=Dict[str, Any])
def seed_virudhunagar_hub_network(
    organization_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    org_id = resolve_scoped_org_id(current_user, organization_id)
    if org_id is None:
        raise HTTPException(status_code=400, detail="organization_id is required")
    hubs = seed_virudhunagar_8hub_topology(db, org_id)
    db.commit()
    return {"organization_id": org_id, "hub_count": len(hubs), "hubs": {k: b.id for k, b in hubs.items()}}


# --- Hub Receiving, Hash Sorting & Inventory ---


@router.post("/hubs/receive", response_model=Dict[str, Any])
def receive_parcel_at_hub(
    payload: HubReceiveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return HubOrchestrationService.receive_at_hub(
        db,
        current_user,
        payload.tracking_or_id,
        payload.hub_id,
        scan_qr=payload.scan_qr,
        measured_weight_kg=payload.measured_weight_kg,
        condition_notes=payload.condition_notes,
        vehicle_id=payload.vehicle_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )


@router.post("/hubs/sort", response_model=Dict[str, Any])
def sort_parcel_in_hub(
    payload: HubSortRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return HubOrchestrationService.sort_parcel_in_hub(db, current_user, payload.tracking_or_id, payload.hub_id)


@router.get("/hubs/{hub_id}/inventory", response_model=Dict[str, Any])
def get_hub_inventory(
    hub_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return HubOrchestrationService.get_hub_inventory(db, current_user, hub_id)


# --- FFD Consolidation Batches & Linehaul Reservations ---


@router.get("/batches", response_model=List[Dict[str, Any]])
def list_dispatch_batches(
    hub_id: Optional[int] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    organization_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    org_id = resolve_scoped_org_id(current_user, organization_id)
    q = db.query(DispatchBatch)
    if org_id is not None:
        q = q.filter(DispatchBatch.organization_id == org_id)
    if hub_id is not None:
        q = q.filter(DispatchBatch.origin_hub_id == hub_id)
    if status_filter:
        q = q.filter(DispatchBatch.status == status_filter.strip().upper())
    rows = q.order_by(DispatchBatch.created_at.desc()).limit(100).all()
    return [BatchConsolidationService.serialize_batch(db, b) for b in rows]


@router.post("/batches/pack-ffd", response_model=Dict[str, Any])
def pack_hub_batches_ffd(
    payload: BatchPackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return BatchConsolidationService.consolidate_hub_batches(
        db,
        current_user,
        payload.hub_id,
        next_hub_id=payload.next_hub_id,
        max_weight_kg=payload.max_weight_kg,
        max_volume_cbm=payload.max_volume_cbm,
    )


@router.post("/batches/{batch_id}/split", response_model=Dict[str, Any])
def split_dispatch_batch(
    batch_id: int,
    payload: BatchSplitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return BatchConsolidationService.split_batch(
        db, current_user, batch_id, payload.parcel_ids, reason=payload.reason
    )


@router.post("/batches/{batch_id}/merge", response_model=Dict[str, Any])
def merge_dispatch_batches(
    batch_id: int,
    payload: BatchMergeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return BatchConsolidationService.merge_batches(
        db, current_user, batch_id, payload.source_batch_id, reason=payload.reason
    )


@router.post("/batches/{batch_id}/allocate-vehicle", response_model=Dict[str, Any])
def allocate_vehicle_driver_to_batch(
    batch_id: int,
    payload: BatchAllocateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return BatchConsolidationService.allocate_vehicle_and_driver_to_batch(
        db,
        current_user,
        batch_id,
        vehicle_id=payload.vehicle_id,
        driver_id=payload.driver_id,
        manual_override_reason=payload.manual_override_reason,
    )


@router.post("/batches/{batch_id}/scan-load", response_model=Dict[str, Any])
def scan_load_parcel_to_batch(
    batch_id: int,
    payload: BatchLoadScanRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return BatchConsolidationService.scan_load_batch_parcel(db, current_user, batch_id, payload.qr_payload)


@router.post("/batches/{batch_id}/dispatch", response_model=Dict[str, Any])
def dispatch_batch_onto_linehaul(
    batch_id: int,
    payload: BatchDispatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return BatchConsolidationService.dispatch_batch_linehaul(
        db,
        current_user,
        batch_id,
        stop_hub_ids=payload.stop_hub_ids,
        require_load_scan=payload.require_load_scan,
    )


@router.post("/batches/{batch_id}/unload", response_model=Dict[str, Any])
def unload_batch_at_hub(
    batch_id: int,
    payload: BatchUnloadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return BatchConsolidationService.unload_at_intermediate_or_dest_hub(
        db,
        current_user,
        batch_id,
        payload.hub_id,
        tracking_numbers=payload.tracking_numbers,
        measured_weights=payload.measured_weights,
    )


# --- Pickup OTP, Journey Replanning, Last-Mile Zone Dispatch & Reverse Logistics ---


@router.post("/parcels/{tracking_or_id}/pickup-otp/issue", response_model=Dict[str, Any])
def issue_sender_pickup_otp(
    tracking_or_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Issue fresh sender Pickup OTP (returned only to authorized booking owner or Super Admin)."""
    parcel = _resolve_authorized_parcel(db, current_user, tracking_or_id, lock=True)
    if current_user.role == UserRole.DELIVERY_AGENT:
        raise HTTPException(status_code=403, detail="Delivery agents cannot generate sender pickup OTP directly")
    recipient = db.query(User).filter(User.id == parcel.customer_id).first() if parcel.customer_id else current_user
    otp_code = PickupOtpService.issue_pickup_otp(db, parcel, recipient_user=recipient, force_refresh=True, commit=True)
    return {
        "tracking_number": parcel.tracking_number,
        "issued": True,
        "expires_at": parcel.pickup_otp_expires_at.isoformat() if parcel.pickup_otp_expires_at else None,
        # Only expose plaintext OTP to booking owner or manager generating on sender request
        "pickup_otp": otp_code if (current_user.role in {UserRole.CUSTOMER, UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}) else None,
    }


@router.post("/parcels/{tracking_or_id}/pickup-otp/verify", response_model=Dict[str, Any])
def verify_sender_pickup_otp(
    tracking_or_id: str,
    payload: PickupOtpVerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    parcel = _resolve_authorized_parcel(db, current_user, tracking_or_id, lock=True)
    PickupOtpService.verify_pickup_otp(
        db,
        parcel,
        current_user,
        payload.otp_code,
        verified_weight_kg=payload.verified_weight_kg,
        condition_notes=payload.condition_notes,
        commit=True,
    )
    return {
        "tracking_number": parcel.tracking_number,
        "pickup_otp_verified": True,
        "verified_at": parcel.pickup_otp_verified_at.isoformat() if parcel.pickup_otp_verified_at else None,
        "verified_weight_kg": parcel.pickup_verified_weight_kg,
    }


@router.post("/parcels/{tracking_or_id}/replan-journey", response_model=Dict[str, Any])
def replan_parcel_journey(
    tracking_or_id: str,
    payload: ReplanJourneyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    parcel = _resolve_authorized_parcel(db, current_user, tracking_or_id, lock=True)
    JourneyService.replan_remaining_journey(
        db, parcel, payload.reason, actor_user=current_user, objective=payload.objective, commit=True
    )
    return JourneyService.serialize_journey(db, parcel, viewer=current_user, is_public=False)


@router.post("/hubs/{hub_id}/dispatch-last-mile", response_model=Dict[str, Any])
def dispatch_last_mile_zone_cluster(
    hub_id: int,
    zone_key: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return DispatchService.dispatch_last_mile_zone_batch(db, current_user, hub_id, zone_key=zone_key)


@router.post("/parcels/{tracking_or_id}/delivery-failure-rto", response_model=Dict[str, Any])
def record_failure_or_initiate_rto(
    tracking_or_id: str,
    payload: ReverseRtoRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return ReverseLogisticsService.record_delivery_failure_or_rto(
        db,
        current_user,
        tracking_or_id,
        reason=payload.reason,
        latitude=payload.latitude,
        longitude=payload.longitude,
        force_rto=payload.force_rto,
    )


@router.post("/parcels/{tracking_or_id}/complete-return", response_model=Dict[str, Any])
def complete_rto_sender_return(
    tracking_or_id: str,
    notes: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return ReverseLogisticsService.complete_return_to_sender(db, current_user, tracking_or_id, notes=notes)


@router.get("/control-summary", response_model=Dict[str, Any])
def get_ieloe_control_summary(
    organization_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Unified control-center metrics for Hub Network, Hub Inventory, Consolidation Batches, and Active Reservations."""
    org_id = resolve_scoped_org_id(current_user, organization_id)
    inv_q = db.query(HubInventory).filter(HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]))
    batch_q = db.query(DispatchBatch)
    res_q = db.query(VehicleCapacityReservation).filter(VehicleCapacityReservation.status.in_(["ACTIVE", "IN_TRANSIT"]))
    conn_q = db.query(HubConnection).filter(HubConnection.is_active == True)
    j_q = db.query(ShipmentJourney)
    if org_id is not None:
        inv_q = inv_q.filter(HubInventory.organization_id == org_id)
        batch_q = batch_q.filter(DispatchBatch.organization_id == org_id)
        res_q = res_q.filter(VehicleCapacityReservation.organization_id == org_id)
        conn_q = conn_q.filter(HubConnection.organization_id == org_id)
        j_q = j_q.filter(ShipmentJourney.organization_id == org_id)

    return {
        "active_hub_connections": conn_q.count(),
        "active_hub_inventory": inv_q.count(),
        "open_consolidation_batches": batch_q.filter(DispatchBatch.status.in_(["OPEN", "READY", "QUEUED_NO_VEHICLE"])).count(),
        "dispatched_batches": batch_q.filter(DispatchBatch.status == "DISPATCHED").count(),
        "active_vehicle_reservations": res_q.count(),
        "planned_journeys": j_q.count(),
    }
