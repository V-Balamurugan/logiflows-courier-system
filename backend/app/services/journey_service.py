"""Multi-leg ShipmentJourney orchestration, Dijkstra/A* hub routing, last-mile auto-dispatch, and POD/attempt tracking."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.dispatch_network import (
    AgentPresence,
    DeliveryAttempt,
    GeofenceEvent,
    PickupRequest,
    ShipmentJourney,
    ShipmentLeg,
)
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    OperatingStatus,
    ParcelStatus,
    ScanType,
    UserRole,
    VehicleType,
)
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.custody import CustodyScanRequest
from app.services.custody_service import CustodyService
from app.services.pickup_assignment_service import PickupAssignmentService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.routing.graph_solvers import (
    CorridorNode,
    astar_shortest_path,
    build_tamil_nadu_corridor_graph,
)
from app.services.routing.local import haversine_km
from app.services.state_machine import ShipmentStateMachine

CUSTOMER_STATUS_LABELS: Dict[ParcelStatus, str] = {
    ParcelStatus.BOOKED: "Booking confirmed — finding nearby pickup agent",
    ParcelStatus.PICKUP_SCHEDULED: "Pickup agent assigned and en route to sender",
    ParcelStatus.PICKUP_FAILED: "Pickup attempt delayed — rescheduling",
    ParcelStatus.PICKED_UP: "Parcel collected — heading to origin branch",
    ParcelStatus.AT_ORIGIN_BRANCH: "Received at origin branch for dispatch",
    ParcelStatus.SORTED: "Sorted for regional hub transfer",
    ParcelStatus.AT_ORIGIN_HUB: "Arrived at origin regional sorting hub",
    ParcelStatus.IN_TRANSIT: "In inter-city hub-to-hub transit",
    ParcelStatus.AT_DESTINATION_HUB: "Arrived at destination regional hub",
    ParcelStatus.AT_DESTINATION_BRANCH: "Arrived at destination delivery branch",
    ParcelStatus.OUT_FOR_DELIVERY: "Out for final-mile delivery",
    ParcelStatus.DELIVERED: "Delivered to consignee",
    ParcelStatus.DELIVERY_FAILED: "Delivery attempt unsuccessful — action needed",
    ParcelStatus.CANCELLED: "Shipment cancelled",
}


class JourneyService:
    """Orchestrates connected ShipmentJourney legs from doorstep pickup to final delivery."""

    @staticmethod
    def _resolve_regional_hub(db: Session, branch: Branch) -> Branch:
        if branch.is_hub:
            return branch
        if branch.parent_hub_id:
            ph = db.query(Branch).filter(Branch.id == branch.parent_hub_id, Branch.is_active == True).first()
            if ph:
                return ph
        hubs = (
            db.query(Branch)
            .filter(
                Branch.organization_id == branch.organization_id,
                Branch.is_active == True,
                Branch.is_hub == True,
                Branch.operating_status == OperatingStatus.ACTIVE,
                Branch.latitude.isnot(None),
                Branch.longitude.isnot(None),
            )
            .all()
        )
        if not hubs or branch.latitude is None or branch.longitude is None:
            return branch
        return min(
            hubs,
            key=lambda h: haversine_km(
                float(branch.latitude), float(branch.longitude), float(h.latitude), float(h.longitude)
            ),
        )

    @classmethod
    def create_journey_for_parcel(
        cls,
        db: Session,
        parcel: Parcel,
        sender_lat: Optional[float] = None,
        sender_lng: Optional[float] = None,
        receiver_lat: Optional[float] = None,
        receiver_lng: Optional[float] = None,
        bypass_hub_policy: Optional[bool] = None,
    ) -> ShipmentJourney:
        """Build connected multi-leg ShipmentJourney cleanly; skip hubs when direct local delivery applies."""
        existing = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if existing:
            return existing

        origin_branch = db.query(Branch).filter(Branch.id == parcel.origin_branch_id).first()
        dest_branch = db.query(Branch).filter(Branch.id == parcel.dest_branch_id).first()
        if not origin_branch or not dest_branch:
            raise HTTPException(status_code=400, detail="Origin and destination branches are required for journey planning")

        s_lat = sender_lat if sender_lat is not None else (parcel.origin_latitude or origin_branch.latitude or 13.0827)
        s_lng = sender_lng if sender_lng is not None else (parcel.origin_longitude or origin_branch.longitude or 80.2707)
        r_lat = receiver_lat if receiver_lat is not None else (parcel.dest_latitude or dest_branch.latitude or 13.0827)
        r_lng = receiver_lng if receiver_lng is not None else (parcel.dest_longitude or dest_branch.longitude or 80.2707)

        origin_hub = cls._resolve_regional_hub(db, origin_branch)
        dest_hub = cls._resolve_regional_hub(db, dest_branch)

        direct_km = haversine_km(float(s_lat), float(s_lng), float(r_lat), float(r_lng))
        if bypass_hub_policy is None:
            bypass_hub = (
                origin_branch.id == dest_branch.id
                and direct_km <= 25.0
                and origin_branch.city.lower() == dest_branch.city.lower()
            )
        else:
            bypass_hub = bypass_hub_policy

        journey = ShipmentJourney(
            organization_id=origin_branch.organization_id,
            parcel_id=parcel.id,
            origin_branch_id=origin_branch.id,
            origin_hub_id=None if bypass_hub else origin_hub.id,
            dest_hub_id=None if bypass_hub else dest_hub.id,
            dest_branch_id=dest_branch.id,
            bypass_hub=bypass_hub,
            current_leg_sequence=1,
            journey_status="PLANNED",
        )
        db.add(journey)
        db.flush()

        def _add_leg(
            seq: int,
            leg_type: str,
            src_label: str,
            src_lat_v: float,
            src_lng_v: float,
            dst_label: str,
            dst_lat_v: float,
            dst_lng_v: float,
            vehicle_type: VehicleType = VehicleType.VAN,
            compute_alts: bool = True,
        ) -> None:
            alts_data = (
                compute_alternative_road_routes(
                    src_lat_v, src_lng_v, dst_lat_v, dst_lng_v, vehicle_type=vehicle_type, max_alternatives=3, db=db
                )
                if compute_alts
                else {"selected_alternative_id": None, "alternatives": []}
            )
            first_alt = alts_data["alternatives"][0] if alts_data["alternatives"] else None
            db.add(
                ShipmentLeg(
                    journey_id=journey.id,
                    organization_id=journey.organization_id,
                    sequence_order=seq,
                    leg_type=leg_type,
                    source_label=src_label,
                    source_lat=round(float(src_lat_v), 6),
                    source_lng=round(float(src_lng_v), 6),
                    dest_label=dst_label,
                    dest_lat=round(float(dst_lat_v), 6),
                    dest_lng=round(float(dst_lng_v), 6),
                    selected_alternative_id=alts_data["selected_alternative_id"],
                    alternatives_json=json.dumps(alts_data["alternatives"]) if alts_data["alternatives"] else None,
                    estimated_distance_km=first_alt["distance_km"] if first_alt else round(haversine_km(src_lat_v, src_lng_v, dst_lat_v, dst_lng_v) * 1.3, 2),
                    estimated_duration_min=first_alt["duration_min"] if first_alt else 20.0,
                    status="PENDING",
                )
            )

        ob_lat = float(origin_branch.latitude or s_lat)
        ob_lng = float(origin_branch.longitude or s_lng)
        oh_lat = float(origin_hub.latitude or ob_lat)
        oh_lng = float(origin_hub.longitude or ob_lng)
        dh_lat = float(dest_hub.latitude or r_lat)
        dh_lng = float(dest_hub.longitude or r_lng)
        db_lat = float(dest_branch.latitude or r_lat)
        db_lng = float(dest_branch.longitude or r_lng)

        seq = 1
        # Leg 1: Doorstep agent -> Sender
        _add_leg(
            seq,
            "PICKUP_TO_SENDER",
            f"Pickup Agent Zone ({parcel.sender_city})",
            ob_lat,
            ob_lng,
            f"{parcel.sender_city} Doorstep ({parcel.sender_pincode})",
            float(s_lat),
            float(s_lng),
            VehicleType.BIKE,
            compute_alts=False,
        )
        seq += 1

        if bypass_hub:
            # Direct local service without regional hub detour
            _add_leg(
                seq,
                "PICKUP_TO_BRANCH",
                f"{parcel.sender_city} Doorstep",
                float(s_lat),
                float(s_lng),
                f"{origin_branch.branch_name} ({origin_branch.city})",
                ob_lat,
                ob_lng,
                VehicleType.BIKE,
            )
            seq += 1
            _add_leg(
                seq,
                "LAST_MILE_TO_RECEIVER",
                f"{dest_branch.branch_name} ({dest_branch.city})",
                db_lat,
                db_lng,
                f"{parcel.receiver_city} Drop ({parcel.receiver_pincode})",
                float(r_lat),
                float(r_lng),
                VehicleType.SCOOTER,
            )
        else:
            # Full multi-tier network: Doorstep -> Origin Branch -> Origin Hub -> Dest Hub -> Dest Branch -> Receiver
            _add_leg(
                seq,
                "PICKUP_TO_BRANCH",
                f"{parcel.sender_city} Doorstep",
                float(s_lat),
                float(s_lng),
                f"{origin_branch.branch_name} ({origin_branch.city})",
                ob_lat,
                ob_lng,
                VehicleType.BIKE,
            )
            seq += 1
            if origin_branch.id != origin_hub.id:
                _add_leg(
                    seq,
                    "BRANCH_TO_ORIGIN_HUB",
                    f"{origin_branch.branch_name}",
                    ob_lat,
                    ob_lng,
                    f"{origin_hub.branch_name} [Origin Hub]",
                    oh_lat,
                    oh_lng,
                    VehicleType.VAN,
                )
                seq += 1
            if origin_hub.id != dest_hub.id:
                _add_leg(
                    seq,
                    "HUB_TO_HUB",
                    f"{origin_hub.branch_name} [Origin Hub]",
                    oh_lat,
                    oh_lng,
                    f"{dest_hub.branch_name} [Destination Hub]",
                    dh_lat,
                    dh_lng,
                    VehicleType.TRUCK,
                )
                seq += 1
            if dest_hub.id != dest_branch.id:
                _add_leg(
                    seq,
                    "DEST_HUB_TO_BRANCH",
                    f"{dest_hub.branch_name} [Destination Hub]",
                    dh_lat,
                    dh_lng,
                    f"{dest_branch.branch_name}",
                    db_lat,
                    db_lng,
                    VehicleType.VAN,
                )
                seq += 1
            _add_leg(
                seq,
                "LAST_MILE_TO_RECEIVER",
                f"{dest_branch.branch_name} ({dest_branch.city})",
                db_lat,
                db_lng,
                f"{parcel.receiver_city} Drop ({parcel.receiver_pincode})",
                float(r_lat),
                float(r_lng),
                VehicleType.BIKE,
            )

        db.commit()
        db.refresh(journey)
        return journey

    @classmethod
    def select_leg_alternative(
        cls,
        db: Session,
        journey_id: int,
        leg_id: int,
        alternative_id: str,
        actor_user: User,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Switch active alternative road route on a ShipmentLeg and record choice."""
        leg = (
            db.query(ShipmentLeg)
            .filter(ShipmentLeg.id == leg_id, ShipmentLeg.journey_id == journey_id)
            .first()
        )
        if not leg:
            raise HTTPException(status_code=404, detail="Shipment leg not found")
        if actor_user.role != UserRole.SUPER_ADMIN and actor_user.organization_id != leg.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized across organizations")
        if not leg.alternatives_json:
            raise HTTPException(status_code=400, detail="No route alternatives stored for this leg")

        alts = json.loads(leg.alternatives_json)
        match = next((a for a in alts if a.get("alternative_id") == alternative_id), None)
        if not match:
            raise HTTPException(status_code=404, detail=f"Alternative route '{alternative_id}' not found on leg")

        for a in alts:
            is_sel = a.get("alternative_id") == alternative_id
            a["is_selected"] = is_sel
            a["stroke_color"] = "#2563EB" if is_sel else "#64748B"

        leg.selected_alternative_id = alternative_id
        leg.alternatives_json = json.dumps(alts)
        leg.estimated_distance_km = match.get("distance_km")
        leg.estimated_duration_min = match.get("duration_min")

        journey = db.query(ShipmentJourney).filter(ShipmentJourney.id == journey_id).first()
        if journey:
            summary = json.loads(journey.selected_route_summary_json) if journey.selected_route_summary_json else {}
            summary[f"leg_{leg.sequence_order}_override"] = {
                "alternative_id": alternative_id,
                "label": match.get("label"),
                "updated_by_id": actor_user.id,
                "reason": reason or "Dispatcher/driver route selection",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            journey.selected_route_summary_json = json.dumps(summary)

        db.commit()
        db.refresh(leg)
        return {
            "leg_id": leg.id,
            "leg_type": leg.leg_type,
            "selected_alternative_id": leg.selected_alternative_id,
            "estimated_distance_km": leg.estimated_distance_km,
            "estimated_duration_min": leg.estimated_duration_min,
            "alternatives": alts,
        }

    @classmethod
    def dispatch_interhub_linehaul(
        cls,
        db: Session,
        parcel: Parcel,
        actor_user: User,
    ) -> Dict[str, Any]:
        """Advance parcel from AT_ORIGIN_BRANCH across Origin Hub -> A*/Dijkstra Linehaul -> Dest Hub -> Dest Branch."""
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if not journey:
            journey = cls.create_journey_for_parcel(db, parcel)

        if journey.bypass_hub:
            return {"status": "HUB_BYPASSED_DIRECT_DELIVERY", "parcel_status": parcel.delivery_status.value}

        now = datetime.now(timezone.utc)
        origin_branch = db.query(Branch).filter(Branch.id == journey.origin_branch_id).first()
        origin_hub = db.query(Branch).filter(Branch.id == (journey.origin_hub_id or journey.origin_branch_id)).first()
        dest_hub = db.query(Branch).filter(Branch.id == (journey.dest_hub_id or journey.dest_branch_id)).first()
        dest_branch = db.query(Branch).filter(Branch.id == journey.dest_branch_id).first()

        # Select suitable trunk/linehaul vehicle cleanly
        linehaul_vehicle = (
            db.query(Vehicle)
            .filter(
                Vehicle.branch_id.in_([b.id for b in [origin_hub, origin_branch] if b]),
                Vehicle.is_active == True,
                Vehicle.vehicle_type.in_([VehicleType.TRUCK, VehicleType.MINI_TRUCK, VehicleType.MEDIUM_TRUCK, VehicleType.VAN, VehicleType.LIGHT_COMMERCIAL]),
            )
            .order_by(Vehicle.max_weight_kg.desc())
            .first()
        )
        veh_id = linehaul_vehicle.id if linehaul_vehicle else None

        # Run A* hub path computation across active hubs in the org for corridor trace
        hubs = (
            db.query(Branch)
            .filter(
                Branch.organization_id == journey.organization_id,
                Branch.is_active == True,
                Branch.latitude.isnot(None),
                Branch.longitude.isnot(None),
            )
            .all()
        )
        corridor_trace: List[str] = []
        if origin_hub and dest_hub and len(hubs) >= 2:
            nodes = [
                CorridorNode(f"HUB_{h.id}", f"{h.branch_name} ({h.city})", float(h.latitude), float(h.longitude))
                for h in hubs
            ]
            node_map, adj = build_tamil_nadu_corridor_graph(nodes, k_nearest=4, vehicle_type=VehicleType.TRUCK)
            try:
                sp = astar_shortest_path(node_map, adj, f"HUB_{origin_hub.id}", f"HUB_{dest_hub.id}", objective="FASTEST")
                corridor_trace = [node_map[nid].name for nid in sp.path_ids]
            except Exception:
                corridor_trace = [origin_hub.branch_name, dest_hub.branch_name]

        def _scan_if_needed(target_status: ParcelStatus, scan_type: ScanType, b: Optional[Branch], note: str) -> None:
            if parcel.delivery_status == target_status:
                return
            CustodyService.process_scan(
                db=db,
                current_user=actor_user,
                req=CustodyScanRequest(
                    tracking_number=parcel.tracking_number,
                    scan_type=scan_type,
                    branch_id=b.id if b else parcel.origin_branch_id,
                    vehicle_id=veh_id,
                    latitude=float(b.latitude) if (b and b.latitude is not None) else None,
                    longitude=float(b.longitude) if (b and b.longitude is not None) else None,
                    notes=note,
                ),
            )
            db.refresh(parcel)

        if parcel.delivery_status == ParcelStatus.BOOKED:
            _scan_if_needed(ParcelStatus.AT_ORIGIN_BRANCH, ScanType.ORIGIN_INWARD, origin_branch, "Origin branch intake")
        if parcel.delivery_status == ParcelStatus.PICKED_UP:
            _scan_if_needed(ParcelStatus.AT_ORIGIN_BRANCH, ScanType.ORIGIN_INWARD, origin_branch, "Origin branch intake")
        if parcel.delivery_status == ParcelStatus.AT_ORIGIN_BRANCH:
            _scan_if_needed(ParcelStatus.SORTED, ScanType.SORTING, origin_branch, "Sorted at origin branch for regional hub linehaul")
        if parcel.delivery_status == ParcelStatus.SORTED:
            _scan_if_needed(ParcelStatus.AT_ORIGIN_HUB, ScanType.ORIGIN_HUB_INWARD, origin_hub, f"Arrived at origin hub: {origin_hub.branch_name if origin_hub else 'Origin Hub'}")
        if parcel.delivery_status == ParcelStatus.AT_ORIGIN_HUB:
            _scan_if_needed(
                ParcelStatus.IN_TRANSIT,
                ScanType.HUB_OUTWARD,
                origin_hub,
                f"Dispatched on inter-hub corridor ({' -> '.join(corridor_trace) if corridor_trace else 'Regional Linehaul'}).",
            )
        if parcel.delivery_status == ParcelStatus.IN_TRANSIT:
            _scan_if_needed(ParcelStatus.AT_DESTINATION_HUB, ScanType.DEST_HUB_INWARD, dest_hub, f"Received at destination hub: {dest_hub.branch_name if dest_hub else 'Dest Hub'}")
        if parcel.delivery_status == ParcelStatus.AT_DESTINATION_HUB:
            _scan_if_needed(ParcelStatus.AT_DESTINATION_BRANCH, ScanType.DEST_INWARD, dest_branch, f"Transferred from destination hub to delivery branch: {dest_branch.branch_name if dest_branch else 'Dest Branch'}")

        # Mark intermediate legs completed cleanly
        for leg in journey.legs:
            if leg.leg_type in {"PICKUP_TO_SENDER", "PICKUP_TO_BRANCH", "BRANCH_TO_ORIGIN_HUB", "HUB_TO_HUB", "DEST_HUB_TO_BRANCH"}:
                if leg.status != "COMPLETED":
                    leg.status = "COMPLETED"
                    leg.started_at = leg.started_at or now
                    leg.completed_at = now
                    if veh_id and not leg.assigned_vehicle_id:
                        leg.assigned_vehicle_id = veh_id

        summary = json.loads(journey.selected_route_summary_json) if journey.selected_route_summary_json else {}
        summary["interhub_corridor"] = corridor_trace
        journey.selected_route_summary_json = json.dumps(summary)
        db.commit()
        return {
            "status": "AT_DESTINATION_BRANCH",
            "parcel_status": parcel.delivery_status.value,
            "corridor_trace": corridor_trace,
            "vehicle_id": veh_id,
        }

    @classmethod
    def auto_assign_last_mile(
        cls,
        db: Session,
        parcel: Parcel,
        actor_user: User,
    ) -> Dict[str, Any]:
        """Auto-select available nearby delivery agent at destination branch and start last-mile delivery."""
        dest_branch = db.query(Branch).filter(Branch.id == parcel.dest_branch_id).first()
        if not dest_branch:
            raise HTTPException(status_code=404, detail="Destination branch not found")

        ref_lat = float(dest_branch.latitude or parcel.dest_latitude or 13.0827)
        ref_lng = float(dest_branch.longitude or parcel.dest_longitude or 80.2707)

        nearby = PickupAssignmentService.find_nearby_agents(
            db=db,
            organization_id=dest_branch.organization_id,
            target_lat=ref_lat,
            target_lng=ref_lng,
            weight_kg=parcel.weight_kg,
            branch_lat=parcel.dest_latitude,
            branch_lng=parcel.dest_longitude,
        )
        candidates = nearby["candidates"]
        if not candidates:
            raise HTTPException(
                status_code=409,
                detail="No online available delivery agent near destination branch for auto last-mile assignment.",
            )

        best = candidates[0]
        agent_id = best["agent_id"]
        vehicle_id = best["vehicle_id"]
        now = datetime.now(timezone.utc)

        # Ensure parcel is transitioned cleanly to OUT_FOR_DELIVERY
        agent_user = db.query(User).filter(User.id == agent_id).first()
        da = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.assignment_type == AssignmentType.LAST_MILE,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .first()
        )
        if not da:
            da = DeliveryAssignment(
                parcel_id=parcel.id,
                employee_id=agent_id,
                vehicle_id=vehicle_id,
                assignment_type=AssignmentType.LAST_MILE,
                status=AssignmentStatus.IN_PROGRESS,
                notes="Auto-assigned last-mile delivery agent via Phase 15 engine",
            )
            db.add(da)
            db.flush()

        CustodyService.process_scan(
            db=db,
            current_user=actor_user,
            req=CustodyScanRequest(
                tracking_number=parcel.tracking_number,
                scan_type=ScanType.OUT_FOR_DELIVERY,
                branch_id=dest_branch.id,
                vehicle_id=vehicle_id,
                latitude=ref_lat,
                longitude=ref_lng,
                notes=f"Out for delivery assigned to {best['agent_name']} ({best['pickup_eta_min']} min ETA).",
            ),
        )

        presence = db.query(AgentPresence).filter(AgentPresence.user_id == agent_id).first()
        if presence:
            presence.active_task_count = int(presence.active_task_count or 0) + 1
            presence.is_available = presence.active_task_count < presence.max_concurrent_tasks

        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if journey:
            last_leg = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "LAST_MILE_TO_RECEIVER")
                .first()
            )
            if last_leg:
                last_leg.assigned_agent_id = agent_id
                last_leg.assigned_vehicle_id = vehicle_id
                last_leg.status = "IN_PROGRESS"
                last_leg.started_at = now
                journey.current_leg_sequence = last_leg.sequence_order
            journey.journey_status = "IN_PROGRESS"

        db.commit()
        return {
            "status": "OUT_FOR_DELIVERY",
            "parcel_status": ParcelStatus.OUT_FOR_DELIVERY.value,
            "assigned_agent": best,
            "assignment_id": da.id,
        }

    @classmethod
    def record_delivery_outcome(
        cls,
        db: Session,
        parcel: Parcel,
        actor_user: User,
        delivered: bool,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        failure_reason: Optional[str] = None,
        recipient_name: Optional[str] = None,
        notes: Optional[str] = None,
        override_geofence: bool = False,
    ) -> Dict[str, Any]:
        """Record final delivery confirmation (POD + completed journey) or failed delivery attempt."""
        now = datetime.now(timezone.utc)
        dest_lat = float(parcel.dest_latitude or 13.0827)
        dest_lng = float(parcel.dest_longitude or 80.2707)
        lat = latitude if latitude is not None else dest_lat
        lng = longitude if longitude is not None else dest_lng

        dist_m = round(haversine_km(lat, lng, dest_lat, dest_lng) * 1000.0, 1)
        if delivered and not override_geofence and actor_user.role == UserRole.DELIVERY_AGENT and dist_m > 120.0:
            raise HTTPException(
                status_code=409,
                detail=f"Last-mile delivery blocked: agent is {dist_m:.1f}m from receiver drop pin (max 120m geofence).",
            )

        prior_attempts = db.query(DeliveryAttempt).filter(DeliveryAttempt.parcel_id == parcel.id).count()
        active_da = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.assignment_type == AssignmentType.LAST_MILE,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .first()
        )
        agent_id = active_da.employee_id if active_da else actor_user.id
        veh_id = active_da.vehicle_id if active_da else None
        org_id = parcel.dest_branch.organization_id if parcel.dest_branch else (actor_user.organization_id or 1)

        attempt = DeliveryAttempt(
            organization_id=org_id,
            parcel_id=parcel.id,
            agent_id=agent_id,
            vehicle_id=veh_id,
            attempt_number=prior_attempts + 1,
            status="DELIVERED" if delivered else "FAILED",
            failure_reason=None if delivered else (failure_reason or "Customer unavailable"),
            latitude=lat,
            longitude=lng,
            notes=notes,
        )
        db.add(attempt)

        if delivered:
            db.add(
                GeofenceEvent(
                    organization_id=org_id,
                    parcel_id=parcel.id,
                    agent_id=agent_id,
                    event_type="DELIVERED_AT_RECEIVER",
                    latitude=lat,
                    longitude=lng,
                    distance_to_target_m=dist_m,
                    geofence_radius_m=120.0,
                )
            )
            CustodyService.process_scan(
                db=db,
                current_user=actor_user,
                req=CustodyScanRequest(
                    tracking_number=parcel.tracking_number,
                    scan_type=ScanType.DELIVERY_CONFIRMATION,
                    branch_id=parcel.dest_branch_id,
                    vehicle_id=veh_id,
                    evidence_reference=recipient_name or parcel.receiver_name,
                    latitude=lat,
                    longitude=lng,
                    notes=notes or f"Delivered safely to {recipient_name or parcel.receiver_name}.",
                ),
            )
            if active_da:
                active_da.status = AssignmentStatus.COMPLETED
                active_da.completed_at = now
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
            if journey:
                for leg in journey.legs:
                    if leg.status != "COMPLETED":
                        leg.status = "COMPLETED"
                        leg.completed_at = now
                journey.journey_status = "COMPLETED"
        else:
            ShipmentStateMachine.transition(
                db=db,
                parcel=parcel,
                to_status=ParcelStatus.DELIVERY_FAILED,
                actor=actor_user,
                source="LAST_MILE_AGENT",
                branch_id=parcel.dest_branch_id,
                location_name=f"{parcel.receiver_city} Doorstep",
                latitude=lat,
                longitude=lng,
                remarks=f"Attempt #{attempt.attempt_number} failed: {attempt.failure_reason}",
            )

        # Free agent active workload slot cleanly
        presence = db.query(AgentPresence).filter(AgentPresence.user_id == agent_id).first()
        if presence:
            presence.active_task_count = max(0, int(presence.active_task_count or 0) - 1)
            presence.is_available = presence.is_online and (presence.active_task_count < presence.max_concurrent_tasks)

        db.commit()
        db.refresh(parcel)
        return {
            "attempt_number": attempt.attempt_number,
            "attempt_status": attempt.status,
            "parcel_status": parcel.delivery_status.value,
            "distance_to_receiver_m": dist_m,
        }

    @classmethod
    def serialize_journey(
        cls,
        db: Session,
        parcel: Parcel,
        viewer: Optional[User] = None,
        is_public: bool = False,
    ) -> Dict[str, Any]:
        """Serialize end-to-end journey legs, customer-safe summary, and alternatives."""
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if not journey:
            journey = cls.create_journey_for_parcel(db, parcel)

        pr = db.query(PickupRequest).filter(PickupRequest.parcel_id == parcel.id).first()
        attempts = (
            db.query(DeliveryAttempt)
            .filter(DeliveryAttempt.parcel_id == parcel.id)
            .order_by(DeliveryAttempt.attempt_number.asc())
            .all()
        )
        geofences = (
            db.query(GeofenceEvent)
            .filter(GeofenceEvent.parcel_id == parcel.id)
            .order_by(GeofenceEvent.created_at.asc())
            .all()
        )

        is_staff = bool(
            viewer
            and viewer.role
            in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER, UserRole.DELIVERY_AGENT}
            and not is_public
        )

        legs_out: List[Dict[str, Any]] = []
        for leg in journey.legs:
            alts = json.loads(leg.alternatives_json) if leg.alternatives_json else []
            # For public/customer view, hide raw step internals to keep payload clean while keeping selected route polyline & ETA
            if not is_staff and alts:
                alts = [
                    {
                        "alternative_id": a.get("alternative_id"),
                        "label": a.get("label"),
                        "is_selected": a.get("is_selected"),
                        "stroke_color": a.get("stroke_color"),
                        "distance_km": a.get("distance_km"),
                        "duration_min": a.get("duration_min"),
                        "geometry": a.get("geometry") if a.get("is_selected") else [],
                    }
                    for a in alts
                ]
            legs_out.append(
                {
                    "id": leg.id,
                    "sequence_order": leg.sequence_order,
                    "leg_type": leg.leg_type,
                    "source_label": leg.source_label,
                    "source_lat": leg.source_lat,
                    "source_lng": leg.source_lng,
                    "dest_label": leg.dest_label,
                    "dest_lat": leg.dest_lat,
                    "dest_lng": leg.dest_lng,
                    "selected_alternative_id": leg.selected_alternative_id,
                    "estimated_distance_km": leg.estimated_distance_km,
                    "estimated_duration_min": leg.estimated_duration_min,
                    "actual_distance_km": leg.actual_distance_km,
                    "actual_duration_min": leg.actual_duration_min,
                    "status": leg.status,
                    "started_at": leg.started_at.isoformat() if leg.started_at else None,
                    "completed_at": leg.completed_at.isoformat() if leg.completed_at else None,
                    "assigned_agent_name": (leg.assigned_agent.full_name if (is_staff and leg.assigned_agent) else None),
                    "alternatives": alts,
                }
            )

        from app.models.organization import Organization
        from app.models.ecosystem import InterCompanyTransfer

        booking_org = (
            db.query(Organization).filter(Organization.id == parcel.booking_organization_id).first()
            if parcel.booking_organization_id
            else (parcel.origin_branch.organization if parcel.origin_branch else None)
        )
        owner_org = (
            db.query(Organization).filter(Organization.id == parcel.current_owner_organization_id).first()
            if parcel.current_owner_organization_id
            else booking_org
        )
        transfers = (
            db.query(InterCompanyTransfer)
            .filter(InterCompanyTransfer.parcel_id == parcel.id)
            .order_by(InterCompanyTransfer.created_at.asc())
            .all()
        )

        return {
            "journey_id": journey.id,
            "tracking_number": parcel.tracking_number,
            "parcel_id": parcel.id,
            "booking_company_name": booking_org.name if booking_org else None,
            "current_owner_company_name": owner_org.name if owner_org else None,
            "inter_company_transfers": [
                {
                    "transfer_code": t.transfer_code,
                    "status": t.status,
                    "source_org_name": t.source_org.name if t.source_org else None,
                    "partner_org_name": t.partner_org.name if t.partner_org else None,
                    "handover_qr_verified": t.handover_qr_verified,
                }
                for t in transfers
            ],
            "parcel_status": parcel.delivery_status.value,
            "customer_status_label": CUSTOMER_STATUS_LABELS.get(parcel.delivery_status, parcel.delivery_status.value),
            "journey_status": journey.journey_status,
            "bypass_hub": journey.bypass_hub,
            "current_leg_sequence": journey.current_leg_sequence,
            "origin_branch_id": journey.origin_branch_id,
            "origin_hub_id": journey.origin_hub_id,
            "dest_hub_id": journey.dest_hub_id,
            "dest_branch_id": journey.dest_branch_id,
            "pickup_request": {
                "id": pr.id,
                "status": pr.status,
                "selected_branch_id": pr.selected_branch_id,
                "branch_selection_reason": pr.branch_selection_reason,
                "current_search_radius_km": pr.current_search_radius_km,
                "attempt_count": pr.attempt_count,
                "escalated_reason": pr.escalated_reason,
            }
            if pr
            else None,
            "legs": legs_out,
            "delivery_attempts": [
                {
                    "attempt_number": a.attempt_number,
                    "status": a.status,
                    "failure_reason": a.failure_reason,
                    "attempted_at": a.attempted_at.isoformat() if a.attempted_at else None,
                }
                for a in attempts
            ],
            "geofence_events": [
                {
                    "event_type": g.event_type,
                    "distance_to_target_m": g.distance_to_target_m,
                    "geofence_radius_m": g.geofence_radius_m,
                    "created_at": g.created_at.isoformat() if g.created_at else None,
                }
                for g in geofences
            ]
            if is_staff
            else [],
        }
