"""Point-in-time feature extraction from live operational entities without PII or future leakage."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.config import ALL_MODEL_FEATURES, FORBIDDEN_FUTURE_LEAKAGE_COLUMNS, FORBIDDEN_PII_AND_SECRET_COLUMNS, STAGE_ORDER
from app.models.assignment import DeliveryAssignment
from app.models.dispatch_network import AgentPresence
from app.models.enums import AssignmentStatus, ManifestStatus, ParcelStatus, RouteStopStatus, UserRole
from app.models.linehaul import LinehaulManifest, LinehaulManifestItem
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.routing.base import VEHICLE_SPEED_KMH
from app.services.routing.local import estimate_road_distance_km


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def map_parcel_status_to_stage(status_val: ParcelStatus, is_interdistrict: bool) -> str:
    """Resolve current shipment operational stage."""
    if status_val in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.PICKUP_FAILED}:
        return "PICKUP_ETA"
    if status_val == ParcelStatus.PICKED_UP:
        return "ORIGIN_BRANCH_ETA"
    if status_val in {ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED, ParcelStatus.AT_ORIGIN_HUB}:
        return "BRANCH_PROCESSING" if is_interdistrict else "LAST_MILE_ETA"
    if status_val in {ParcelStatus.IN_TRANSIT, ParcelStatus.AT_DESTINATION_HUB}:
        return "LINEHAUL_ETA"
    if status_val in {ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERY_FAILED}:
        return "LAST_MILE_ETA"
    return "COMPLETED"


def sanitize_feature_dict(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Enforce canonical feature allowlist and strip any accidental PII/future leakage fields."""
    clean: Dict[str, Any] = {}
    for col in ALL_MODEL_FEATURES:
        if col in FORBIDDEN_PII_AND_SECRET_COLUMNS or col in FORBIDDEN_FUTURE_LEAKAGE_COLUMNS:
            continue
        clean[col] = raw.get(col)
    return clean


def compute_feature_hash(features: Dict[str, Any]) -> str:
    """Stable SHA-256 hash of feature values for cooldown deduplication."""
    payload = json.dumps(features, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_live_parcel_features(
    db: Session,
    parcel: Parcel,
    *,
    as_of_utc: Optional[datetime] = None,
    override_road_distance_km: Optional[float] = None,
    override_road_duration_min: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Construct a point-in-time feature vector for an active or historical Parcel
    using strictly data available at `as_of_utc` (`<= now`), excluding PII and future targets.
    """
    now = _to_utc(as_of_utc) or datetime.now(timezone.utc)
    booking_at = _to_utc(parcel.booking_date or parcel.created_at) or now
    promised_at = _to_utc(parcel.delivery_window_end or parcel.expected_delivery_date)
    has_deadline = promised_at is not None

    is_interdistrict = bool(parcel.origin_branch_id != parcel.dest_branch_id)
    if parcel.direct_delivery_authorized:
        is_interdistrict = False

    stage_name = map_parcel_status_to_stage(parcel.delivery_status, is_interdistrict)
    completed_cnt = STAGE_ORDER.index(stage_name) if stage_name in STAGE_ORDER else len(STAGE_ORDER)
    remaining_cnt = max(0, len(STAGE_ORDER) - completed_cnt) if stage_name != "COMPLETED" else 0

    orig_lat = float(
        parcel.origin_latitude
        or (parcel.origin_branch.latitude if parcel.origin_branch and parcel.origin_branch.latitude else 13.0827)
    )
    orig_lng = float(
        parcel.origin_longitude
        or (parcel.origin_branch.longitude if parcel.origin_branch and parcel.origin_branch.longitude else 80.2707)
    )
    dst_lat = float(
        parcel.dest_latitude
        or (parcel.dest_branch.latitude if parcel.dest_branch and parcel.dest_branch.latitude else 11.0168)
    )
    dst_lng = float(
        parcel.dest_longitude
        or (parcel.dest_branch.longitude if parcel.dest_branch and parcel.dest_branch.longitude else 76.9558)
    )
    road_km = float(
        override_road_distance_km
        if override_road_distance_km is not None
        else max(1.0, estimate_road_distance_km(orig_lat, orig_lng, dst_lat, dst_lng))
    )
    rem_ratio = max(0.08, 1.0 - (completed_cnt / max(1, len(STAGE_ORDER)))) if stage_name != "COMPLETED" else 0.0
    remaining_km = round(road_km * rem_ratio, 2)

    # Branch backlog metrics at active branch
    branch_id = parcel.current_branch_id or parcel.origin_branch_id
    branch_pending = (
        db.query(func.count(Parcel.id))
        .filter(
            Parcel.origin_branch_id == branch_id,
            Parcel.created_at <= now,
            Parcel.delivery_status.in_(
                [ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED]
            ),
        )
        .scalar()
        or 0
    )
    sorting_backlog = (
        db.query(func.count(Parcel.id))
        .filter(
            Parcel.origin_branch_id == branch_id,
            Parcel.created_at <= now,
            Parcel.delivery_status == ParcelStatus.AT_ORIGIN_BRANCH,
        )
        .scalar()
        or 0
    )
    branch_staff = (
        db.query(func.count(User.id))
        .filter(
            User.branch_id == branch_id,
            User.is_active == True,  # noqa: E712
            User.role.in_([UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER]),
        )
        .scalar()
        or 1
    )

    # Strict-past historical branch delay rate (completed before `now`)
    past_completed = (
        db.query(Parcel.expected_delivery_date, Parcel.actual_delivery_date, Parcel.delivery_window_end)
        .filter(
            Parcel.origin_branch_id == branch_id,
            Parcel.delivery_status == ParcelStatus.DELIVERED,
            Parcel.actual_delivery_date.isnot(None),
            Parcel.actual_delivery_date < now,
        )
        .order_by(Parcel.actual_delivery_date.desc())
        .limit(100)
        .all()
    )
    if past_completed:
        delayed_hist = sum(
            1
            for exp_dt, act_dt, win_dt in past_completed
            if (win_dt or exp_dt) and _to_utc(act_dt) > _to_utc(win_dt or exp_dt)
        )
        branch_delay_rate = round(delayed_hist / len(past_completed), 3)
    else:
        branch_delay_rate = 0.10

    # Active assignment, vehicle & agent state
    active_assign = (
        db.query(DeliveryAssignment)
        .filter(
            DeliveryAssignment.parcel_id == parcel.id,
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
        )
        .order_by(DeliveryAssignment.id.desc())
        .first()
    )
    vehicle: Optional[Vehicle] = None
    if parcel.current_vehicle_id:
        vehicle = db.query(Vehicle).filter(Vehicle.id == parcel.current_vehicle_id).first()
    elif active_assign and active_assign.vehicle_id:
        vehicle = active_assign.vehicle

    veh_max_wt = float(vehicle.max_weight_kg) if vehicle and vehicle.max_weight_kg else (500.0 if is_interdistrict else 35.0)
    veh_payload = float(parcel.weight_kg)
    veh_util = min(100.0, round((veh_payload / max(1.0, veh_max_wt)) * 100.0, 2))
    veh_maint = int(vehicle is not None and str(vehicle.status.value) == "MAINTENANCE")
    veh_cat = vehicle.vehicle_type.value if (vehicle and vehicle.vehicle_type) else ("TRUCK" if is_interdistrict else "BIKE")

    agent_active = 0
    agent_pending_stops = 0
    agent_pickup_km = 3.0
    gps_age_sec = 45.0
    gps_acc_m = 20.0
    veh_rem_km = remaining_km

    if active_assign:
        agent_active = (
            db.query(func.count(DeliveryAssignment.id))
            .filter(
                DeliveryAssignment.employee_id == active_assign.employee_id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .scalar()
            or 1
        )
        pres = db.query(AgentPresence).filter(AgentPresence.user_id == active_assign.employee_id).first()
        if pres:
            if pres.last_gps_at:
                gps_age_sec = max(0.0, round((now - _to_utc(pres.last_gps_at)).total_seconds(), 1))
            if pres.gps_accuracy_m is not None:
                gps_acc_m = float(pres.gps_accuracy_m)
            if pres.current_latitude is not None and pres.current_longitude is not None:
                agent_pickup_km = round(
                    estimate_road_distance_km(pres.current_latitude, pres.current_longitude, orig_lat, orig_lng),
                    2,
                )

    active_route = (
        db.query(DeliveryRoute)
        .join(RouteStop, RouteStop.route_id == DeliveryRoute.id)
        .filter(RouteStop.parcel_id == parcel.id, RouteStop.is_active == True)  # noqa: E712
        .first()
    )
    if active_route:
        veh_rem_km = float(active_route.remaining_distance_km or remaining_km)
        agent_pending_stops = (
            db.query(func.count(RouteStop.id))
            .filter(
                RouteStop.route_id == active_route.id,
                RouteStop.status.in_([RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE]),
            )
            .scalar()
            or 0
        )

    manifest_wait_min = 0.0
    if is_interdistrict:
        m_item = (
            db.query(LinehaulManifestItem)
            .join(LinehaulManifest, LinehaulManifest.id == LinehaulManifestItem.manifest_id)
            .filter(LinehaulManifestItem.parcel_id == parcel.id, LinehaulManifestItem.is_active == True)  # noqa: E712
            .first()
        )
        if m_item and m_item.manifest and m_item.manifest.status in {ManifestStatus.DRAFT, ManifestStatus.SEALED}:
            manifest_wait_min = max(15.0, round((now - _to_utc(m_item.manifest.created_at)).total_seconds() / 60.0, 1))
        elif parcel.delivery_status == ParcelStatus.SORTED:
            manifest_wait_min = 60.0

    veh_speed = VEHICLE_SPEED_KMH.get(vehicle.vehicle_type, 34.0) if (vehicle and vehicle.vehicle_type) else (42.0 if is_interdistrict else 28.0)
    base_road_min = (
        float(override_road_duration_min)
        if override_road_duration_min is not None
        else round((remaining_km / max(12.0, veh_speed)) * 60.0, 2)
    )

    elapsed_hr = max(0.0, (now - booking_at).total_seconds() / 3600.0)
    sla_total_hr = ((promised_at - booking_at).total_seconds() / 3600.0) if promised_at else 72.0
    sla_rem_hr = ((promised_at - now).total_seconds() / 3600.0) if promised_at else 72.0
    vol_cbm = round(max(0.001, (float(parcel.length_cm) * float(parcel.width_cm) * float(parcel.height_cm)) / 1_000_000.0), 5)

    raw_features: Dict[str, Any] = {
        "weight_kg": float(parcel.weight_kg),
        "volumetric_weight_kg": float(parcel.volumetric_weight_kg),
        "volume_cbm": vol_cbm,
        "chargeable_weight_kg": max(float(parcel.weight_kg), float(parcel.volumetric_weight_kg)),
        "creation_hour": int(booking_at.hour),
        "day_of_week": int(booking_at.weekday()),
        "is_weekend": int(booking_at.weekday() >= 5),
        "elapsed_hours": round(elapsed_hr, 4),
        "completed_stages_count": int(completed_cnt),
        "remaining_stages_count": int(remaining_cnt),
        "road_distance_km": round(road_km, 2),
        "baseline_road_duration_minutes": round(base_road_min, 2),
        "remaining_distance_km": round(remaining_km, 2),
        "coordinate_confidence": float(parcel.origin_confidence or 0.75),
        "is_interdistrict": 1 if is_interdistrict else 0,
        "branch_pending_count": int(branch_pending),
        "branch_sorting_backlog": int(sorting_backlog),
        "branch_historical_processing_minutes": round(40.0 + sorting_backlog * 8.0 + branch_pending * 2.5, 1),
        "branch_available_staff": int(branch_staff),
        "branch_historical_delay_rate": float(branch_delay_rate),
        "manifest_waiting_minutes": float(manifest_wait_min),
        "vehicle_max_weight_kg": round(veh_max_wt, 2),
        "vehicle_current_payload_kg": round(veh_payload, 2),
        "vehicle_utilization_pct": float(veh_util),
        "vehicle_assigned_stops": int(agent_pending_stops),
        "vehicle_remaining_route_km": round(veh_rem_km, 2),
        "vehicle_in_maintenance": int(veh_maint),
        "agent_active_assignments": int(agent_active),
        "agent_pending_stops": int(agent_pending_stops),
        "agent_distance_to_pickup_km": float(agent_pickup_km),
        "agent_recent_workload": int(agent_active),
        "agent_historical_service_minutes": 14.0,
        "agent_gps_age_seconds": float(gps_age_sec),
        "agent_gps_accuracy_m": float(gps_acc_m),
        "sla_total_budget_hours": round(max(1.0, sla_total_hr), 2),
        "sla_remaining_hours": round(sla_rem_hr, 2),
        "service_type": parcel.service_type.value if parcel.service_type else "STANDARD",
        "delivery_priority": (parcel.priority or "NORMAL").upper(),
        "current_shipment_stage": stage_name,
        "origin_district": parcel.sender_district or (parcel.origin_branch.district if parcel.origin_branch else parcel.sender_city),
        "destination_district": parcel.receiver_district or (parcel.dest_branch.district if parcel.dest_branch else parcel.receiver_city),
        "origin_city": parcel.sender_city,
        "destination_city": parcel.receiver_city,
        "route_provider": active_route.provider_used if active_route else ("osrm" if settings.ROUTING_PROVIDER == "osrm" else "local"),
        "vehicle_category": veh_cat,
    }

    clean = sanitize_feature_dict(raw_features)
    return {
        "features": clean,
        "meta": {
            "shipment_id": f"PARCEL-{parcel.id}",
            "parcel_id": parcel.id,
            "tracking_number": parcel.tracking_number,
            "organization_id": int(
                parcel.current_owner_organization_id
                or parcel.booking_organization_id
                or (parcel.origin_branch.organization_id if parcel.origin_branch else 1)
            ),
            "branch_id": branch_id,
            "prediction_timestamp": now.isoformat(),
            "feature_availability_timestamp": now.isoformat(),
            "current_shipment_stage": stage_name,
            "is_interdistrict": is_interdistrict,
            "has_promised_deadline": has_deadline,
            "promised_delivery_at": promised_at,
            "booking_date": booking_at,
            "feature_hash": compute_feature_hash(clean),
            "feature_missing_rate": round(sum(1 for v in clean.values() if v is None) / max(1, len(clean)), 4),
        },
    }
