"""Hub Network Routing, Dynamic Hub Allocation, Hash-Based Sorting, Hub Inventory, and FFD Consolidation Service."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import (
    AgentPresence,
    HubConnection,
    HubInventory,
    ShipmentJourney,
    ShipmentLeg,
)
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    OperatingStatus,
    ParcelStatus,
    ScanType,
    ServiceType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import OperationalException
from app.models.linehaul import DispatchBatch, DispatchBatchItem, VehicleCapacityReservation
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.custody import CustodyScanRequest
from app.services.assignment_service import _lock_row
from app.services.audit_service import record_audit_log
from app.services.custody_service import CustodyService
from app.services.notification_service import NotificationService
from app.services.outbox_service import OutboxService
from app.services.routing.engine import RoutingEngine
from app.services.routing.graph_solvers import (
    CorridorEdge,
    CorridorNode,
    HubGraphEdge,
    ScheduledHubPathResult,
    VolumetricParcelItem,
    VolumetricVehicleSpec,
    earliest_arrival_hub_route,
    pack_volumetric_ffd,
    select_best_fit_vehicle,
    yens_k_shortest_paths,
)
from app.services.routing.local import haversine_km
from app.services.state_machine import ShipmentStateMachine
from app.utils.qr_security import verify_secure_qr_payload

WEIGHT_DISCREPANCY_TOLERANCE_KG = 0.25
CONSOLIDATION_UTILIZATION_THRESHOLD_PCT = 80.0
CONSOLIDATION_MAX_WAIT_MINUTES = 120
HASH_SORTATION_BUCKETS = 8

PRIORITY_SCORE_BASE: Dict[str, float] = {
    "URGENT": 100.0,
    "EXPRESS": 75.0,
    "SAME_DAY": 80.0,
    "OVERNIGHT": 70.0,
    "HEAVY": 50.0,
    "NORMAL": 35.0,
    "STANDARD": 35.0,
}

OPERATOR_ROLES = {
    UserRole.DELIVERY_AGENT,
    UserRole.BRANCH_MANAGER,
    UserRole.ORG_ADMIN,
    UserRole.SUPER_ADMIN,
}

MANAGER_ROLES = {
    UserRole.BRANCH_MANAGER,
    UserRole.ORG_ADMIN,
    UserRole.SUPER_ADMIN,
}


def compute_parcel_volume_cbm(parcel: Parcel) -> float:
    """Compute parcel cubic meters volume safely from dimensions with minimum envelope."""
    l_cm = max(1.0, float(parcel.length_cm or 10.0))
    w_cm = max(1.0, float(parcel.width_cm or 10.0))
    h_cm = max(1.0, float(parcel.height_cm or 10.0))
    return round(max(0.002, (l_cm * w_cm * h_cm) / 1_000_000.0), 4)


def compute_sortation_bin_code(dest_hub_code: str, zone_key: str, buckets: int = HASH_SORTATION_BUCKETS) -> str:
    """Deterministic CRC-style SHA256 hash-based grouping bin code (e.g., BIN-SIV-03)."""
    clean_dest = (dest_hub_code or "LOCAL").strip().upper().replace(" ", "_")[:10]
    clean_zone = (zone_key or "GEN").strip().upper()
    digest = hashlib.sha256(f"{clean_dest}:{clean_zone}".encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:4], "big") % max(1, buckets)
    return f"BIN-{clean_dest}-{bucket:02d}"


def compute_delivery_zone_key(city: Optional[str], pincode: Optional[str], lat: Optional[float], lng: Optional[float]) -> str:
    """Compact district/spatial delivery zone key used for last-mile batching and hash sorting."""
    clean_pin = (pincode or "").strip()
    if len(clean_pin) == 6 and clean_pin.isdigit():
        return f"PIN-{clean_pin[:4]}"
    clean_city = (city or "VNGR").strip().upper().replace(" ", "")[:6]
    if lat is not None and lng is not None:
        cell_lat = int(round(float(lat) * 20.0))
        cell_lng = int(round(float(lng) * 20.0))
        return f"{clean_city}-{cell_lat}-{cell_lng}"
    return f"{clean_city}-000"


class HubOrchestrationService:
    """Coordinates dynamic hub selection, schedule-aware hub graph routing, QR receiving, hash sorting, and FFD consolidation."""

    @staticmethod
    def _assert_org_access(current_user: User, organization_id: int) -> None:
        if current_user.role == UserRole.SUPER_ADMIN:
            return
        if not current_user.organization_id or int(current_user.organization_id) != int(organization_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-organization access denied",
            )

    @staticmethod
    def _parcel_org_id(parcel: Parcel) -> int:
        return int(
            parcel.current_owner_organization_id
            or parcel.booking_organization_id
            or (parcel.origin_branch.organization_id if parcel.origin_branch else None)
            or (parcel.dest_branch.organization_id if parcel.dest_branch else 1)
        )

    @staticmethod
    def _resolve_parcel(db: Session, parcel_ref: str | int, lock: bool = False) -> Parcel:
        q = db.query(Parcel)
        if isinstance(parcel_ref, int) or str(parcel_ref).isdigit():
            q = q.filter(Parcel.id == int(parcel_ref))
        else:
            q = q.filter(Parcel.tracking_number == str(parcel_ref).strip().upper())
        parcel = q.first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
        if lock:
            parcel = _lock_row(db.query(Parcel).filter(Parcel.id == parcel.id), db).first() or parcel
        return parcel

    @classmethod
    def allocate_hub_for_point(
        cls,
        db: Session,
        organization_id: int,
        latitude: Optional[float],
        longitude: Optional[float],
        pincode: Optional[str] = None,
        fallback_branch_id: Optional[int] = None,
    ) -> Tuple[Branch, Dict[str, Any]]:
        """
        Select optimal origin or destination hub from service eligibility, geodesic Haversine prefilter,
        actual capacity headroom, staffing availability, and road routing estimate.
        """
        candidates = (
            db.query(Branch)
            .filter(
                Branch.organization_id == organization_id,
                Branch.is_active == True,
                Branch.operating_status == OperatingStatus.ACTIVE,
            )
            .all()
        )
        hubs = [b for b in candidates if b.is_hub] or candidates
        if not hubs:
            if fallback_branch_id:
                fb = db.query(Branch).filter(Branch.id == fallback_branch_id).first()
                if fb:
                    return fb, {"selection_basis": "FALLBACK_BRANCH"}
            raise HTTPException(status_code=400, detail="No active facilities found for organization")

        # Count current open hub inventory to respect hub handling/storage pressure
        inv_counts: Dict[int, int] = dict(
            db.query(HubInventory.hub_id, func.count(HubInventory.id))
            .filter(
                HubInventory.organization_id == organization_id,
                HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]),
            )
            .group_by(HubInventory.hub_id)
            .all()
        )
        # Count active staff/agents near each hub
        staff_counts: Dict[int, int] = dict(
            db.query(User.branch_id, func.count(User.id))
            .filter(User.organization_id == organization_id, User.is_active == True, User.branch_id.isnot(None))
            .group_by(User.branch_id)
            .all()
        )

        clean_pin = (pincode or "").strip()
        scored: List[Tuple[float, Branch, Dict[str, Any]]] = []
        for hub in hubs:
            h_lat = float(hub.latitude) if hub.latitude is not None else 9.5851
            h_lng = float(hub.longitude) if hub.longitude is not None else 77.9553
            p_lat = float(latitude) if latitude is not None else h_lat
            p_lng = float(longitude) if longitude is not None else h_lng
            geo_km = haversine_km(p_lat, p_lng, h_lat, h_lng)

            pin_match = False
            if clean_pin and hub.serviceable_pincodes:
                tokens = {t.strip() for t in str(hub.serviceable_pincodes).split(",") if t.strip()}
                pin_match = clean_pin in tokens

            active_inv = inv_counts.get(hub.id, 0)
            cap_limit = max(20.0, float(hub.handling_capacity_kg or 2500.0) / 5.0)
            load_penalty = (active_inv / cap_limit) * 8.0
            staff_bonus = -1.5 if staff_counts.get(hub.id, 0) > 0 else 4.0
            pin_bonus = -5.0 if pin_match else 0.0
            score = geo_km + load_penalty + staff_bonus + pin_bonus
            scored.append(
                (
                    score,
                    hub,
                    {
                        "geo_km": round(geo_km, 2),
                        "pincode_match": pin_match,
                        "active_inventory": active_inv,
                        "staff_count": staff_counts.get(hub.id, 0),
                    },
                )
            )

        scored.sort(key=lambda item: (item[0], item[1].id))
        top_candidates = scored[:3]
        best_hub = top_candidates[0][1]
        best_meta = dict(top_candidates[0][2])

        # Refine closest candidate with road routing engine when coordinates exist
        if latitude is not None and longitude is not None and best_hub.latitude is not None and best_hub.longitude is not None:
            try:
                from app.services.routing.base import Waypoint

                road_best = None
                for _, hub, meta in top_candidates:
                    if hub.latitude is None or hub.longitude is None:
                        continue
                    res = RoutingEngine.compute_route(
                        start=(float(latitude), float(longitude)),
                        waypoints=[
                            Waypoint(
                                stop_id=hub.id,
                                label=hub.branch_name,
                                latitude=float(hub.latitude),
                                longitude=float(hub.longitude),
                            )
                        ],
                        vehicle_type=VehicleType.VAN,
                        objective="FASTEST",
                        return_to_hub=False,
                    )
                    road_cost = res.total_duration_min + meta["active_inventory"] * 0.25
                    if road_best is None or road_cost < road_best[0]:
                        road_best = (
                            road_cost,
                            hub,
                            {
                                **meta,
                                "road_distance_km": res.total_distance_km,
                                "road_eta_min": res.total_duration_min,
                                "provider_used": res.provider_used,
                            },
                        )
                if road_best is not None:
                    best_hub = road_best[1]
                    best_meta = road_best[2]
            except Exception:
                # Geodesic fallback remains deterministic if routing provider throws
                pass

        return best_hub, best_meta

    @classmethod
    def allocate_origin_and_dest_hubs(cls, db: Session, parcel: Parcel) -> Tuple[Branch, Branch, str]:
        """Resolve origin hub, destination hub, and parcel delivery_zone_key dynamically."""
        org_id = cls._parcel_org_id(parcel)
        origin_hub, _ = cls.allocate_hub_for_point(
            db,
            org_id,
            parcel.origin_latitude,
            parcel.origin_longitude,
            parcel.sender_pincode,
            fallback_branch_id=parcel.origin_branch_id,
        )
        dest_hub, _ = cls.allocate_hub_for_point(
            db,
            org_id,
            parcel.dest_latitude,
            parcel.dest_longitude,
            parcel.receiver_pincode,
            fallback_branch_id=parcel.dest_branch_id,
        )
        zone_key = compute_delivery_zone_key(
            parcel.receiver_city, parcel.receiver_pincode, parcel.dest_latitude, parcel.dest_longitude
        )
        if not parcel.delivery_zone_key:
            parcel.delivery_zone_key = zone_key
        return origin_hub, dest_hub, zone_key

    @classmethod
    def _build_org_hub_graph(cls, db: Session, organization_id: int) -> List[HubGraphEdge]:
        """Load active HubConnection rows or synthesize corridor graph across active organization hubs."""
        rows = (
            db.query(HubConnection)
            .filter(HubConnection.organization_id == organization_id, HubConnection.is_active == True)
            .all()
        )
        if rows:
            edges: List[HubGraphEdge] = []
            for r in rows:
                deps: Tuple[str, ...] = ()
                if r.departure_times_json:
                    try:
                        parsed = json.loads(r.departure_times_json)
                        if isinstance(parsed, list):
                            deps = tuple(str(x) for x in parsed)
                    except json.JSONDecodeError:
                        deps = ()
                edges.append(
                    HubGraphEdge(
                        origin_hub_id=int(r.origin_hub_id),
                        dest_hub_id=int(r.dest_hub_id),
                        road_distance_km=float(r.road_distance_km),
                        estimated_duration_min=float(r.estimated_duration_min),
                        transportation_cost_inr=float(r.transportation_cost_inr or 0.0),
                        handling_delay_min=float(r.handling_delay_min or 20.0),
                        departure_times=deps,
                        max_weight_kg=float(r.max_weight_kg or 1500.0),
                        max_volume_cbm=float(r.max_volume_cbm or 12.0),
                        reliability_score=float(r.reliability_score or 0.95),
                        is_active=bool(r.is_active),
                    )
                )
            return edges

        # Dynamic fallback corridor graph over active branches/hubs when no explicit HubConnection rows exist yet
        facilities = (
            db.query(Branch)
            .filter(
                Branch.organization_id == organization_id,
                Branch.is_active == True,
                Branch.operating_status == OperatingStatus.ACTIVE,
                Branch.latitude.isnot(None),
                Branch.longitude.isnot(None),
            )
            .all()
        )
        fallback_edges: List[HubGraphEdge] = []
        for a in facilities:
            for b in facilities:
                if a.id == b.id:
                    continue
                road_km = round(haversine_km(float(a.latitude), float(a.longitude), float(b.latitude), float(b.longitude)) * 1.28, 2)
                dur_min = round(max(12.0, (road_km / 42.0) * 60.0), 1)
                fallback_edges.append(
                    HubGraphEdge(
                        origin_hub_id=int(a.id),
                        dest_hub_id=int(b.id),
                        road_distance_km=road_km,
                        estimated_duration_min=dur_min,
                        transportation_cost_inr=round(road_km * 14.0, 2),
                        handling_delay_min=20.0,
                        departure_times=("08:00", "13:00", "18:30"),
                        max_weight_kg=2500.0,
                        max_volume_cbm=18.0,
                    )
                )
        return fallback_edges

    @classmethod
    def plan_hub_network_hops(
        cls,
        db: Session,
        organization_id: int,
        origin_hub_id: int,
        dest_hub_id: int,
        *,
        weight_kg: float = 1.0,
        volume_cbm: float = 0.01,
        priority: str = "NORMAL",
        objective: str = "EARLIEST_ARRIVAL",
        ready_at: Optional[datetime] = None,
    ) -> ScheduledHubPathResult:
        """Compute optimal scheduled multi-hop or direct hub-to-hub path (Models A/B/C)."""
        edges = cls._build_org_hub_graph(db, organization_id)
        try:
            return earliest_arrival_hub_route(
                edges=edges,
                origin_hub_id=origin_hub_id,
                dest_hub_id=dest_hub_id,
                ready_at=ready_at,
                weight_kg=weight_kg,
                volume_cbm=volume_cbm,
                priority=priority,
                objective=objective,
            )
        except ValueError as exc:
            # Ensure even disconnected custom test hubs degrade gracefully to single-hop road estimate if branches exist
            oh = db.query(Branch).filter(Branch.id == origin_hub_id).first()
            dh = db.query(Branch).filter(Branch.id == dest_hub_id).first()
            if oh and dh and oh.is_active and dh.is_active:
                if (
                    oh.latitude is not None
                    and oh.longitude is not None
                    and dh.latitude is not None
                    and dh.longitude is not None
                ):
                    road_km = round(
                        haversine_km(float(oh.latitude), float(oh.longitude), float(dh.latitude), float(dh.longitude))
                        * 1.28,
                        2,
                    )
                    dur_min = round(max(15.0, (road_km / 40.0) * 60.0), 1)
                else:
                    road_km = 25.0
                    dur_min = 45.0
                start_ts = ready_at or datetime.now(timezone.utc)
                return earliest_arrival_hub_route(
                    edges=[
                        HubGraphEdge(
                            origin_hub_id=origin_hub_id,
                            dest_hub_id=dest_hub_id,
                            road_distance_km=road_km,
                            estimated_duration_min=dur_min,
                            transportation_cost_inr=round(road_km * 15.0, 2),
                        )
                    ],
                    origin_hub_id=origin_hub_id,
                    dest_hub_id=dest_hub_id,
                    ready_at=start_ts,
                    weight_kg=weight_kg,
                    volume_cbm=volume_cbm,
                    priority=priority,
                    objective=objective,
                )
            raise HTTPException(status_code=400, detail=str(exc))

    @classmethod
    def get_k_shortest_hub_paths(
        cls,
        db: Session,
        organization_id: int,
        origin_hub_id: int,
        dest_hub_id: int,
        k: int = 3,
        objective: str = "SHORTEST_DISTANCE",
    ) -> List[Dict[str, Any]]:
        """Compute K shortest loopless hub paths via Yen's algorithm for dispatch transparency."""
        branches = (
            db.query(Branch)
            .filter(Branch.organization_id == organization_id, Branch.is_active == True)
            .all()
        )
        node_map: Dict[str, CorridorNode] = {
            str(b.id): CorridorNode(
                node_id=str(b.id),
                name=b.branch_name,
                latitude=float(b.latitude or 9.5851),
                longitude=float(b.longitude or 77.9553),
            )
            for b in branches
        }
        edges = cls._build_org_hub_graph(db, organization_id)
        adj: Dict[str, List[CorridorEdge]] = {nid: [] for nid in node_map}
        for e in edges:
            u, v = str(e.origin_hub_id), str(e.dest_hub_id)
            if u in node_map and v in node_map and e.is_active:
                adj[u].append(
                    CorridorEdge(
                        source_id=u,
                        target_id=v,
                        distance_km=e.road_distance_km,
                        duration_min=e.estimated_duration_min,
                    )
                )
        results = yens_k_shortest_paths(
            node_map=node_map,
            adjacency=adj,
            start_id=str(origin_hub_id),
            goal_id=str(dest_hub_id),
            k=k,
            objective=objective,
        )
        return [
            {
                "algorithm": r.algorithm,
                "hub_ids": [int(x) for x in r.path_ids],
                "hub_names": [node_map[x].name for x in r.path_ids],
                "total_distance_km": r.total_distance_km,
                "total_duration_min": r.total_duration_min,
                "edges_explored": r.edges_explored,
            }
            for r in results
        ]

    @classmethod
    def receive_at_hub(
        cls,
        db: Session,
        current_user: User,
        parcel_ref: str | int,
        hub_id: int,
        *,
        scan_qr: Optional[str] = None,
        measured_weight_kg: Optional[float] = None,
        condition_notes: Optional[str] = None,
        vehicle_id: Optional[int] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Receive parcel physically at a hub via verified QR scan, inspect weight/condition,
        complete incoming leg & assignment (releasing incoming agent workload), and create HubInventory.
        """
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for hub inward receiving")

        parcel = cls._resolve_parcel(db, parcel_ref, lock=True)
        org_id = cls._parcel_org_id(parcel)
        cls._assert_org_access(current_user, org_id)

        hub = db.query(Branch).filter(Branch.id == hub_id, Branch.organization_id == org_id).first()
        if not hub:
            raise HTTPException(status_code=404, detail="Target hub not found in organization")

        # Require cryptographic QR validation on inward hub scan when payload provided or enforce matching QR
        if scan_qr:
            try:
                decoded = verify_secure_qr_payload(scan_qr.strip())
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid parcel QR: {exc}")
            if decoded["tracking_number"] != parcel.tracking_number:
                raise HTTPException(
                    status_code=400,
                    detail=f"QR mismatch: scanned {decoded['tracking_number']}, expected {parcel.tracking_number}",
                )

        # Determine next planned hub from active ShipmentJourney
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        next_hub_id: Optional[int] = None
        if journey:
            if journey.dest_hub_id and int(hub.id) == int(journey.dest_hub_id):
                next_hub_id = None  # Reached final destination hub
            else:
                legs = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id)
                    .order_by(ShipmentLeg.sequence_order.asc())
                    .all()
                )
                for leg in legs:
                    if leg.leg_type == "HUB_TO_HUB" and leg.origin_branch_id == hub.id and leg.status != "COMPLETED":
                        next_hub_id = leg.dest_branch_id
                        break
                if next_hub_id is None and journey.dest_hub_id and journey.dest_hub_id != hub.id:
                    next_hub_id = journey.dest_hub_id

        # Decide target status safely for CustodyScan / ShipmentStateMachine
        is_dest_hub = False
        if journey and journey.dest_hub_id and int(journey.dest_hub_id) == int(hub.id):
            is_dest_hub = True
        elif int(parcel.dest_branch_id) == int(hub.id):
            is_dest_hub = True

        target_status = parcel.delivery_status
        scan_type = ScanType.ORIGIN_HUB_INWARD if hub.is_hub else ScanType.ORIGIN_INWARD
        if parcel.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKED_UP, ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED}:
            target_status = ParcelStatus.AT_ORIGIN_HUB if hub.is_hub else ParcelStatus.AT_ORIGIN_BRANCH
            scan_type = ScanType.ORIGIN_HUB_INWARD if hub.is_hub else ScanType.ORIGIN_INWARD
        elif parcel.delivery_status == ParcelStatus.IN_TRANSIT:
            if is_dest_hub:
                target_status = ParcelStatus.AT_DESTINATION_HUB if hub.is_hub else ParcelStatus.AT_DESTINATION_BRANCH
                scan_type = ScanType.DEST_HUB_INWARD if hub.is_hub else ScanType.DEST_INWARD
            else:
                target_status = ParcelStatus.AT_DESTINATION_HUB if hub.is_hub else ParcelStatus.AT_DESTINATION_BRANCH
                scan_type = ScanType.DEST_HUB_INWARD if hub.is_hub else ScanType.DEST_INWARD
        elif parcel.delivery_status == ParcelStatus.AT_DESTINATION_HUB and not hub.is_hub:
            target_status = ParcelStatus.AT_DESTINATION_BRANCH
            scan_type = ScanType.DEST_INWARD

        # Perform transition via ShipmentStateMachine + cryptographic CustodyScan
        scan_ref = f"HUBRCV-{parcel.tracking_number}-{hub.id}-{uuid.uuid4().hex[:8]}"
        if scan_qr:
            custody_res = CustodyService.process_scan(
                db,
                current_user,
                CustodyScanRequest(
                    tracking_number=scan_qr.strip(),
                    scan_type=scan_type,
                    branch_id=hub.id,
                    vehicle_id=vehicle_id,
                    latitude=latitude or hub.latitude,
                    longitude=longitude or hub.longitude,
                    notes=condition_notes or f"Hub inward scan at {hub.branch_name}",
                    scan_reference=scan_ref,
                ),
                commit=False,
            )
            # Align status if map differed from desired destination/origin status
            if parcel.delivery_status != target_status and ShipmentStateMachine.is_transition_allowed(parcel.delivery_status, target_status):
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=parcel,
                    to_status=target_status,
                    remarks=f"Hub inward at {hub.branch_name}",
                    location_name=f"{hub.branch_name}, {hub.city}",
                    branch_id=hub.id,
                    source="HUB_INWARD",
                    commit=False,
                )
        else:
            if parcel.delivery_status != target_status:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=parcel,
                    to_status=target_status,
                    remarks=condition_notes or f"Received at hub {hub.branch_name}",
                    location_name=f"{hub.branch_name}, {hub.city}",
                    branch_id=hub.id,
                    latitude=latitude or hub.latitude,
                    longitude=longitude or hub.longitude,
                    source="HUB_INWARD",
                    commit=False,
                )
            parcel.current_custodian_id = current_user.id
            parcel.current_branch_id = hub.id

        # Weight discrepancy inspection WITHOUT mutating customer billing automatically
        discrepancy_created = False
        if measured_weight_kg is not None:
            parcel.pickup_verified_weight_kg = float(measured_weight_kg)
            diff = abs(float(measured_weight_kg) - float(parcel.weight_kg))
            if diff > WEIGHT_DISCREPANCY_TOLERANCE_KG:
                dedup = f"WEIGHT_MISMATCH:{parcel.id}:{hub.id}"
                existing_exc = db.query(OperationalException).filter(OperationalException.dedup_key == dedup).first()
                if not existing_exc:
                    db.add(
                        OperationalException(
                            organization_id=org_id,
                            branch_id=hub.id,
                            parcel_id=parcel.id,
                            exception_type="WEIGHT_MISMATCH_REVIEW",
                            severity="MEDIUM",
                            status="OPEN",
                            dedup_key=dedup,
                            title=f"Weight discrepancy detected at {hub.branch_code}",
                            description=(
                                f"Booked weight {parcel.weight_kg:.2f} kg vs measured {float(measured_weight_kg):.2f} kg "
                                f"(delta {diff:.2f} kg). Billing preserved pending manager review."
                            ),
                            metadata_json=json.dumps(
                                {
                                    "booked_weight_kg": float(parcel.weight_kg),
                                    "measured_weight_kg": float(measured_weight_kg),
                                    "delta_kg": round(diff, 2),
                                    "hub_id": hub.id,
                                }
                            ),
                        )
                    )
                    discrepancy_created = True

        # Complete incoming active pickup/transfer assignment and release agent workload safely
        active_incoming = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.assignment_type.in_([AssignmentType.PICKUP, AssignmentType.TRANSFER]),
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .all()
        )
        now = datetime.now(timezone.utc)
        for assign in active_incoming:
            assign.status = AssignmentStatus.COMPLETED
            assign.completed_at = now
            presence = db.query(AgentPresence).filter(AgentPresence.user_id == assign.employee_id).first()
            if presence and int(presence.active_task_count or 0) > 0:
                presence.active_task_count = int(presence.active_task_count) - 1
            if assign.vehicle_id:
                veh = db.query(Vehicle).filter(Vehicle.id == assign.vehicle_id).first()
                if veh and float(veh.current_load_kg or 0.0) > 0:
                    veh.current_load_kg = max(0.0, float(veh.current_load_kg) - float(parcel.weight_kg or 0.0))

        # Mark incoming journey leg COMPLETED and advance current_leg_sequence
        if journey:
            legs = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id)
                .order_by(ShipmentLeg.sequence_order.asc())
                .all()
            )
            for leg in legs:
                if leg.status in {"PENDING", "ACTIVE", "IN_PROGRESS"} and leg.leg_type in {
                    "PICKUP_TO_BRANCH",
                    "BRANCH_TO_ORIGIN_HUB",
                    "HUB_TO_HUB",
                    "DEST_HUB_TO_BRANCH",
                }:
                    if leg.dest_branch_id is None or int(leg.dest_branch_id) == int(hub.id) or leg.leg_type == "PICKUP_TO_BRANCH":
                        leg.status = "COMPLETED"
                        leg.completed_at = leg.completed_at or now
                        if leg.sequence_order >= int(journey.current_leg_sequence or 1):
                            journey.current_leg_sequence = leg.sequence_order + 1
                        break

        # Upsert active HubInventory row
        zone_key = parcel.delivery_zone_key or compute_delivery_zone_key(
            parcel.receiver_city, parcel.receiver_pincode, parcel.dest_latitude, parcel.dest_longitude
        )
        parcel.delivery_zone_key = zone_key
        dest_ref_hub = db.query(Branch).filter(Branch.id == (next_hub_id or parcel.dest_branch_id)).first()
        bin_code = compute_sortation_bin_code(
            dest_ref_hub.branch_code if dest_ref_hub else hub.branch_code,
            zone_key,
        )
        inv = (
            db.query(HubInventory)
            .filter(
                HubInventory.parcel_id == parcel.id,
                HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]),
            )
            .first()
        )
        if inv:
            inv.hub_id = hub.id
            inv.next_hub_id = next_hub_id
            inv.sortation_bin = bin_code
            inv.status = "RECEIVED"
            inv.received_by_id = current_user.id
            inv.received_at = now
            inv.notes = condition_notes
        else:
            inv = HubInventory(
                organization_id=org_id,
                hub_id=hub.id,
                parcel_id=parcel.id,
                next_hub_id=next_hub_id,
                sortation_bin=bin_code,
                staging_zone="GENERAL",
                status="RECEIVED",
                received_by_id=current_user.id,
                received_at=now,
                notes=condition_notes,
            )
            db.add(inv)
            db.flush()

        OutboxService.enqueue(
            db,
            event_type="HUB_RECEIVED",
            aggregate_type="PARCEL",
            aggregate_id=parcel.id,
            organization_id=org_id,
            branch_id=hub.id,
            tracking_number=parcel.tracking_number,
            actor_user_id=current_user.id,
            idempotency_key=f"hub-receive:{parcel.id}:{hub.id}:{inv.id}",
            payload={
                "tracking_number": parcel.tracking_number,
                "hub_id": hub.id,
                "hub_code": hub.branch_code,
                "next_hub_id": next_hub_id,
                "sortation_bin": bin_code,
                "weight_discrepancy": discrepancy_created,
            },
        )
        record_audit_log(
            db,
            action="HUB_PARCEL_RECEIVED",
            resource_type="PARCEL",
            resource_id=str(parcel.id),
            actor=current_user,
            organization_id=org_id,
            details={"tracking_number": parcel.tracking_number, "hub_id": hub.id, "hub_code": hub.branch_code, "sortation_bin": bin_code},
        )
        if commit:
            db.commit()
            db.refresh(inv)
        return {
            "parcel_id": parcel.id,
            "tracking_number": parcel.tracking_number,
            "delivery_status": parcel.delivery_status.value,
            "hub_id": hub.id,
            "hub_code": hub.branch_code,
            "next_hub_id": next_hub_id,
            "sortation_bin": bin_code,
            "hub_inventory_id": inv.id,
            "weight_discrepancy_flagged": discrepancy_created,
        }

    @classmethod
    def sort_parcel_in_hub(
        cls,
        db: Session,
        current_user: User,
        parcel_ref: str | int,
        hub_id: int,
        *,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Hash-sort and priority-score parcel inside a hub:
        - Determines if Model A (same hub -> skip middle-mile, stage for LOCAL_DELIVERY) applies,
        - Or Model B/C (stage for DIRECT_TRANSFER / REGIONAL_TRANSFER to next_hub_id).
        """
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for hub sorting")

        parcel = cls._resolve_parcel(db, parcel_ref, lock=True)
        org_id = cls._parcel_org_id(parcel)
        cls._assert_org_access(current_user, org_id)

        hub = db.query(Branch).filter(Branch.id == hub_id, Branch.organization_id == org_id).first()
        if not hub:
            raise HTTPException(status_code=404, detail="Hub not found in organization")

        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        dest_hub_id = (journey.dest_hub_id if journey and journey.dest_hub_id else parcel.dest_branch_id)
        is_same_hub_local = int(hub.id) == int(dest_hub_id)

        next_hub_id: Optional[int] = None
        if not is_same_hub_local:
            path = cls.plan_hub_network_hops(
                db,
                org_id,
                hub.id,
                int(dest_hub_id),
                weight_kg=float(parcel.weight_kg or 1.0),
                volume_cbm=compute_parcel_volume_cbm(parcel),
                priority=parcel.service_type.value if parcel.service_type else "NORMAL",
            )
            if path.hops:
                next_hub_id = path.hops[0].dest_hub_id

        # Priority queue scoring: service priority + shipment age + open exception hold check
        open_exc = (
            db.query(OperationalException)
            .filter(OperationalException.parcel_id == parcel.id, OperationalException.status == "OPEN")
            .first()
        )
        zone_key = parcel.delivery_zone_key or compute_delivery_zone_key(
            parcel.receiver_city, parcel.receiver_pincode, parcel.dest_latitude, parcel.dest_longitude
        )
        next_hub = db.query(Branch).filter(Branch.id == next_hub_id).first() if next_hub_id else None
        bin_code = compute_sortation_bin_code(
            next_hub.branch_code if next_hub else hub.branch_code,
            zone_key,
        )

        if open_exc:
            staging_zone = "HOLD"
        elif is_same_hub_local:
            staging_zone = "LOCAL_DELIVERY"
        elif parcel.service_type in {ServiceType.EXPRESS, ServiceType.SAME_DAY}:
            staging_zone = "EXPRESS"
        elif next_hub_id and next_hub_id == dest_hub_id:
            staging_zone = "DIRECT_TRANSFER"
        else:
            staging_zone = "REGIONAL_TRANSFER"

        # Compute deterministic priority score for dispatch ordering
        svc_key = parcel.service_type.value if parcel.service_type else "STANDARD"
        base_score = PRIORITY_SCORE_BASE.get(svc_key, 35.0)
        created = parcel.created_at.replace(tzinfo=timezone.utc) if parcel.created_at and parcel.created_at.tzinfo is None else (parcel.created_at or datetime.now(timezone.utc))
        age_hours = max(0.0, (datetime.now(timezone.utc) - created).total_seconds() / 3600.0)
        priority_score = round(base_score + min(40.0, age_hours * 1.5), 2)

        if parcel.delivery_status != ParcelStatus.SORTED and ShipmentStateMachine.is_transition_allowed(
            parcel.delivery_status, ParcelStatus.SORTED
        ):
            ShipmentStateMachine.transition(
                db=db,
                current_user=current_user,
                parcel=parcel,
                to_status=ParcelStatus.SORTED,
                remarks=f"Hash-sorted into {bin_code} [{staging_zone}] (priority score {priority_score})",
                location_name=f"{hub.branch_name}, {hub.city}",
                branch_id=hub.id,
                source="HUB_SORT",
                commit=False,
            )

        now = datetime.now(timezone.utc)
        inv = (
            db.query(HubInventory)
            .filter(
                HubInventory.parcel_id == parcel.id,
                HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]),
            )
            .first()
        )
        inv_status = "STAGED" if is_same_hub_local else "SORTED"
        if inv:
            inv.hub_id = hub.id
            inv.next_hub_id = next_hub_id
            inv.sortation_bin = bin_code
            inv.staging_zone = staging_zone
            inv.status = inv_status
            inv.sorted_by_id = current_user.id
            inv.sorted_at = now
        else:
            inv = HubInventory(
                organization_id=org_id,
                hub_id=hub.id,
                parcel_id=parcel.id,
                next_hub_id=next_hub_id,
                sortation_bin=bin_code,
                staging_zone=staging_zone,
                status=inv_status,
                received_by_id=current_user.id,
                sorted_by_id=current_user.id,
                received_at=now,
                sorted_at=now,
            )
            db.add(inv)
            db.flush()

        OutboxService.enqueue(
            db,
            event_type="PARCEL_SORTED",
            aggregate_type="PARCEL",
            aggregate_id=parcel.id,
            organization_id=org_id,
            branch_id=hub.id,
            tracking_number=parcel.tracking_number,
            actor_user_id=current_user.id,
            idempotency_key=f"hub-sort:{parcel.id}:{hub.id}:{bin_code}:{staging_zone}",
            payload={
                "tracking_number": parcel.tracking_number,
                "hub_id": hub.id,
                "next_hub_id": next_hub_id,
                "sortation_bin": bin_code,
                "staging_zone": staging_zone,
                "priority_score": priority_score,
                "skip_middle_mile": is_same_hub_local,
            },
        )
        if commit:
            db.commit()
            db.refresh(inv)
        return {
            "parcel_id": parcel.id,
            "tracking_number": parcel.tracking_number,
            "delivery_status": parcel.delivery_status.value,
            "hub_id": hub.id,
            "next_hub_id": next_hub_id,
            "sortation_bin": bin_code,
            "staging_zone": staging_zone,
            "priority_score": priority_score,
            "skip_middle_mile": is_same_hub_local,
            "hub_inventory_id": inv.id,
        }

    @classmethod
    def get_hub_inventory(
        cls,
        db: Session,
        current_user: User,
        hub_id: int,
    ) -> Dict[str, Any]:
        """List active hub inventory grouped by staging zone and hash-sorted bin."""
        hub = db.query(Branch).filter(Branch.id == hub_id).first()
        if not hub:
            raise HTTPException(status_code=404, detail="Hub not found")
        cls._assert_org_access(current_user, hub.organization_id)

        rows = (
            db.query(HubInventory)
            .filter(
                HubInventory.hub_id == hub_id,
                HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]),
            )
            .order_by(HubInventory.received_at.asc())
            .all()
        )
        by_zone: Dict[str, int] = {}
        items: List[Dict[str, Any]] = []
        for r in rows:
            by_zone[r.staging_zone] = by_zone.get(r.staging_zone, 0) + 1
            p = r.parcel
            items.append(
                {
                    "inventory_id": r.id,
                    "parcel_id": r.parcel_id,
                    "tracking_number": p.tracking_number if p else None,
                    "weight_kg": float(p.weight_kg) if p else 0.0,
                    "volume_cbm": compute_parcel_volume_cbm(p) if p else 0.0,
                    "service_type": p.service_type.value if p and p.service_type else "STANDARD",
                    "delivery_status": p.delivery_status.value if p else None,
                    "next_hub_id": r.next_hub_id,
                    "sortation_bin": r.sortation_bin,
                    "staging_zone": r.staging_zone,
                    "status": r.status,
                    "received_at": r.received_at.isoformat() if r.received_at else None,
                    "sorted_at": r.sorted_at.isoformat() if r.sorted_at else None,
                }
            )
        return {
            "hub_id": hub.id,
            "hub_code": hub.branch_code,
            "hub_name": hub.branch_name,
            "total_active_parcels": len(items),
            "by_staging_zone": by_zone,
            "items": items,
        }
