"""Modular workflow helpers for destination resolution, stage navigation routes, multi-pickup optimization, and exception reporting."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import secrets
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchPolicy
from app.models.branch import Branch
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    CoordinateSource,
    CoordinateVerificationStatus,
    OperatingStatus,
    ParcelStatus,
    RouteObjective,
    RouteStatus,
    RouteStopStatus,
    RouteStopType,
    ServiceType,
    StopPriority,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import CustodyHandover, OperationalException
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services import route_deviation_service
from app.services.geography_service import point_in_tamil_nadu
from app.services.notification_service import NotificationService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.routing.base import VEHICLE_SPEED_KMH
from app.services.routing.local import haversine_km

SUPPORTED_EXCEPTION_TYPES = {
    "SENDER_UNAVAILABLE",
    "INCORRECT_PARCEL_QR",
    "DAMAGED_PARCEL",
    "PICKUP_CANCELLED",
    "GPS_PERMISSION_DENIED",
    "ROUTE_CALCULATION_FAILURE",
    "VEHICLE_BREAKDOWN",
    "BRANCH_CLOSED",
    "BRANCH_STAFF_UNAVAILABLE",
    "RECEIVER_UNAVAILABLE",
    "OTP_VERIFICATION_FAILURE",
    "INTERNET_INTERRUPTED",
}

DIRECT_ELIGIBLE_SERVICES = {ServiceType.EXPRESS, ServiceType.SAME_DAY, ServiceType.OVERNIGHT}


def get_effective_dispatch_policy(db: Session, organization_id: int) -> Optional[DispatchPolicy]:
    return (
        db.query(DispatchPolicy).filter(DispatchPolicy.organization_id == organization_id).first()
        or db.query(DispatchPolicy).filter(DispatchPolicy.organization_id.is_(None)).first()
    )


def check_direct_delivery_eligibility(
    db: Session,
    parcel: Parcel,
    assignment: Optional[DeliveryAssignment] = None,
) -> Tuple[bool, str]:
    """
    Validate Scenario B (Authorized direct Sender -> Receiver delivery).
    Same-city delivery alone NEVER authorizes bypassing the origin branch.
    """
    org_id = int(
        parcel.current_owner_organization_id
        or parcel.booking_organization_id
        or (parcel.origin_branch.organization_id if parcel.origin_branch else 1)
    )
    pol = get_effective_dispatch_policy(db, org_id)
    if not pol or not bool(getattr(pol, "allow_direct_delivery", False)):
        return False, "Company policy requires Origin Branch sorting & handover"
    if not bool(getattr(parcel, "direct_delivery_authorized", False)):
        return False, "Parcel shipment plan routes via Origin Branch (same-city alone does not bypass branch)"
    if parcel.service_type not in DIRECT_ELIGIBLE_SERVICES:
        return False, "Direct delivery requires EXPRESS, SAME_DAY, or OVERNIGHT service"
    if float(parcel.weight_kg or 0.0) > 25.0:
        return False, "Parcel weight exceeds direct delivery policy limit (25 kg)"
    if (
        parcel.origin_latitude is None
        or parcel.origin_longitude is None
        or parcel.dest_latitude is None
        or parcel.dest_longitude is None
        or not point_in_tamil_nadu(float(parcel.origin_latitude), float(parcel.origin_longitude))
        or not point_in_tamil_nadu(float(parcel.dest_latitude), float(parcel.dest_longitude))
    ):
        return False, "Verified serviceable Tamil Nadu coordinates required for direct delivery"

    if assignment and assignment.employee and assignment.vehicle:
        licensed = (assignment.employee.licensed_vehicle_types or "").strip().upper()
        if licensed and assignment.vehicle.vehicle_type.value not in {x.strip() for x in licensed.split(",") if x.strip()}:
            return False, "Assigned agent does not hold license eligibility for vehicle direct delivery"

    return True, "Authorized direct delivery approved by company policy and shipment plan"


def resolve_next_destination_spec(
    db: Session,
    parcel: Parcel,
    assignment: Optional[DeliveryAssignment] = None,
    origin_lat: Optional[float] = None,
    origin_lng: Optional[float] = None,
    compute_route: bool = True,
) -> Dict[str, Any]:
    """
    Automatically resolve the next authorized destination after pickup or last-mile collection.
    Computes road route preview cleanly outside locked DB transactions.
    """
    org_id = int(
        parcel.current_owner_organization_id
        or parcel.booking_organization_id
        or (parcel.origin_branch.organization_id if parcel.origin_branch else 1)
    )
    org = db.query(Organization).filter(Organization.id == org_id).first()
    company_name = org.name if org else f"Organization #{org_id}"

    is_last_mile = assignment is not None and assignment.assignment_type == AssignmentType.LAST_MILE
    direct_ok, direct_reason = (True, "Last-mile receiver delivery") if is_last_mile else check_direct_delivery_eligibility(db, parcel, assignment)

    dest_branch = parcel.dest_branch
    origin_branch = parcel.origin_branch

    if direct_ok:
        dest_lat = float(parcel.dest_latitude) if parcel.dest_latitude is not None else (
            float(dest_branch.latitude) if dest_branch and dest_branch.latitude is not None else None
        )
        dest_lng = float(parcel.dest_longitude) if parcel.dest_longitude is not None else (
            float(dest_branch.longitude) if dest_branch and dest_branch.longitude is not None else None
        )
        spec: Dict[str, Any] = {
            "next_destination_type": "RECEIVER",
            "heading": "Next Destination: Receiver Location",
            "branch_id": None,
            "branch_name": None,
            "company_name": company_name,
            "label": f"Receiver: {parcel.receiver_name}",
            "address": parcel.receiver_address,
            "city": parcel.receiver_city,
            "district": parcel.receiver_district or parcel.receiver_city,
            "latitude": dest_lat,
            "longitude": dest_lng,
            "branch_receiving_available": None,
            "authorization_reason": direct_reason,
            "estimated_distance_km": None,
            "estimated_duration_min": None,
            "route_preview": None,
        }
        src_lat = origin_lat if origin_lat is not None else (
            float(dest_branch.latitude) if is_last_mile and dest_branch and dest_branch.latitude is not None else parcel.origin_latitude
        )
        src_lng = origin_lng if origin_lng is not None else (
            float(dest_branch.longitude) if is_last_mile and dest_branch and dest_branch.longitude is not None else parcel.origin_longitude
        )
    else:
        if not origin_branch:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Parcel has no authorized Origin Branch")
        receiving_ok = bool(origin_branch.is_active and origin_branch.operating_status == OperatingStatus.ACTIVE)
        spec = {
            "next_destination_type": "ORIGIN_BRANCH",
            "heading": "Next Destination: Origin Branch",
            "branch_id": origin_branch.id,
            "branch_name": origin_branch.branch_name,
            "company_name": company_name,
            "label": origin_branch.branch_name,
            "address": origin_branch.address,
            "city": origin_branch.city,
            "district": origin_branch.district or origin_branch.city,
            "latitude": origin_branch.latitude,
            "longitude": origin_branch.longitude,
            "branch_receiving_available": receiving_ok,
            "authorization_reason": direct_reason,
            "estimated_distance_km": None,
            "estimated_duration_min": None,
            "route_preview": None,
        }
        src_lat = origin_lat if origin_lat is not None else parcel.origin_latitude
        src_lng = origin_lng if origin_lng is not None else parcel.origin_longitude

    if compute_route and src_lat is not None and src_lng is not None and spec["latitude"] is not None and spec["longitude"] is not None:
        veh_type = assignment.vehicle.vehicle_type if (assignment and assignment.vehicle) else VehicleType.BIKE
        try:
            bundle = compute_alternative_road_routes(
                float(src_lat),
                float(src_lng),
                float(spec["latitude"]),
                float(spec["longitude"]),
                vehicle_type=veh_type,
                max_alternatives=3,
            )
            best = bundle["alternatives"][0] if bundle.get("alternatives") else None
            if best:
                spec["estimated_distance_km"] = best.get("distance_km")
                spec["estimated_duration_min"] = best.get("duration_min")
            spec["route_preview"] = bundle
        except Exception as exc:
            spec["route_warning"] = f"Route calculation unavailable ({type(exc).__name__}); pickup custody preserved."

    return spec


def create_stage_navigation_route(
    db: Session,
    actor: User,
    *,
    parcel: Parcel,
    assignment: DeliveryAssignment,
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
    dest_label: str,
    dest_address: Optional[str],
    stop_type: RouteStopType,
    branch_id: int,
    alt_bundle: Optional[Dict[str, Any]] = None,
    alternative_id: Optional[str] = None,
) -> DeliveryRoute:
    """Create or activate a persisted IN_PROGRESS DeliveryRoute + turn steps for the agent's active leg."""
    now = datetime.now(timezone.utc)
    org_id = int(
        parcel.current_owner_organization_id
        or parcel.booking_organization_id
        or (parcel.origin_branch.organization_id if parcel.origin_branch else 1)
    )

    # Clear active dispatch lock on any older finished/superseded vehicle route so uq_active_vehicle_route never collides
    if assignment.vehicle_id:
        prior_veh_routes = (
            db.query(DeliveryRoute)
            .filter(
                DeliveryRoute.vehicle_id == assignment.vehicle_id,
                DeliveryRoute.is_active_dispatch == True,  # noqa: E712
            )
            .all()
        )
        for pr in prior_veh_routes:
            pr.is_active_dispatch = False
            if pr.status == RouteStatus.IN_PROGRESS:
                pr.status = RouteStatus.COMPLETED
                pr.completed_at = pr.completed_at or now
            for s in pr.stops:
                if s.is_active:
                    s.is_active = False
                    if s.status in {RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED}:
                        s.status = RouteStopStatus.COMPLETED
                        s.completed_at = s.completed_at or now

    # Deactivate any prior active RouteStop on the same parcel so uq_active_parcel_on_route stays unique
    prior_parcel_stops = (
        db.query(RouteStop)
        .filter(RouteStop.parcel_id == parcel.id, RouteStop.is_active == True)  # noqa: E712
        .all()
    )
    for ps in prior_parcel_stops:
        ps.is_active = False
        if ps.status in {RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED}:
            ps.status = RouteStopStatus.COMPLETED
            ps.completed_at = ps.completed_at or now

    alternatives = (alt_bundle or {}).get("alternatives") or []
    chosen = None
    if alternatives:
        if alternative_id:
            chosen = next((a for a in alternatives if a.get("alternative_id") == alternative_id), None)
        if chosen is None:
            chosen = alternatives[0]

    veh_type = assignment.vehicle.vehicle_type if assignment.vehicle else VehicleType.BIKE
    speed_kmh = VEHICLE_SPEED_KMH.get(veh_type, 32.0)
    if chosen:
        dist_km = float(chosen.get("distance_km") or 0.5)
        dur_min = float(chosen.get("duration_min") or 5.0)
        geom = chosen.get("geometry") or [[origin_lat, origin_lng], [dest_lat, dest_lng]]
        steps = chosen.get("steps") or []
        provider_used = str(chosen.get("data_source") or "tn_corridor_graph").lower()
    else:
        dist_km = round(max(0.3, haversine_km(origin_lat, origin_lng, dest_lat, dest_lng) * 1.25), 2)
        dur_min = round(max(3.0, (dist_km / max(10.0, speed_kmh)) * 60.0), 1)
        geom = [[origin_lat, origin_lng], [dest_lat, dest_lng]]
        steps = [
            {
                "instruction": f"Proceed toward {dest_label}",
                "maneuver_type": "depart",
                "road_name": dest_address or dest_label,
                "distance_m": round(dist_km * 1000.0, 1),
                "duration_s": round(dur_min * 60.0, 1),
                "location": [origin_lat, origin_lng],
            },
            {
                "instruction": f"Arrive at {dest_label}",
                "maneuver_type": "arrive",
                "road_name": dest_label,
                "distance_m": 0.0,
                "duration_s": 0.0,
                "location": [dest_lat, dest_lng],
            },
        ]
        provider_used = "local_fallback"

    route_code = f"LF-NAV-{parcel.id}-{secrets.token_hex(3).upper()}"
    nav_payload = {
        "steps": steps,
        "alternatives": [
            {
                "alternative_id": a.get("alternative_id"),
                "label": a.get("label"),
                "distance_km": a.get("distance_km"),
                "duration_min": a.get("duration_min"),
                "data_source": a.get("data_source"),
                "live_traffic_aware": False,
                "geometry": a.get("geometry"),
            }
            for a in alternatives
        ],
    }

    route_obj = DeliveryRoute(
        route_code=route_code,
        organization_id=org_id,
        branch_id=branch_id,
        vehicle_id=assignment.vehicle_id,
        driver_id=assignment.employee_id,
        status=RouteStatus.IN_PROGRESS,
        is_active_dispatch=True,
        optimization_objective=RouteObjective.FASTEST,
        provider_used=provider_used[:50],
        is_fallback=provider_used == "local_fallback",
        return_to_hub=False,
        start_latitude=origin_lat,
        start_longitude=origin_lng,
        current_latitude=origin_lat,
        current_longitude=origin_lng,
        total_distance_km=dist_km,
        baseline_distance_km=dist_km,
        distance_saved_km=0.0,
        estimated_duration_min=dur_min,
        remaining_distance_km=dist_km,
        remaining_duration_min=dur_min,
        total_weight_kg=float(parcel.weight_kg or 0.0),
        total_stops=1,
        completed_stops=0,
        route_geometry=json.dumps(geom),
        planned_polyline=json.dumps(geom),
        navigation_steps_json=json.dumps(nav_payload),
        eta_source=provider_used.upper()[:50],
        eta_calculated_at=now,
        original_eta_at=now + timedelta(minutes=dur_min),
        current_eta_at=now + timedelta(minutes=dur_min),
        dispatched_at=now,
        started_at=now,
        created_by_id=actor.id,
        notes=f"Auto-generated navigation for {parcel.tracking_number} -> {dest_label}",
    )
    db.add(route_obj)
    db.flush()

    stop_row = RouteStop(
        route_id=route_obj.id,
        parcel_id=parcel.id,
        assignment_id=assignment.id,
        sequence_order=1,
        stop_type=stop_type,
        priority=StopPriority.HIGH if parcel.service_type in DIRECT_ELIGIBLE_SERVICES else StopPriority.NORMAL,
        status=RouteStopStatus.EN_ROUTE,
        is_active=True,
        location_name=dest_label[:255],
        address=dest_address,
        latitude=dest_lat,
        longitude=dest_lng,
        coords_source="EXPLICIT",
        coordinate_source=CoordinateSource.VERIFIED_GPS,
        confidence=0.95,
        verification_status=CoordinateVerificationStatus.VERIFIED,
        distance_from_prev_km=dist_km,
        eta_minutes_from_start=dur_min,
        estimated_arrival_at=now + timedelta(minutes=dur_min),
    )
    db.add(stop_row)
    db.flush()

    assignment.active_route_id = route_obj.id
    return route_obj


def serialize_navigation_route(route: Optional[DeliveryRoute]) -> Optional[Dict[str, Any]]:
    if not route:
        return None
    geom: List[List[float]] = []
    if route.route_geometry:
        try:
            geom = json.loads(route.route_geometry)
        except Exception:
            geom = []
    steps: List[Dict[str, Any]] = []
    alternatives: List[Dict[str, Any]] = []
    if getattr(route, "navigation_steps_json", None):
        try:
            blob = json.loads(route.navigation_steps_json)
            if isinstance(blob, dict):
                steps = blob.get("steps") or []
                alternatives = blob.get("alternatives") or []
        except Exception:
            pass
    prog = route_deviation_service.compute_navigation_progress(route, route.current_latitude, route.current_longitude)
    ordered_stops = sorted(route.stops, key=lambda s: s.sequence_order)
    return {
        "route_id": route.id,
        "route_code": route.route_code,
        "status": route.status.value,
        "provider_used": route.provider_used,
        "total_distance_km": float(route.total_distance_km or 0.0),
        "estimated_duration_min": float(route.estimated_duration_min or 0.0),
        "remaining_distance_km": float(route.remaining_distance_km or route.total_distance_km or 0.0),
        "remaining_duration_min": float(route.remaining_duration_min or route.estimated_duration_min or 0.0),
        "current_eta_ist": route_deviation_service.format_ist_iso(route.current_eta_at),
        "current_latitude": route.current_latitude,
        "current_longitude": route.current_longitude,
        "last_telemetry_at": route.last_telemetry_at.isoformat() if route.last_telemetry_at else None,
        "deviation_status": route.deviation_status,
        "live_traffic_aware": False,
        "current_direction": prog.get("current_direction"),
        "next_turn_instruction": prog.get("next_turn_instruction"),
        "distance_to_next_turn_m": prog.get("distance_to_next_turn_m"),
        "route_progress_pct": prog.get("route_progress_pct"),
        "geometry_points": geom,
        "steps": steps,
        "alternatives": alternatives,
        "stops": [
            {
                "id": s.id,
                "sequence_order": s.sequence_order,
                "stop_type": s.stop_type.value,
                "status": s.status.value,
                "location_name": s.location_name,
                "address": s.address,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "eta_minutes_from_start": s.eta_minutes_from_start,
            }
            for s in ordered_stops
        ],
    }


def optimize_agent_pickup_sequence(
    db: Session,
    current_user: User,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    objective: str = "FASTEST",
) -> Dict[str, Any]:
    """
    Optimize remaining compatible pickup stops for a field delivery agent (Scenario 4 multi-parcel pickup)
    respecting capacity, priority, completed stops, and final Origin Branch return.
    """
    assigns = (
        db.query(DeliveryAssignment)
        .filter(
            DeliveryAssignment.employee_id == current_user.id,
            DeliveryAssignment.assignment_type == AssignmentType.PICKUP,
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
        )
        .order_by(DeliveryAssignment.id.asc())
        .all()
    )
    pending_pickups = [
        a
        for a in assigns
        if a.parcel and a.parcel.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}
    ]
    collected_wait_branch = [
        a
        for a in assigns
        if a.parcel and a.parcel.delivery_status == ParcelStatus.PICKED_UP
    ]

    if not pending_pickups and not collected_wait_branch:
        return {"stop_count": 0, "ordered_stops": [], "origin_branch": None, "route": None}

    cur_lat = float(latitude) if latitude is not None else None
    cur_lng = float(longitude) if longitude is not None else None
    if cur_lat is None or cur_lng is None:
        sample = (pending_pickups or collected_wait_branch)[0].parcel
        cur_lat = float(sample.origin_latitude or (sample.origin_branch.latitude if sample.origin_branch else 11.0))
        cur_lng = float(sample.origin_longitude or (sample.origin_branch.longitude if sample.origin_branch else 78.0))

    # Nearest-neighbor + priority weighted ordering for pending pickup parcels
    unvisited = list(pending_pickups)
    ordered_pickups: List[DeliveryAssignment] = []
    pos_lat, pos_lng = cur_lat, cur_lng
    total_km = 0.0
    while unvisited:
        def _score(a: DeliveryAssignment) -> float:
            p = a.parcel
            p_lat = float(p.origin_latitude or (p.origin_branch.latitude if p.origin_branch else pos_lat))
            p_lng = float(p.origin_longitude or (p.origin_branch.longitude if p.origin_branch else pos_lng))
            d_km = haversine_km(pos_lat, pos_lng, p_lat, p_lng)
            prio_bonus = -1.5 if (p.service_type in DIRECT_ELIGIBLE_SERVICES and objective != "SHORTEST") else 0.0
            return d_km + prio_bonus

        nxt = min(unvisited, key=_score)
        unvisited.remove(nxt)
        p = nxt.parcel
        p_lat = float(p.origin_latitude or (p.origin_branch.latitude if p.origin_branch else pos_lat))
        p_lng = float(p.origin_longitude or (p.origin_branch.longitude if p.origin_branch else pos_lng))
        total_km += haversine_km(pos_lat, pos_lng, p_lat, p_lng) * 1.25
        pos_lat, pos_lng = p_lat, p_lng
        ordered_pickups.append(nxt)

    sample_parcel = (ordered_pickups or collected_wait_branch)[0].parcel
    origin_branch = sample_parcel.origin_branch
    if origin_branch and origin_branch.latitude is not None and origin_branch.longitude is not None:
        total_km += haversine_km(pos_lat, pos_lng, float(origin_branch.latitude), float(origin_branch.longitude)) * 1.25

    ordered_items = [
        {
            "sequence_order": idx + 1,
            "tracking_number": a.parcel.tracking_number,
            "sender_name": a.parcel.sender_name,
            "sender_address": a.parcel.sender_address,
            "sender_city": a.parcel.sender_city,
            "weight_kg": a.parcel.weight_kg,
            "service_type": a.parcel.service_type.value,
            "latitude": a.parcel.origin_latitude,
            "longitude": a.parcel.origin_longitude,
            "stage": a.workflow_stage,
        }
        for idx, a in enumerate(ordered_pickups)
    ]

    return {
        "pending_pickup_count": len(ordered_pickups),
        "collected_awaiting_branch_count": len(collected_wait_branch),
        "estimated_total_km": round(total_km, 2),
        "ordered_stops": ordered_items,
        "origin_branch": (
            {
                "id": origin_branch.id,
                "branch_name": origin_branch.branch_name,
                "address": origin_branch.address,
                "latitude": origin_branch.latitude,
                "longitude": origin_branch.longitude,
            }
            if origin_branch
            else None
        ),
    }


def record_lifecycle_exception(
    db: Session,
    current_user: User,
    parcel: Parcel,
    *,
    exception_type: str,
    description: str,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
) -> Dict[str, Any]:
    """Record structured operational exception while preserving current verified parcel custody & state."""
    clean_type = (exception_type or "").strip().upper()
    if clean_type not in SUPPORTED_EXCEPTION_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported exception_type '{clean_type}'.",
        )
    org_id = int(
        parcel.current_owner_organization_id
        or parcel.booking_organization_id
        or (parcel.origin_branch.organization_id if parcel.origin_branch else 1)
    )
    branch_id = parcel.current_branch_id or parcel.origin_branch_id
    dedup = f"exc:{parcel.id}:{clean_type}:{datetime.now(timezone.utc).strftime('%Y%m%d%H')}"
    existing = db.query(OperationalException).filter(OperationalException.dedup_key == dedup).first()
    if existing:
        return {
            "id": existing.id,
            "exception_type": existing.exception_type,
            "status": existing.status,
            "parcel_status_preserved": parcel.delivery_status.value,
            "deduplicated": True,
        }

    exc = OperationalException(
        organization_id=org_id,
        branch_id=branch_id,
        parcel_id=parcel.id,
        exception_type=clean_type,
        severity="HIGH" if clean_type in {"DAMAGED_PARCEL", "VEHICLE_BREAKDOWN", "INCORRECT_PARCEL_QR"} else "MEDIUM",
        status="OPEN",
        dedup_key=dedup,
        title=f"{clean_type.replace('_', ' ').title()}: {parcel.tracking_number}",
        description=description.strip(),
        assigned_to_id=current_user.id,
        metadata_json=json.dumps(
            {
                "reported_by_id": current_user.id,
                "parcel_status_at_report": parcel.delivery_status.value,
                "custodian_id_at_report": parcel.current_custodian_id,
                "latitude": latitude,
                "longitude": longitude,
            }
        ),
    )
    db.add(exc)
    db.flush()

    managers = (
        db.query(User)
        .filter(
            User.organization_id == org_id,
            User.is_active == True,  # noqa: E712
            User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
        )
        .all()
    )
    for mgr in managers:
        if mgr.role == UserRole.BRANCH_MANAGER and mgr.branch_id and branch_id and mgr.branch_id != branch_id:
            continue
        if mgr.id == current_user.id:
            continue
        NotificationService.send_in_app_to_user(
            db,
            mgr,
            organization_id=org_id,
            branch_id=branch_id,
            parcel_id=parcel.id,
            category="EXCEPTION",
            severity="HIGH",
            title=exc.title,
            message_body=f"{current_user.full_name}: {description.strip()}",
            template_id=f"EXCEPTION_{clean_type}",
            action_url="/assignments",
            dedup_key=f"exc:{exc.id}:mgr:{mgr.id}",
        )

    db.commit()
    db.refresh(exc)
    return {
        "id": exc.id,
        "exception_type": exc.exception_type,
        "status": exc.status,
        "parcel_status_preserved": parcel.delivery_status.value,
        "deduplicated": False,
    }


def build_operations_center_queues(
    db: Session,
    current_user: User,
    company_id: Optional[int] = None,
    branch_id: Optional[int] = None,
    district: Optional[str] = None,
    city: Optional[str] = None,
    search: Optional[str] = None,
) -> Dict[str, Any]:
    """Return role- and tenant-scoped manual operations queues with real company, branch, and employee details."""
    from app.models.lifecycle import DeliveryConfirmationSession
    from app.models.linehaul import LinehaulManifest, LinehaulManifestItem
    from app.models.ml import MLShipmentPrediction
    from app.models.organization import Organization
    from app.services.identity_enrichment import format_employee_identity

    eff_org = company_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
    eff_branch = branch_id or (
        current_user.branch_id if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id else None
    )

    p_q = (
        db.query(Parcel)
        .options(selectinload(Parcel.origin_branch), selectinload(Parcel.dest_branch))
        .filter(
            Parcel.delivery_status.notin_(
                [ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER]
            )
        )
    )
    if eff_org is not None:
        p_q = p_q.filter(
            (Parcel.booking_organization_id == eff_org) | (Parcel.current_owner_organization_id == eff_org)
        )
    if eff_branch is not None:
        p_q = p_q.filter(
            (Parcel.origin_branch_id == eff_branch)
            | (Parcel.dest_branch_id == eff_branch)
            | (Parcel.current_branch_id == eff_branch)
        )
    if district:
        d_pat = f"%{district.strip()}%"
        p_q = p_q.filter((Parcel.sender_district.ilike(d_pat)) | (Parcel.receiver_district.ilike(d_pat)))
    if city:
        c_pat = f"%{city.strip()}%"
        p_q = p_q.filter((Parcel.sender_city.ilike(c_pat)) | (Parcel.receiver_city.ilike(c_pat)))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        p_q = p_q.filter(
            (Parcel.tracking_number.ilike(pat))
            | (Parcel.sender_name.ilike(pat))
            | (Parcel.receiver_name.ilike(pat))
        )

    parcels = p_q.order_by(Parcel.created_at.desc()).limit(250).all()
    pids = [p.id for p in parcels]

    active_assigns: Dict[int, DeliveryAssignment] = {}
    if pids:
        for a in (
            db.query(DeliveryAssignment)
            .options(joinedload(DeliveryAssignment.employee), joinedload(DeliveryAssignment.vehicle))
            .filter(
                DeliveryAssignment.parcel_id.in_(pids),
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .all()
        ):
            active_assigns[a.parcel_id] = a

    active_manifest_pids = set()
    if pids:
        active_manifest_pids = {
            row[0]
            for row in db.query(LinehaulManifestItem.parcel_id)
            .filter(LinehaulManifestItem.parcel_id.in_(pids), LinehaulManifestItem.is_active == True)
            .all()
        }
    referenced_org_ids = {
        oid
        for p in parcels
        for oid in (
            p.current_owner_organization_id,
            p.booking_organization_id,
            p.origin_branch.organization_id if p.origin_branch else None,
        )
        if oid
    }
    org_map = (
        {o.id: o for o in db.query(Organization).filter(Organization.id.in_(referenced_org_ids)).all()}
        if referenced_org_ids
        else {}
    )

    latest_preds: Dict[int, MLShipmentPrediction] = {}
    if pids:
        for pr in (
            db.query(MLShipmentPrediction)
            .filter(MLShipmentPrediction.parcel_id.in_(pids))
            .order_by(MLShipmentPrediction.predicted_at.desc(), MLShipmentPrediction.id.desc())
            .all()
        ):
            if pr.parcel_id not in latest_preds:
                latest_preds[pr.parcel_id] = pr

    def _p_card(p: Parcel, next_stage: str) -> Dict[str, Any]:
        orig_org_id = p.current_owner_organization_id or p.booking_organization_id or (
            p.origin_branch.organization_id if p.origin_branch else None
        )
        org = org_map.get(orig_org_id) if orig_org_id else None
        assign = active_assigns.get(p.id)
        emp_ident = format_employee_identity(assign.employee if assign else None)
        pred = latest_preds.get(p.id)
        return {
            "parcel_id": p.id,
            "tracking_number": p.tracking_number,
            "delivery_status": p.delivery_status.value,
            "review_status": getattr(p, "review_status", "PENDING_REVIEW") or "PENDING_REVIEW",
            "company_name": org.name if org else None,
            "origin_branch_name": p.origin_branch.branch_name if p.origin_branch else None,
            "dest_branch_name": p.dest_branch.branch_name if p.dest_branch else None,
            "sender_city": p.sender_city,
            "receiver_city": p.receiver_city,
            "weight_kg": p.weight_kg,
            "employee_name": emp_ident["name"],
            "employee_code": emp_ident["employee_code"],
            "vehicle_number": assign.vehicle.vehicle_number if (assign and assign.vehicle) else None,
            "next_permitted_action": next_stage,
            "booking_date": p.booking_date.isoformat() if p.booking_date else None,
            "predicted_delivery_at": pred.predicted_delivery_at.isoformat() if (pred and pred.predicted_delivery_at) else None,
            "delay_risk_level": pred.risk_level if pred else None,
            "delay_probability": round(float(pred.delay_probability), 4) if (pred and pred.delay_probability is not None) else None,
            "prediction_source": pred.prediction_source if pred else None,
        }

    pending_review = [
        _p_card(p, "Review Parcel Order")
        for p in parcels
        if p.delivery_status == ParcelStatus.BOOKED
        and (getattr(p, "review_status", "PENDING_REVIEW") or "PENDING_REVIEW") in {"PENDING_REVIEW", "CORRECTION_REQUIRED"}
    ]
    awaiting_pickup = [
        _p_card(p, "Assign Pickup Agent")
        for p in parcels
        if p.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_FAILED} and p.id not in active_assigns
    ]
    awaiting_sorting = [
        _p_card(p, "Confirm Parcel Sorted") for p in parcels if p.delivery_status == ParcelStatus.AT_ORIGIN_BRANCH
    ]
    awaiting_vehicle_alloc = [
        _p_card(p, "Allocate Vehicle and Driver")
        for p in parcels
        if p.delivery_status == ParcelStatus.SORTED and p.id not in active_manifest_pids
    ]
    awaiting_last_mile = [
        _p_card(p, "Assign Last-Mile Agent")
        for p in parcels
        if p.delivery_status == ParcelStatus.AT_DESTINATION_BRANCH and p.id not in active_assigns
    ]
    awaiting_receiver = [
        _p_card(p, "Request / Complete Receiver Confirmation")
        for p in parcels
        if p.delivery_status == ParcelStatus.OUT_FOR_DELIVERY
    ]

    ho_q = (
        db.query(CustodyHandover)
        .options(
            joinedload(CustodyHandover.parcel),
            joinedload(CustodyHandover.branch),
            joinedload(CustodyHandover.initiated_by),
        )
        .filter(CustodyHandover.status == "INITIATED")
    )
    if eff_org is not None:
        ho_q = ho_q.filter(CustodyHandover.organization_id == eff_org)
    if eff_branch is not None:
        ho_q = ho_q.filter((CustodyHandover.branch_id.is_(None)) | (CustodyHandover.branch_id == eff_branch))
    pending_handovers = [
        {
            "handover_id": h.id,
            "handover_code": h.handover_code,
            "tracking_number": h.parcel.tracking_number if h.parcel else None,
            "branch_name": h.branch.branch_name if h.branch else None,
            "initiated_by_name": format_employee_identity(h.initiated_by)["name"],
            "initiated_by_code": format_employee_identity(h.initiated_by)["employee_code"],
            "next_permitted_action": "Confirm Parcel Received at Origin Branch",
        }
        for h in ho_q.order_by(CustodyHandover.initiated_at.desc()).limit(50).all()
    ]

    dec_q = (
        db.query(DeliveryAssignment)
        .options(joinedload(DeliveryAssignment.parcel), joinedload(DeliveryAssignment.employee))
        .filter(
            DeliveryAssignment.workflow_stage == "DECLINED",
            DeliveryAssignment.declined_at.isnot(None),
        )
    )
    if pids:
        dec_q = dec_q.filter(DeliveryAssignment.parcel_id.in_(pids))
    pickup_declined = [
        {
            "assignment_id": a.id,
            "parcel_id": a.parcel_id,
            "tracking_number": a.parcel.tracking_number if a.parcel else None,
            "employee_name": format_employee_identity(a.employee)["name"],
            "employee_code": format_employee_identity(a.employee)["employee_code"],
            "decline_reason": a.decline_reason,
            "declined_at": a.declined_at.isoformat() if a.declined_at else None,
            "next_permitted_action": "Reassign Eligible Agent",
        }
        for a in dec_q.order_by(DeliveryAssignment.declined_at.desc()).limit(30).all()
    ]

    m_q = db.query(LinehaulManifest).options(
        joinedload(LinehaulManifest.driver),
        joinedload(LinehaulManifest.organization),
        joinedload(LinehaulManifest.origin_branch),
        joinedload(LinehaulManifest.dest_branch),
        joinedload(LinehaulManifest.vehicle),
    )
    if eff_org is not None:
        m_q = m_q.filter(LinehaulManifest.organization_id == eff_org)
    if eff_branch is not None:
        m_q = m_q.filter(
            (LinehaulManifest.origin_branch_id == eff_branch) | (LinehaulManifest.dest_branch_id == eff_branch)
        )
    manifests = m_q.order_by(LinehaulManifest.created_at.desc()).limit(100).all()

    def _m_card(m: LinehaulManifest, nxt: str) -> Dict[str, Any]:
        drv = format_employee_identity(m.driver)
        return {
            "manifest_id": m.id,
            "manifest_number": m.manifest_number,
            "status": m.status.value,
            "company_name": m.organization.name if m.organization else None,
            "origin_branch_name": m.origin_branch.branch_name if m.origin_branch else None,
            "dest_branch_name": m.dest_branch.branch_name if m.dest_branch else None,
            "vehicle_number": m.vehicle.vehicle_number if m.vehicle else None,
            "driver_name": drv["name"],
            "driver_employee_code": drv["employee_code"],
            "expected_parcel_count": m.expected_parcel_count,
            "next_permitted_action": nxt,
        }

    awaiting_loading = [_m_card(m, "Verify Parcel Loading & Depart") for m in manifests if m.status.value in {"DRAFT", "SEALED"}]
    in_transit_manifests = [_m_card(m, "Track Intercity & Confirm Arrival") for m in manifests if m.status.value == "IN_TRANSIT"]
    awaiting_dest_receiving = [_m_card(m, "Confirm Destination Branch Receipt") for m in manifests if m.status.value == "ARRIVED"]

    exc_q = (
        db.query(OperationalException)
        .options(joinedload(OperationalException.parcel))
        .filter(OperationalException.status == "OPEN")
    )
    if eff_org is not None:
        exc_q = exc_q.filter(OperationalException.organization_id == eff_org)
    if eff_branch is not None:
        exc_q = exc_q.filter((OperationalException.branch_id.is_(None)) | (OperationalException.branch_id == eff_branch))
    open_excs = [
        {
            "id": e.id,
            "title": e.title,
            "exception_type": e.exception_type,
            "severity": e.severity,
            "tracking_number": e.parcel.tracking_number if e.parcel else None,
            "description": e.description,
        }
        for e in exc_q.order_by(OperationalException.created_at.desc()).limit(50).all()
    ]

    queues = {
        "pending_review": pending_review,
        "awaiting_pickup_assignment": awaiting_pickup,
        "pickup_declined": pickup_declined,
        "awaiting_origin_receiving": pending_handovers,
        "awaiting_sorting": awaiting_sorting,
        "awaiting_vehicle_allocation": awaiting_vehicle_alloc,
        "awaiting_loading": awaiting_loading,
        "in_transit_manifests": in_transit_manifests,
        "awaiting_dest_receiving": awaiting_dest_receiving,
        "awaiting_last_mile_assignment": awaiting_last_mile,
        "awaiting_receiver_confirmation": awaiting_receiver,
        "open_exceptions": open_excs,
    }
    counts = {k: len(v) for k, v in queues.items()}
    return {"counts": counts, "queues": queues}

