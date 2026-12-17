"""Unified Role-Based Agent Operations Service: Delivery Agents, Transport Drivers, Branch/Org/Platform Controls, Live Map & Analytics."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.assignment import DeliveryAssignment
from app.models.audit_log import AuditLog
from app.models.auto_dispatch import DispatchOffer, DispatchRequest
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence, HubInventory, ShipmentJourney, ShipmentLeg
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    ManifestStatus,
    OperatingStatus,
    ParcelStatus,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import CustodyHandover, OperationalException
from app.models.linehaul import DispatchBatch, LinehaulManifest, LinehaulManifestItem, VehicleCapacityReservation
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.reliability import PlatformBackgroundJob, WorkerHeartbeat
from app.models.route import DeliveryRoute, RouteStop
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.assignment import AssignmentCreate
from app.services.assignment_service import AssignmentService, _lock_row
from app.services.audit_service import record_audit_log
from app.services.gpfd.dispatch_service import ACTIVE_DISPATCH_STATUSES, DispatchService
from app.services.gpfd.presence_service import AgentPresenceService, ensure_utc
from app.services.lifecycle_service import LifecycleService
from app.services.notification_service import NotificationService
from app.services.routing.engine import RoutingEngine

ACTIVE_CUSTODY_TRANSIT_STATUSES = {
    ParcelStatus.PICKED_UP,
    ParcelStatus.OUT_FOR_DELIVERY,
    ParcelStatus.IN_TRANSIT,
    ParcelStatus.RETURN_IN_TRANSIT,
}


def compute_gps_freshness(last_gps_at: Optional[datetime], now: Optional[datetime] = None) -> Dict[str, Any]:
    """Classify GPS freshness objectively without misrepresenting stale/missing positions as live."""
    ref = now or datetime.now(timezone.utc)
    dt = ensure_utc(last_gps_at)
    if dt is None:
        return {"status": "UNAVAILABLE", "age_seconds": None, "label": "GPS Unavailable"}
    age_s = max(0, int((ref - dt).total_seconds()))
    if age_s <= 60:
        return {"status": "LIVE", "age_seconds": age_s, "label": f"Live ({age_s}s ago)"}
    if age_s <= 300:
        return {"status": "RECENT", "age_seconds": age_s, "label": f"Recent ({age_s // 60}m ago)"}
    return {"status": "STALE", "age_seconds": age_s, "label": f"Stale ({age_s // 60}m ago)"}


def classify_assignment_bucket(assign: DeliveryAssignment, parcel: Optional[Parcel]) -> str:
    """Map authoritative AssignmentStatus + ParcelStatus to consistent operational buckets."""
    if assign.status == AssignmentStatus.COMPLETED:
        return "completed"
    if assign.status == AssignmentStatus.FAILED:
        return "failed"
    if assign.status == AssignmentStatus.CANCELLED:
        return "cancelled"

    stage = (assign.workflow_stage or "").upper()
    p_status = parcel.delivery_status if parcel else None
    if assign.assignment_type == AssignmentType.PICKUP:
        if p_status == ParcelStatus.PICKED_UP or stage in {"READY_FOR_TRANSPORT", "TRANSPORT_TO_BRANCH", "ARRIVED_AT_BRANCH"}:
            return "returning_to_origin_hub" if stage in {"TRANSPORT_TO_BRANCH", "ARRIVED_AT_BRANCH"} else "picked_up"
        if stage in {"HANDOVER_PENDING", "AWAITING_HUB_HANDOVER"}:
            return "awaiting_hub_handover"
        if stage in {"NAVIGATING_TO_PICKUP", "ARRIVED_AT_PICKUP", "PICKUP_VERIFIED"}:
            return "pickup_in_progress"
        if assign.accepted_at or stage == "ACCEPTED":
            return "accepted"
        return "pending_acceptance"

    if assign.assignment_type == AssignmentType.LAST_MILE:
        if p_status == ParcelStatus.OUT_FOR_DELIVERY or stage in {"OUT_FOR_DELIVERY", "ARRIVED_AT_RECEIVER", "DELIVERY_VERIFIED"}:
            return "out_for_delivery"
        if assign.accepted_at or stage == "ACCEPTED":
            return "delivery_assigned"
        return "pending_acceptance"

    # TRANSFER / linehaul
    if p_status == ParcelStatus.IN_TRANSIT:
        return "out_for_delivery" if False else "accepted"
    return "accepted" if assign.accepted_at else "pending_acceptance"


def _default_vehicle_vol(vtype: VehicleType) -> float:
    return {
        VehicleType.BIKE: 0.15,
        VehicleType.MOTORCYCLE: 0.18,
        VehicleType.SCOOTER: 0.2,
        VehicleType.THREE_WHEELER: 1.5,
        VehicleType.VAN: 4.5,
        VehicleType.LIGHT_COMMERCIAL: 6.5,
        VehicleType.MINI_TRUCK: 9.0,
        VehicleType.MEDIUM_TRUCK: 16.0,
        VehicleType.TRUCK: 24.0,
        VehicleType.HEAVY_TRUCK: 36.0,
        VehicleType.CONTAINER_TRUCK: 48.0,
    }.get(vtype, 2.0)


def compute_agent_performance_metrics(
    db: Session,
    agent_id: int,
    since_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compute exact denominator-accurate agent operational metrics from real assignment/offer/route history."""
    q_assign = db.query(DeliveryAssignment).filter(DeliveryAssignment.employee_id == agent_id)
    q_offers = db.query(DispatchOffer).filter(DispatchOffer.agent_user_id == agent_id)
    q_routes = db.query(DeliveryRoute).filter(DeliveryRoute.driver_id == agent_id)
    if since_dt is not None:
        q_assign = q_assign.filter(DeliveryAssignment.assigned_at >= since_dt)
        q_offers = q_offers.filter(DispatchOffer.offered_at >= since_dt)
        q_routes = q_routes.filter(DeliveryRoute.created_at >= since_dt)

    assigns = q_assign.all()
    offers = q_offers.all()
    routes = q_routes.all()

    total_assign = len(assigns)
    accepted_assigns = [a for a in assigns if a.accepted_at is not None]
    pickups = [a for a in assigns if a.assignment_type == AssignmentType.PICKUP]
    deliveries = [a for a in assigns if a.assignment_type == AssignmentType.LAST_MILE]

    # Do NOT count cancelled or incomplete assignments as completed!
    completed_pickups = [a for a in pickups if a.status == AssignmentStatus.COMPLETED]
    failed_pickups = [a for a in pickups if a.status == AssignmentStatus.FAILED]
    completed_deliveries = [a for a in deliveries if a.status == AssignmentStatus.COMPLETED]
    failed_deliveries = [a for a in deliveries if a.status == AssignmentStatus.FAILED]
    cancelled_count = sum(1 for a in assigns if a.status == AssignmentStatus.CANCELLED)

    # Offer stats
    accepted_offers = sum(1 for o in offers if o.offer_status in {"SELECTED", "ACCEPTED_PENDING_CONFIRMATION"})
    rejected_offers = sum(1 for o in offers if o.offer_status == "DECLINED")
    expired_offers = sum(1 for o in offers if o.offer_status == "EXPIRED")

    # On-time SLA checks against Parcel pickup_window_end / expected_delivery_date when recorded
    pickup_sla_den = 0
    pickup_sla_hit = 0
    pickup_durations_min: List[float] = []
    for a in completed_pickups:
        if a.assigned_at and a.picked_up_at:
            dur = (ensure_utc(a.picked_up_at) - ensure_utc(a.assigned_at)).total_seconds() / 60.0
            if dur >= 0:
                pickup_durations_min.append(dur)
        if a.parcel and a.parcel.pickup_window_end and a.picked_up_at:
            pickup_sla_den += 1
            if ensure_utc(a.picked_up_at) <= ensure_utc(a.parcel.pickup_window_end):
                pickup_sla_hit += 1

    deliv_sla_den = 0
    deliv_sla_hit = 0
    deliv_durations_min: List[float] = []
    for a in completed_deliveries:
        end_ts = a.completed_at
        start_ts = a.transport_started_at or a.assigned_at
        if start_ts and end_ts:
            dur = (ensure_utc(end_ts) - ensure_utc(start_ts)).total_seconds() / 60.0
            if dur >= 0:
                deliv_durations_min.append(dur)
        if a.parcel and a.parcel.expected_delivery_date and end_ts:
            deliv_sla_den += 1
            if ensure_utc(end_ts) <= ensure_utc(a.parcel.expected_delivery_date):
                deliv_sla_hit += 1

    accept_times_sec = [
        (ensure_utc(a.accepted_at) - ensure_utc(a.assigned_at)).total_seconds()
        for a in accepted_assigns
        if a.accepted_at and a.assigned_at and (ensure_utc(a.accepted_at) >= ensure_utc(a.assigned_at))
    ]

    actual_dist_km = round(sum(float(r.actual_distance_km or 0.0) for r in routes if r.actual_distance_km is not None), 2)
    route_dist_samples = sum(1 for r in routes if r.actual_distance_km is not None)

    return {
        "total_assignments": total_assign,
        "accepted_assignments": len(accepted_assigns),
        "rejected_offers": rejected_offers,
        "expired_offers": expired_offers,
        "accepted_offers": accepted_offers,
        "completed_pickups": len(completed_pickups),
        "completed_deliveries": len(completed_deliveries),
        "failed_pickups": len(failed_pickups),
        "failed_deliveries": len(failed_deliveries),
        "cancelled_assignments": cancelled_count,
        "on_time_pickup_rate": round((pickup_sla_hit / pickup_sla_den) * 100.0, 1) if pickup_sla_den > 0 else None,
        "on_time_delivery_rate": round((deliv_sla_hit / deliv_sla_den) * 100.0, 1) if deliv_sla_den > 0 else None,
        "avg_acceptance_seconds": round(sum(accept_times_sec) / len(accept_times_sec), 1) if accept_times_sec else None,
        "avg_pickup_completion_min": round(sum(pickup_durations_min) / len(pickup_durations_min), 1) if pickup_durations_min else None,
        "avg_delivery_completion_min": round(sum(deliv_durations_min) / len(deliv_durations_min), 1) if deliv_durations_min else None,
        "actual_distance_travelled_km": actual_dist_km if route_dist_samples > 0 else None,
    }


class AgentOperationsService:
    """Provides role-specific operational workspaces, monitoring tables, live maps, and guarded overrides."""

    @staticmethod
    def _enforce_scope(current_user: User, scoped_org_id: Optional[int], branch_id: Optional[int]) -> Tuple[Optional[int], Optional[int]]:
        if current_user.role == UserRole.BRANCH_MANAGER:
            if not current_user.organization_id:
                raise HTTPException(status_code=403, detail="Branch manager lacks organization scope")
            eff_branch = current_user.branch_id if current_user.branch_id else branch_id
            if branch_id and current_user.branch_id and int(branch_id) != int(current_user.branch_id):
                raise HTTPException(status_code=403, detail="Branch managers can only monitor their assigned branch")
            return current_user.organization_id, eff_branch
        if current_user.role == UserRole.ORG_ADMIN:
            if not current_user.organization_id:
                raise HTTPException(status_code=403, detail="Organization admin lacks organization scope")
            if scoped_org_id and int(scoped_org_id) != int(current_user.organization_id):
                raise HTTPException(status_code=403, detail="Cross-organization access denied")
            return current_user.organization_id, branch_id
        if current_user.role == UserRole.SUPER_ADMIN:
            return scoped_org_id, branch_id
        # Delivery agents remain strictly own-user scoped
        return current_user.organization_id, current_user.branch_id

    @classmethod
    def _build_vehicle_capacity_map(cls, db: Session, vehicle_ids: List[int]) -> Dict[int, Dict[str, Any]]:
        if not vehicle_ids:
            return {}
        vehicles = db.query(Vehicle).filter(Vehicle.id.in_(vehicle_ids)).all()
        active_assigns = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.vehicle_id.in_(vehicle_ids),
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .all()
        )
        load_by_veh: Dict[int, Tuple[float, float]] = {}
        for a in active_assigns:
            if not a.vehicle_id or not a.parcel:
                continue
            w, vol = load_by_veh.get(a.vehicle_id, (0.0, 0.0))
            p = a.parcel
            p_vol = max(0.002, (float(p.length_cm or 10) * float(p.width_cm or 10) * float(p.height_cm or 10)) / 1_000_000.0)
            load_by_veh[a.vehicle_id] = (w + float(p.weight_kg or 0.0), vol + p_vol)

        resv_rows = (
            db.query(VehicleCapacityReservation)
            .filter(
                VehicleCapacityReservation.vehicle_id.in_(vehicle_ids),
                VehicleCapacityReservation.status.in_(["ACTIVE", "IN_TRANSIT"]),
            )
            .all()
        )
        for r in resv_rows:
            w, vol = load_by_veh.get(r.vehicle_id, (0.0, 0.0))
            load_by_veh[r.vehicle_id] = (
                max(w, float(r.reserved_weight_kg or 0.0)),
                max(vol, float(r.reserved_volume_cbm or 0.0)),
            )

        out: Dict[int, Dict[str, Any]] = {}
        for v in vehicles:
            max_w = float(v.max_weight_kg or 0.0)
            max_vol = float(v.max_volume_cbm or _default_vehicle_vol(v.vehicle_type))
            used_w, used_vol = load_by_veh.get(v.id, (float(v.current_load_kg or 0.0), 0.0))
            out[v.id] = {
                "vehicle_id": v.id,
                "vehicle_number": v.vehicle_number,
                "vehicle_type": v.vehicle_type.value,
                "status": v.status.value,
                "max_weight_kg": round(max_w, 2),
                "used_weight_kg": round(used_w, 2),
                "remaining_weight_kg": round(max(0.0, max_w - used_w), 2),
                "max_volume_cbm": round(max_vol, 3),
                "used_volume_cbm": round(used_vol, 3),
                "remaining_volume_cbm": round(max(0.0, max_vol - used_vol), 3),
                "utilization_pct": round(min(100.0, (used_w / max(1.0, max_w)) * 100.0), 1),
            }
        return out

    @classmethod
    def get_delivery_agent_workspace(
        cls,
        db: Session,
        current_user: User,
        *,
        search: Optional[str] = None,
        status_bucket: Optional[str] = None,
        assignment_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Real-time field & transport driver operations view computed from authoritative DB records."""
        now = datetime.now(timezone.utc)
        presence = db.query(AgentPresence).filter(AgentPresence.user_id == current_user.id).first()
        branch = db.query(Branch).filter(Branch.id == (presence.branch_id if presence and presence.branch_id else current_user.branch_id)).first()
        veh_id = (
            presence.vehicle_id
            if presence and presence.vehicle_id
            else (
                db.query(Vehicle.id)
                .filter(Vehicle.assigned_employee_id == current_user.id, Vehicle.is_active == True)
                .scalar()
            )
        )
        veh_cap = cls._build_vehicle_capacity_map(db, [veh_id] if veh_id else []).get(veh_id) if veh_id else None

        # Active & historical assignments for this agent
        assigns = (
            db.query(DeliveryAssignment)
            .filter(DeliveryAssignment.employee_id == current_user.id)
            .order_by(DeliveryAssignment.assigned_at.desc())
            .limit(120)
            .all()
        )
        custody_parcels = (
            db.query(Parcel)
            .filter(
                Parcel.current_custodian_id == current_user.id,
                Parcel.delivery_status.notin_([ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER]),
            )
            .all()
        )
        routes = (
            db.query(DeliveryRoute)
            .filter(DeliveryRoute.driver_id == current_user.id)
            .order_by(DeliveryRoute.created_at.desc())
            .limit(10)
            .all()
        )
        active_route = next((r for r in routes if r.status.value in {"IN_PROGRESS", "DISPATCHED", "PLANNED"}), None)

        bucket_counts: Dict[str, int] = {}
        serialized_assigns: List[Dict[str, Any]] = []
        clean_q = (search or "").strip().lower()
        for a in assigns:
            p = a.parcel
            bucket = classify_assignment_bucket(a, p)
            bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1
            if status_bucket and bucket != status_bucket:
                continue
            if assignment_type and a.assignment_type.value != assignment_type.upper():
                continue
            if clean_q:
                hay = f"{p.tracking_number if p else ''} {p.sender_city if p else ''} {p.receiver_city if p else ''} {a.workflow_stage or ''}".lower()
                if clean_q not in hay:
                    continue
            serialized_assigns.append(
                {
                    "id": a.id,
                    "parcel_id": a.parcel_id,
                    "tracking_number": p.tracking_number if p else None,
                    "assignment_type": a.assignment_type.value,
                    "assignment_source": a.assignment_source,
                    "status": a.status.value,
                    "workflow_stage": a.workflow_stage,
                    "bucket": bucket,
                    "service_type": p.service_type.value if p and p.service_type else None,
                    "weight_kg": float(p.weight_kg or 0.0) if p else None,
                    "pickup_city": p.sender_city if p else None,
                    "delivery_city": p.receiver_city if p else None,
                    "parcel_status": p.delivery_status.value if p else None,
                    "accepted_at": ensure_utc(a.accepted_at).isoformat() if a.accepted_at else None,
                    "assigned_at": ensure_utc(a.assigned_at).isoformat() if a.assigned_at else None,
                    "completed_at": ensure_utc(a.completed_at).isoformat() if a.completed_at else None,
                }
            )

        # Incoming live dispatch offers (PENDING / ACCEPTED_PENDING_CONFIRMATION)
        offers_raw = (
            db.query(DispatchOffer)
            .filter(
                DispatchOffer.agent_user_id == current_user.id,
                DispatchOffer.offer_status.in_(["PENDING", "ACCEPTED_PENDING_CONFIRMATION", "SELECTED"]),
            )
            .order_by(DispatchOffer.offered_at.desc())
            .limit(15)
            .all()
        )
        offers = [DispatchService.serialize_offer_for_agent(db, o, now_utc=now) for o in offers_raw]

        # Active Linehaul / Transport Driver trips (Manifests + Linked Batches)
        driver_manifests = (
            db.query(LinehaulManifest)
            .filter(
                LinehaulManifest.driver_id == current_user.id,
                LinehaulManifest.status.in_([ManifestStatus.DRAFT, ManifestStatus.SEALED, ManifestStatus.IN_TRANSIT, ManifestStatus.ARRIVED]),
            )
            .order_by(LinehaulManifest.created_at.desc())
            .limit(10)
            .all()
        )
        transport_trips: List[Dict[str, Any]] = []
        for m in driver_manifests:
            batch = db.query(DispatchBatch).filter(DispatchBatch.manifest_id == m.id).first()
            loaded_cnt = sum(1 for mi in m.items if mi.loaded_verified)
            onboard_items = [mi for mi in m.items if mi.is_active]
            stops_meta: List[int] = []
            if m.notes:
                try:
                    parsed = json.loads(m.notes)
                    if isinstance(parsed, dict) and isinstance(parsed.get("stops"), list):
                        stops_meta = [int(s) for s in parsed["stops"]]
                except Exception:
                    stops_meta = []
            if not stops_meta and m.dest_branch_id:
                stops_meta = [int(m.dest_branch_id)]

            stop_branches = {b.id: b for b in db.query(Branch).filter(Branch.id.in_(stops_meta)).all()} if stops_meta else {}
            m_veh = cls._build_vehicle_capacity_map(db, [m.vehicle_id]).get(m.vehicle_id) if m.vehicle_id else None
            transport_trips.append(
                {
                    "manifest_id": m.id,
                    "manifest_number": m.manifest_number,
                    "batch_id": batch.id if batch else None,
                    "batch_code": batch.batch_code if batch else None,
                    "status": m.status.value,
                    "origin_hub": {
                        "id": m.origin_branch_id,
                        "name": m.origin_branch.branch_name if m.origin_branch else None,
                        "code": m.origin_branch.branch_code if m.origin_branch else None,
                    },
                    "stops": [
                        {
                            "hub_id": sid,
                            "hub_name": stop_branches[sid].branch_name if sid in stop_branches else f"Hub #{sid}",
                            "hub_code": stop_branches[sid].branch_code if sid in stop_branches else None,
                            "scheduled_unload_count": sum(
                                1
                                for mi in onboard_items
                                if mi.parcel and (mi.parcel.dest_branch_id == sid or (batch and batch.next_hub_id == sid))
                            ),
                        }
                        for sid in stops_meta
                    ],
                    "vehicle": m_veh,
                    "expected_parcel_count": m.expected_parcel_count,
                    "loaded_parcel_count": loaded_cnt,
                    "onboard_parcel_count": len(onboard_items),
                    "total_weight_kg": round(float(m.total_weight_kg or 0.0), 2),
                    "total_volume_cbm": round(float(batch.total_volume_cbm or 0.0), 3) if batch else None,
                    "planned_departure_at": ensure_utc(m.planned_departure_at).isoformat() if m.planned_departure_at else None,
                    "actual_departure_at": ensure_utc(m.dispatched_at).isoformat() if m.dispatched_at else None,
                    "arrived_at": ensure_utc(m.arrived_at).isoformat() if m.arrived_at else None,
                }
            )

        perf = compute_agent_performance_metrics(db, current_user.id)
        gps_freshness = compute_gps_freshness(presence.last_gps_at if presence else None, now)

        active_stops = sorted(active_route.stops, key=lambda s: s.sequence_order) if active_route else []
        completed_stops = sum(1 for s in active_stops if s.status.value == "COMPLETED")
        pending_stops = sum(1 for s in active_stops if s.status.value in {"PENDING", "EN_ROUTE", "ARRIVED"})

        active_assigns_open = [a for a in assigns if a.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}]
        return {
            "role_view": "TRANSPORT_DRIVER" if (transport_trips or (current_user.designation and "driver" in current_user.designation.lower())) else "FIELD_AGENT",
            "synced_at": now.isoformat(),
            "profile": {
                "user_id": current_user.id,
                "full_name": current_user.full_name,
                "employee_code": current_user.employee_code or f"EMP-{current_user.id}",
                "role": current_user.role.value,
                "designation": current_user.designation,
                "branch_id": branch.id if branch else None,
                "branch_name": branch.branch_name if branch else None,
                "branch_code": branch.branch_code if branch else None,
                "duty_status": bool(presence.shift_active) if presence else True,
                "is_online": bool(presence.is_online) if presence else False,
                "availability_state": presence.availability_state if presence else "OFFLINE",
                "gps_available": gps_freshness["status"] in {"LIVE", "RECENT"},
                "gps_freshness": gps_freshness,
                "last_location_update": gps_freshness,
                "latitude": presence.current_latitude if presence else None,
                "longitude": presence.current_longitude if presence else None,
            },
            "vehicle": veh_cap,
            "kpis": {
                "current_workload": len(active_assigns_open),
                "max_concurrent_tasks": int(presence.max_concurrent_tasks or 5) if presence else 5,
                "pending_assignments": sum(1 for a in active_assigns_open if not a.accepted_at),
                "completed_pickups": perf["completed_pickups"],
                "completed_deliveries": perf["completed_deliveries"],
                "failed_assignments": perf["failed_pickups"] + perf["failed_deliveries"],
                "active_custody_parcels": len(custody_parcels),
                "active_route_progress": {
                    "route_id": active_route.id if active_route else None,
                    "route_code": active_route.route_code if active_route else None,
                    "total_stops": len(active_stops),
                    "completed_stops": completed_stops,
                    "pending_stops": pending_stops,
                    "total_distance_km": active_route.total_distance_km if active_route else None,
                },
            },
            "custody_parcels": [
                {
                    "parcel_id": p.id,
                    "tracking_number": p.tracking_number,
                    "delivery_status": p.delivery_status.value,
                    "weight_kg": p.weight_kg,
                    "receiver_city": p.receiver_city,
                }
                for p in custody_parcels
            ],
            "offers": offers,
            "assignments": serialized_assigns,
            "assignment_bucket_counts": bucket_counts,
            "transport_trips": transport_trips,
            "performance": perf,
        }

    @classmethod
    def get_supervisor_operations_overview(
        cls,
        db: Session,
        current_user: User,
        *,
        scoped_org_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        district: Optional[str] = None,
        role_filter: Optional[str] = None,
        availability_filter: Optional[str] = None,
        status_filter: Optional[str] = None,
        vehicle_id: Optional[int] = None,
        search: Optional[str] = None,
        sort_by: str = "workload",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        """Supervisor operational control center (Branch Manager / Org Admin / Super Admin) with strict scoping."""
        if current_user.role not in {UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN}:
            raise HTTPException(status_code=403, detail="Supervisor authorization required")

        now = datetime.now(timezone.utc)
        eff_org_id, eff_branch_id = cls._enforce_scope(current_user, scoped_org_id, branch_id)

        agent_q = db.query(User).filter(User.role == UserRole.DELIVERY_AGENT, User.is_active == True)
        branch_q = db.query(Branch).filter(Branch.is_active == True)
        parcel_q = db.query(Parcel)
        assign_q = db.query(DeliveryAssignment)
        manifest_q = db.query(LinehaulManifest).filter(
            LinehaulManifest.status.in_([ManifestStatus.DRAFT, ManifestStatus.SEALED, ManifestStatus.IN_TRANSIT, ManifestStatus.ARRIVED])
        )
        req_q = db.query(DispatchRequest)
        veh_q = db.query(Vehicle).filter(Vehicle.is_active == True)

        if eff_org_id is not None:
            agent_q = agent_q.filter(User.organization_id == eff_org_id)
            branch_q = branch_q.filter(Branch.organization_id == eff_org_id)
            parcel_q = parcel_q.filter(Parcel.current_owner_organization_id == eff_org_id)
            assign_q = assign_q.join(Parcel, Parcel.id == DeliveryAssignment.parcel_id).filter(Parcel.current_owner_organization_id == eff_org_id)
            manifest_q = manifest_q.filter(LinehaulManifest.organization_id == eff_org_id)
            req_q = req_q.filter(DispatchRequest.organization_id == eff_org_id)
            veh_q = veh_q.filter(Vehicle.organization_id == eff_org_id)

        if eff_branch_id is not None:
            agent_q = agent_q.filter(User.branch_id == eff_branch_id)
            branch_q = branch_q.filter(Branch.id == eff_branch_id)
            veh_q = veh_q.filter(Vehicle.branch_id == eff_branch_id)
            req_q = req_q.filter(DispatchRequest.origin_branch_id == eff_branch_id)
            parcel_q = parcel_q.filter(
                (Parcel.current_branch_id == eff_branch_id)
                | (Parcel.origin_branch_id == eff_branch_id)
                | (Parcel.dest_branch_id == eff_branch_id)
            )

        if district:
            branch_q = branch_q.filter(func.lower(Branch.district) == district.strip().lower())

        branches = branch_q.all()
        branch_map = {b.id: b for b in branches}
        if district:
            b_ids = list(branch_map.keys())
            agent_q = agent_q.filter(User.branch_id.in_(b_ids)) if b_ids else agent_q.filter(User.id == -1)

        agents = agent_q.all()
        agent_ids = [a.id for a in agents]

        presences = {
            p.user_id: p
            for p in (db.query(AgentPresence).filter(AgentPresence.user_id.in_(agent_ids)).all() if agent_ids else [])
        }
        all_vehs = veh_q.all()
        veh_by_emp = {v.assigned_employee_id: v.id for v in all_vehs if v.assigned_employee_id}
        for uid, pres in presences.items():
            if pres.vehicle_id:
                veh_by_emp[uid] = pres.vehicle_id
        veh_caps = cls._build_vehicle_capacity_map(db, list(set(veh_by_emp.values())))

        open_assigns = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.employee_id.in_(agent_ids),
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .all()
            if agent_ids
            else []
        )
        assigns_by_emp: Dict[int, List[DeliveryAssignment]] = {}
        for a in open_assigns:
            assigns_by_emp.setdefault(a.employee_id, []).append(a)

        active_routes_map: Dict[int, DeliveryRoute] = {}
        if agent_ids:
            for r in (
                db.query(DeliveryRoute)
                .filter(DeliveryRoute.driver_id.in_(agent_ids))
                .order_by(DeliveryRoute.created_at.desc())
                .all()
            ):
                if r.driver_id not in active_routes_map and r.status.value in {"IN_PROGRESS", "DISPATCHED", "PLANNED"}:
                    active_routes_map[r.driver_id] = r

        rows: List[Dict[str, Any]] = []
        avail_counts = {"active": 0, "offline": 0, "available": 0, "busy": 0}
        clean_q = (search or "").strip().lower()

        for ag in agents:
            pres = presences.get(ag.id)
            av_state = pres.availability_state if pres else "OFFLINE"
            is_online = bool(pres and pres.is_online)
            if is_online and av_state != "OFFLINE":
                avail_counts["active"] += 1
            else:
                avail_counts["offline"] += 1
            if av_state == "AVAILABLE" and is_online:
                avail_counts["available"] += 1
            elif av_state in {"BUSY", "ON_TRIP"}:
                avail_counts["busy"] += 1

            ag_role_label = "TRANSPORT_DRIVER" if (ag.designation and "driver" in ag.designation.lower()) else "FIELD_AGENT"
            if role_filter and ag_role_label != role_filter.upper():
                continue
            if availability_filter and av_state != availability_filter.upper():
                continue

            v_id = veh_by_emp.get(ag.id)
            if vehicle_id and v_id != vehicle_id:
                continue

            v_info = veh_caps.get(v_id) if v_id else None
            ag_open = assigns_by_emp.get(ag.id, [])
            pend_pickups = sum(1 for a in ag_open if a.assignment_type == AssignmentType.PICKUP)
            pend_delivs = sum(1 for a in ag_open if a.assignment_type == AssignmentType.LAST_MILE)
            ag_branch = branch_map.get(ag.branch_id)
            gps = compute_gps_freshness(pres.last_gps_at if pres else None, now)
            rt = active_routes_map.get(ag.id)

            if clean_q:
                hay = f"{ag.full_name} {ag.employee_code or ''} {ag.email} {v_info['vehicle_number'] if v_info else ''} {ag_branch.branch_name if ag_branch else ''}".lower()
                if clean_q not in hay:
                    continue

            rows.append(
                {
                    "agent_id": ag.id,
                    "employee_code": ag.employee_code or f"EMP-{ag.id}",
                    "full_name": ag.full_name,
                    "agent_role": ag_role_label,
                    "designation": ag.designation,
                    "branch_id": ag.branch_id,
                    "branch_name": ag_branch.branch_name if ag_branch else None,
                    "duty_status": bool(pres.shift_active) if pres else bool(ag.shift_start),
                    "is_online": is_online,
                    "availability_state": av_state,
                    "vehicle_id": v_id,
                    "vehicle_number": v_info["vehicle_number"] if v_info else None,
                    "vehicle_type": v_info["vehicle_type"] if v_info else None,
                    "remaining_weight_kg": v_info["remaining_weight_kg"] if v_info else None,
                    "remaining_volume_cbm": v_info["remaining_volume_cbm"] if v_info else None,
                    "latitude": pres.current_latitude if pres else None,
                    "longitude": pres.current_longitude if pres else None,
                    "gps_freshness": gps,
                    "active_assignment_count": len(ag_open),
                    "pending_pickups": pend_pickups,
                    "pending_deliveries": pend_delivs,
                    "current_route": {
                        "route_id": rt.id,
                        "route_code": rt.route_code,
                        "status": rt.status.value,
                    }
                    if rt
                    else None,
                    "last_activity_at": ensure_utc(ag.last_login_at).isoformat() if ag.last_login_at else None,
                }
            )

        reverse_sort = sort_dir.lower() != "asc"
        if sort_by == "name":
            rows.sort(key=lambda r: r["full_name"].lower(), reverse=reverse_sort)
        elif sort_by == "availability":
            rows.sort(key=lambda r: r["availability_state"], reverse=reverse_sort)
        else:
            rows.sort(key=lambda r: (r["active_assignment_count"], r["pending_pickups"] + r["pending_deliveries"]), reverse=reverse_sort)

        total_agents_filtered = len(rows)
        offset = max(0, (page - 1) * page_size)
        paged_agents = rows[offset : offset + page_size]

        # Operational queue & parcel stage counts
        parcels_scope = parcel_q.all()
        all_assigns_scope = assign_q.all()
        overdue_cutoff = now - timedelta(minutes=30)
        overdue_cnt = sum(
            1
            for a in all_assigns_scope
            if a.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}
            and not a.accepted_at
            and ensure_utc(a.assigned_at)
            and ensure_utc(a.assigned_at) < overdue_cutoff
        )

        metrics = {
            "total_agents": len(agents),
            "active_agents": avail_counts["active"],
            "offline_agents": avail_counts["offline"],
            "available_agents": avail_counts["available"],
            "busy_agents": avail_counts["busy"],
            "total_branches": len(branches),
            "active_hubs": sum(1 for b in branches if b.is_hub and b.operating_status == OperatingStatus.ACTIVE),
            "pending_pickup_requests": sum(1 for p in parcels_scope if p.delivery_status == ParcelStatus.BOOKED),
            "pending_delivery_requests": sum(
                1 for p in parcels_scope if p.delivery_status in {ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.AT_DESTINATION_BRANCH}
            ),
            "active_transportation_trips": manifest_q.count(),
            "awaiting_origin_hub_handover": sum(1 for p in parcels_scope if p.delivery_status == ParcelStatus.PICKED_UP),
            "awaiting_transportation": sum(
                1 for p in parcels_scope if p.delivery_status in {ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.AT_ORIGIN_HUB, ParcelStatus.SORTED}
            ),
            "awaiting_last_mile": sum(
                1 for p in parcels_scope if p.delivery_status in {ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.AT_DESTINATION_BRANCH}
            ),
            "completed_operations": sum(1 for a in all_assigns_scope if a.status == AssignmentStatus.COMPLETED),
            "failed_operations": sum(1 for a in all_assigns_scope if a.status == AssignmentStatus.FAILED),
            "overdue_assignments": overdue_cnt,
            "delayed_consignments": sum(
                1
                for p in parcels_scope
                if p.expected_delivery_date
                and ensure_utc(p.expected_delivery_date) < now
                and p.delivery_status not in {ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER}
            ),
        }

        # Unassigned shipment queue with structured reasons
        recent_reqs = req_q.order_by(DispatchRequest.created_at.desc()).limit(100).all()
        req_by_parcel = {r.parcel_id: r for r in recent_reqs}
        active_assign_parcel_ids = {
            a.parcel_id for a in all_assigns_scope if a.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}
        }
        unassigned_queue: List[Dict[str, Any]] = []
        for p in parcels_scope:
            if p.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_FAILED, ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.AT_DESTINATION_HUB} and p.id not in active_assign_parcel_ids:
                dr = req_by_parcel.get(p.id)
                reason_code = "AWAITING_MANUAL_ASSIGNMENT"
                reason_detail = "Pending dispatcher assignment"
                if dr:
                    if dr.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED":
                        reason_code = dr.failure_reason or "NO_ELIGIBLE_AGENT"
                        reason_detail = dr.decision_summary or dr.failure_reason or "Escalated to manager queue"
                    elif dr.failure_reason:
                        reason_code = dr.failure_reason
                        reason_detail = dr.decision_summary or dr.failure_reason
                unassigned_queue.append(
                    {
                        "parcel_id": p.id,
                        "tracking_number": p.tracking_number,
                        "parcel_status": p.delivery_status.value,
                        "sender_city": p.sender_city,
                        "receiver_city": p.receiver_city,
                        "service_type": p.service_type.value if p.service_type else "STANDARD",
                        "weight_kg": p.weight_kg,
                        "dispatch_request_id": dr.id if dr else None,
                        "dispatch_status": dr.dispatch_status if dr else "MANUAL",
                        "reason_code": reason_code,
                        "reason_detail": reason_detail,
                    }
                )

        # Hub workload distribution & branch comparison (Org/Platform admins + managers)
        hub_workload: List[Dict[str, Any]] = []
        inv_counts = dict(
            db.query(HubInventory.hub_id, func.count(HubInventory.id))
            .filter(HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]))
            .group_by(HubInventory.hub_id)
            .all()
        )
        for b in branches:
            b_parcels = [p for p in parcels_scope if p.current_branch_id == b.id or p.origin_branch_id == b.id]
            hub_workload.append(
                {
                    "branch_id": b.id,
                    "branch_code": b.branch_code,
                    "branch_name": b.branch_name,
                    "is_hub": b.is_hub,
                    "district": b.district,
                    "active_inventory": inv_counts.get(b.id, 0),
                    "active_agents": sum(1 for r in rows if r["branch_id"] == b.id and r["is_online"]),
                    "total_agents": sum(1 for r in rows if r["branch_id"] == b.id),
                    "shipment_count": len(b_parcels),
                    "delivered_count": sum(1 for p in b_parcels if p.delivery_status == ParcelStatus.DELIVERED),
                }
            )

        platform_health = None
        if current_user.role == UserRole.SUPER_ADMIN:
            from app.integrations.firebase_admin import get_firebase_status

            failed_jobs = (
                db.query(PlatformBackgroundJob)
                .filter(PlatformBackgroundJob.status.in_(["FAILED", "DEAD_LETTERED"]))
                .count()
            )
            open_exc = db.query(OperationalException).filter(OperationalException.status == "OPEN").count()
            platform_health = {
                "organizations_count": db.query(Organization).filter(Organization.is_active == True).count(),
                "failed_background_jobs": failed_jobs,
                "open_exceptions": open_exc,
                "firebase": get_firebase_status(),
                "routing": RoutingEngine.get_providers_health(),
            }

        return {
            "role_view": current_user.role.value,
            "synced_at": now.isoformat(),
            "scoped_organization_id": eff_org_id,
            "scoped_branch_id": eff_branch_id,
            "metrics": metrics,
            "agents": paged_agents,
            "pagination": {"page": page, "page_size": page_size, "total": total_agents_filtered},
            "unassigned_queue": unassigned_queue[:50],
            "hub_workload": hub_workload,
            "platform_health": platform_health,
        }

    @classmethod
    def get_agent_detail(cls, db: Session, current_user: User, agent_id: int, scoped_org_id: Optional[int] = None) -> Dict[str, Any]:
        """Full drill-down drawer for a single agent with strict role, branch, and organization isolation."""
        agent = db.query(User).filter(User.id == agent_id).first()
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")

        if current_user.role == UserRole.DELIVERY_AGENT:
            if agent.id != current_user.id:
                raise HTTPException(status_code=403, detail="Agents can inspect only their own operational drawer")
        else:
            eff_org, eff_branch = cls._enforce_scope(current_user, scoped_org_id, None)
            if eff_org is not None and agent.organization_id != eff_org:
                raise HTTPException(status_code=403, detail="Cross-organization access denied")
            if eff_branch is not None and agent.branch_id != eff_branch:
                raise HTTPException(status_code=403, detail="Agent belongs to another branch")

        now = datetime.now(timezone.utc)
        pres = db.query(AgentPresence).filter(AgentPresence.user_id == agent.id).first()
        branch = db.query(Branch).filter(Branch.id == (pres.branch_id if pres and pres.branch_id else agent.branch_id)).first()
        veh_id = pres.vehicle_id if pres and pres.vehicle_id else db.query(Vehicle.id).filter(Vehicle.assigned_employee_id == agent.id, Vehicle.is_active == True).scalar()
        vehicle = cls._build_vehicle_capacity_map(db, [veh_id]).get(veh_id) if veh_id else None

        assigns = (
            db.query(DeliveryAssignment)
            .filter(DeliveryAssignment.employee_id == agent.id)
            .order_by(DeliveryAssignment.assigned_at.desc())
            .limit(40)
            .all()
        )
        custody = (
            db.query(Parcel)
            .filter(
                Parcel.current_custodian_id == agent.id,
                Parcel.delivery_status.notin_([ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER]),
            )
            .all()
        )
        route = (
            db.query(DeliveryRoute)
            .filter(DeliveryRoute.driver_id == agent.id)
            .order_by(DeliveryRoute.created_at.desc())
            .first()
        )
        avail_hist = (
            db.query(AuditLog)
            .filter(
                AuditLog.actor_id == agent.id,
                AuditLog.action.in_(["AGENT_AVAILABILITY_CHANGED", "AGENT_VEHICLE_ISSUE_REPORTED", "DRIVER_TRIP_BREAKDOWN"]),
            )
            .order_by(AuditLog.created_at.desc())
            .limit(20)
            .all()
        )

        return {
            "agent": {
                "id": agent.id,
                "full_name": agent.full_name,
                "employee_code": agent.employee_code or f"EMP-{agent.id}",
                "role": agent.role.value,
                "designation": agent.designation,
                "branch_name": branch.branch_name if branch else None,
                "duty_status": bool(pres.shift_active) if pres else True,
                "availability_state": pres.availability_state if pres else "OFFLINE",
                "is_online": bool(pres.is_online) if pres else False,
                "gps_freshness": compute_gps_freshness(pres.last_gps_at if pres else None, now),
            },
            "vehicle": vehicle,
            "active_assignments": [
                {
                    "id": a.id,
                    "parcel_id": a.parcel_id,
                    "tracking_number": a.parcel.tracking_number if a.parcel else None,
                    "assignment_type": a.assignment_type.value,
                    "status": a.status.value,
                    "workflow_stage": a.workflow_stage,
                    "assigned_at": ensure_utc(a.assigned_at).isoformat() if a.assigned_at else None,
                }
                for a in assigns
                if a.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}
            ],
            "assignment_history": [
                {
                    "id": a.id,
                    "tracking_number": a.parcel.tracking_number if a.parcel else None,
                    "assignment_type": a.assignment_type.value,
                    "status": a.status.value,
                    "assigned_at": ensure_utc(a.assigned_at).isoformat() if a.assigned_at else None,
                    "completed_at": ensure_utc(a.completed_at).isoformat() if a.completed_at else None,
                }
                for a in assigns[:20]
            ],
            "custody_parcels": [
                {
                    "id": p.id,
                    "tracking_number": p.tracking_number,
                    "delivery_status": p.delivery_status.value,
                    "weight_kg": p.weight_kg,
                }
                for p in custody
            ],
            "current_route": {
                "route_id": route.id,
                "route_code": route.route_code,
                "status": route.status.value,
                "total_distance_km": route.total_distance_km,
            }
            if route
            else None,
            "availability_history": [
                {
                    "action": h.action,
                    "details": h.details,
                    "created_at": ensure_utc(h.created_at).isoformat() if h.created_at else None,
                }
                for h in avail_hist
            ],
            "performance": compute_agent_performance_metrics(db, agent.id),
        }

    @classmethod
    def update_agent_duty_and_issues(
        cls,
        db: Session,
        current_user: User,
        *,
        availability_state: Optional[str] = None,
        is_online: Optional[bool] = None,
        shift_active: Optional[bool] = None,
        unavailable_reason: Optional[str] = None,
        vehicle_issue_notes: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Update agent duty/availability cleanly while preserving active parcel custody and
        alerting authorized supervisors whenever active parcels/trips need intervention.
        """
        if current_user.role not in {UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN}:
            raise HTTPException(status_code=403, detail="Unauthorized role for agent availability management")

        updated_pres = AgentPresenceService.update_availability(
            db,
            current_user,
            availability_state=availability_state,
            is_online=is_online,
            shift_active=shift_active,
            latitude=latitude,
            longitude=longitude,
        )

        # Count active custody parcels & open assignments (NEVER auto-cancel or strip custody!)
        active_custody = (
            db.query(Parcel)
            .filter(
                Parcel.current_custodian_id == current_user.id,
                Parcel.delivery_status.notin_([ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER]),
            )
            .all()
        )
        open_assigns = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.employee_id == current_user.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .count()
        )

        supervisor_notified = False
        needs_supervisor = (
            bool(vehicle_issue_notes)
            or (availability_state in {"OFFLINE", "UNAVAILABLE"} and (len(active_custody) > 0 or open_assigns > 0))
            or (shift_active is False and (len(active_custody) > 0 or open_assigns > 0))
        )

        action_name = "AGENT_VEHICLE_ISSUE_REPORTED" if vehicle_issue_notes else "AGENT_AVAILABILITY_CHANGED"
        record_audit_log(
            db,
            action=action_name,
            resource_type="USER",
            resource_id=str(current_user.id),
            actor=current_user,
            organization_id=current_user.organization_id,
            details={
                "availability_state": updated_pres["availability_state"],
                "is_online": updated_pres["is_online"],
                "shift_active": updated_pres["shift_active"],
                "unavailable_reason": unavailable_reason,
                "vehicle_issue_notes": vehicle_issue_notes,
                "custody_preserved_count": len(active_custody),
            },
        )

        if needs_supervisor and current_user.organization_id:
            desc = (
                f"Vehicle issue reported by {current_user.full_name}: {vehicle_issue_notes}"
                if vehicle_issue_notes
                else f"{current_user.full_name} switched to {updated_pres['availability_state']} while holding {len(active_custody)} custody parcel(s) and {open_assigns} active assignment(s). Reason: {unavailable_reason or 'Not specified'}."
            )
            db.add(
                OperationalException(
                    organization_id=current_user.organization_id,
                    branch_id=current_user.branch_id,
                    exception_type="VEHICLE_BREAKDOWN" if vehicle_issue_notes else "AGENT_CUSTODY_INTERVENTION",
                    severity="HIGH" if (vehicle_issue_notes or active_custody) else "MEDIUM",
                    status="OPEN",
                    title=f"Supervisor Intervention Required: {current_user.full_name}",
                    description=desc[:1000],
                    assigned_to_id=None,
                )
            )
            mgrs = (
                db.query(User)
                .filter(
                    User.organization_id == current_user.organization_id,
                    User.is_active == True,
                    User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
                )
                .limit(10)
                .all()
            )
            for m in mgrs:
                NotificationService.send_in_app_to_user(
                    db,
                    m,
                    organization_id=current_user.organization_id,
                    branch_id=current_user.branch_id,
                    category="DISPATCH_ALERT",
                    severity="WARNING",
                    title=f"Agent Alert: {current_user.full_name}",
                    message_body=desc[:300],
                    template_id="AGENT_INTERVENTION_REQUIRED",
                    action_url="/driver",
                )
            supervisor_notified = True

        db.commit()
        return {
            **updated_pres,
            "custody_preserved": True,
            "active_custody_count": len(active_custody),
            "active_assignments_count": open_assigns,
            "supervisor_notified": supervisor_notified,
        }

    @classmethod
    def supervisor_override_assignment(
        cls,
        db: Session,
        current_user: User,
        *,
        action: str,
        parcel_id: int,
        employee_id: Optional[int] = None,
        vehicle_id: Optional[int] = None,
        reason: str,
        reschedule_at: Optional[datetime] = None,
        scoped_org_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Centralized manager/admin override for manual assign, reassign, vehicle swap, cancel, and reschedule.
        Enforces mandatory audit reason and strictly prevents reassigning a parcel already in physical custody.
        """
        if current_user.role not in {UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN}:
            raise HTTPException(status_code=403, detail="Supervisor authorization required")
        if not reason or len(reason.strip()) < 5:
            raise HTTPException(status_code=400, detail="Mandatory audit reason (min 5 characters) is required for overrides")

        parcel = _lock_row(db.query(Parcel).filter(Parcel.id == parcel_id), db).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found")
        eff_org, eff_branch = cls._enforce_scope(current_user, scoped_org_id, None)
        p_org = parcel.current_owner_organization_id or parcel.booking_organization_id
        if eff_org is not None and p_org != eff_org:
            raise HTTPException(status_code=403, detail="Cross-organization parcel override denied")
        if eff_branch is not None and eff_branch not in {parcel.origin_branch_id, parcel.dest_branch_id, parcel.current_branch_id}:
            raise HTTPException(status_code=403, detail="Parcel outside branch manager jurisdiction")

        act = action.strip().upper()
        active_assign = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .first()
        )
        now = datetime.now(timezone.utc)

        if act == "REASSIGN":
            # Physical custody guard!
            if (
                parcel.delivery_status in ACTIVE_CUSTODY_TRANSIT_STATUSES
                and parcel.current_custodian_id is not None
                and active_assign is not None
                and employee_id
                and int(employee_id) != int(parcel.current_custodian_id)
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Parcel is already in physical custody of the current agent; complete a hub/two-party custody transfer before reassigning.",
                )
            if not employee_id:
                raise HTTPException(status_code=400, detail="employee_id is required for reassignment")
            if active_assign:
                active_assign.status = AssignmentStatus.CANCELLED
                active_assign.notes = f"Reassigned by {current_user.full_name}: {reason.strip()}"
                active_assign.completed_at = now
                db.flush()
            a_type = AssignmentType.LAST_MILE if parcel.delivery_status in {ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.OUT_FOR_DELIVERY} else AssignmentType.PICKUP
            new_assign = AssignmentService.create_assignment(
                db,
                current_user,
                AssignmentCreate(
                    parcel_id=parcel.id,
                    employee_id=employee_id,
                    vehicle_id=vehicle_id,
                    assignment_type=a_type,
                    notes=f"Supervisor override ({act}): {reason.strip()}",
                ),
                scoped_org_id=scoped_org_id,
            )
            record_audit_log(
                db,
                action="SUPERVISOR_ASSIGNMENT_REASSIGN",
                resource_type="PARCEL",
                resource_id=str(parcel.id),
                actor=current_user,
                organization_id=p_org,
                details={"new_assignment_id": new_assign.id, "employee_id": employee_id, "reason": reason.strip()},
            )
            db.commit()
            return {"status": "REASSIGNED", "assignment_id": new_assign.id}

        if act == "REASSIGN_VEHICLE":
            if not active_assign or not vehicle_id:
                raise HTTPException(status_code=400, detail="Active assignment and vehicle_id are required")
            veh = db.query(Vehicle).filter(Vehicle.id == vehicle_id, Vehicle.is_active == True).first()
            if not veh or veh.organization_id != p_org:
                raise HTTPException(status_code=404, detail="Target vehicle not found in organization")
            if float(veh.max_weight_kg or 0.0) < float(parcel.weight_kg or 0.0):
                raise HTTPException(status_code=409, detail="Target vehicle weight capacity insufficient for parcel")
            active_assign.vehicle_id = veh.id
            active_assign.notes = f"Vehicle reassigned by {current_user.full_name}: {reason.strip()}"
            record_audit_log(
                db,
                action="SUPERVISOR_VEHICLE_REASSIGN",
                resource_type="PARCEL",
                resource_id=str(parcel.id),
                actor=current_user,
                organization_id=p_org,
                details={"assignment_id": active_assign.id, "vehicle_id": veh.id, "reason": reason.strip()},
            )
            db.commit()
            return {"status": "VEHICLE_REASSIGNED", "assignment_id": active_assign.id, "vehicle_id": veh.id}

        if act == "CANCEL":
            if not active_assign:
                raise HTTPException(status_code=404, detail="No active assignment to cancel")
            if parcel.delivery_status in ACTIVE_CUSTODY_TRANSIT_STATUSES and parcel.current_custodian_id == active_assign.employee_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot cancel assignment while parcel is physically in agent custody; complete return or branch handover first.",
                )
            active_assign.status = AssignmentStatus.CANCELLED
            active_assign.completed_at = now
            active_assign.notes = f"Cancelled by {current_user.full_name}: {reason.strip()}"
            record_audit_log(
                db,
                action="SUPERVISOR_ASSIGNMENT_CANCEL",
                resource_type="PARCEL",
                resource_id=str(parcel.id),
                actor=current_user,
                organization_id=p_org,
                details={"assignment_id": active_assign.id, "reason": reason.strip()},
            )
            db.commit()
            return {"status": "CANCELLED", "assignment_id": active_assign.id}

        if act == "RESCHEDULE":
            if reschedule_at:
                parcel.pickup_window_start = reschedule_at
                parcel.pickup_window_end = reschedule_at + timedelta(hours=2)
            record_audit_log(
                db,
                action="SUPERVISOR_ASSIGNMENT_RESCHEDULE",
                resource_type="PARCEL",
                resource_id=str(parcel.id),
                actor=current_user,
                organization_id=p_org,
                details={"reschedule_at": reschedule_at.isoformat() if reschedule_at else None, "reason": reason.strip()},
            )
            db.commit()
            return {"status": "RESCHEDULED", "parcel_id": parcel.id}

        raise HTTPException(status_code=400, detail=f"Unsupported override action '{action}'")

    @classmethod
    def get_live_operational_map(
        cls,
        db: Session,
        current_user: User,
        *,
        scoped_org_id: Optional[int] = None,
        branch_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Return role-authorized live markers (agents, hubs, pickups, deliveries, routes) with freshness metadata."""
        now = datetime.now(timezone.utc)
        eff_org, eff_branch = cls._enforce_scope(current_user, scoped_org_id, branch_id)

        hubs_q = db.query(Branch).filter(Branch.is_active == True, Branch.latitude.isnot(None), Branch.longitude.isnot(None))
        if eff_org is not None:
            hubs_q = hubs_q.filter(Branch.organization_id == eff_org)
        if eff_branch is not None:
            hubs_q = hubs_q.filter(Branch.id == eff_branch)
        hubs = hubs_q.all()

        pres_q = db.query(AgentPresence).filter(AgentPresence.current_latitude.isnot(None), AgentPresence.current_longitude.isnot(None))
        if current_user.role == UserRole.DELIVERY_AGENT:
            pres_q = pres_q.filter(AgentPresence.user_id == current_user.id)
        else:
            if eff_org is not None:
                pres_q = pres_q.filter(AgentPresence.organization_id == eff_org)
            if eff_branch is not None:
                pres_q = pres_q.filter(AgentPresence.branch_id == eff_branch)
        presences = pres_q.all()

        active_parcels_q = db.query(Parcel).filter(
            Parcel.delivery_status.in_(
                [ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.IN_TRANSIT]
            )
        )
        if current_user.role == UserRole.DELIVERY_AGENT:
            assigned_pids = [
                a.parcel_id
                for a in db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.employee_id == current_user.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .all()
            ]
            active_parcels_q = active_parcels_q.filter(Parcel.id.in_(assigned_pids)) if assigned_pids else active_parcels_q.filter(Parcel.id == -1)
        elif eff_org is not None:
            active_parcels_q = active_parcels_q.filter(Parcel.current_owner_organization_id == eff_org)
        parcels = active_parcels_q.limit(100).all()

        return {
            "synced_at": now.isoformat(),
            "hubs": [
                {
                    "id": b.id,
                    "code": b.branch_code,
                    "name": b.branch_name,
                    "is_hub": b.is_hub,
                    "latitude": b.latitude,
                    "longitude": b.longitude,
                }
                for b in hubs
            ],
            "agents": [
                {
                    "agent_id": p.user_id,
                    "agent_name": p.agent.full_name if p.agent else f"Agent #{p.user_id}",
                    "availability_state": p.availability_state,
                    "is_online": p.is_online,
                    "is_simulated": p.is_simulated,
                    "latitude": p.current_latitude,
                    "longitude": p.current_longitude,
                    "freshness": compute_gps_freshness(p.last_gps_at, now),
                }
                for p in presences
            ],
            "tasks": [
                {
                    "parcel_id": p.id,
                    "tracking_number": p.tracking_number,
                    "status": p.delivery_status.value,
                    "pickup_lat": p.origin_latitude,
                    "pickup_lng": p.origin_longitude,
                    "delivery_lat": p.dest_latitude,
                    "delivery_lng": p.dest_longitude,
                    "sender_city": p.sender_city,
                    "receiver_city": p.receiver_city,
                }
                for p in parcels
            ],
        }
