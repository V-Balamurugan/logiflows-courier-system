"""Route progress projection, accuracy-aware deviation detection, and automatic dynamic rerouting."""
from datetime import datetime, timedelta, timezone
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.enums import AlertSeverity, RouteAlertType, RouteStopStatus, VehicleType
from app.models.route import DeliveryRoute, RouteRevision, RouteStop
from app.models.telemetry import DriverLocation, RouteAlert
from app.services import geography_service
from app.services.broadcaster import route_event_broadcaster
from app.services.routing.base import STOP_SERVICE_MINUTES, VEHICLE_SPEED_KMH, Waypoint
from app.services.routing.engine import RoutingEngine
from app.services.routing.local import haversine_km
from app.services.routing.osrm import OSRMAdapter

IST_TZ = ZoneInfo("Asia/Kolkata")
DEFAULT_DEVIATION_THRESHOLD_M = 50.0
DEFAULT_CONSECUTIVE_OFF_ROUTE_REQUIRED = 3
DEFAULT_REROUTE_COOLDOWN_SECONDS = 25.0


def _to_xy_meters(lat: float, lng: float, ref_lat: float) -> Tuple[float, float]:
    """Local flat-earth projection around ref_lat for accurate short cross-track segment math."""
    x = lng * 111320.0 * max(0.2, math.cos(math.radians(ref_lat)))
    y = lat * 110540.0
    return x, y


def point_to_polyline_metrics(
    lat: float,
    lng: float,
    polyline: Sequence[Sequence[float]],
) -> Tuple[float, float, float]:
    """
    Project (lat, lng) onto a polyline and return:
    (min_cross_track_distance_m, distance_along_polyline_km, total_polyline_km).
    """
    if not polyline or len(polyline) < 2:
        if polyline and len(polyline) == 1:
            d_m = haversine_km(lat, lng, float(polyline[0][0]), float(polyline[0][1])) * 1000.0
            return d_m, 0.0, 0.0
        return 0.0, 0.0, 0.0

    best_dist_m = float("inf")
    cum_km = 0.0
    best_along_km = 0.0

    for i in range(len(polyline) - 1):
        lat1, lng1 = float(polyline[i][0]), float(polyline[i][1])
        lat2, lng2 = float(polyline[i + 1][0]), float(polyline[i + 1][1])
        seg_len_km = haversine_km(lat1, lng1, lat2, lng2)

        px, py = _to_xy_meters(lat, lng, lat1)
        ax, ay = _to_xy_meters(lat1, lng1, lat1)
        bx, by = _to_xy_meters(lat2, lng2, lat1)
        dx, dy = bx - ax, by - ay
        seg_sq = dx * dx + dy * dy
        if seg_sq <= 1e-9:
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_sq))

        proj_x = ax + t * dx
        proj_y = ay + t * dy
        dist_m = math.hypot(px - proj_x, py - proj_y)
        if dist_m < best_dist_m:
            best_dist_m = dist_m
            best_along_km = cum_km + t * seg_len_km

        cum_km += seg_len_km

    return round(best_dist_m, 2), round(best_along_km, 3), round(cum_km, 3)


def evaluate_deviation_and_maybe_reroute(
    db: Session,
    route: DeliveryRoute,
    lat: float,
    lng: float,
    accuracy_m: Optional[float],
    polyline: Sequence[Sequence[float]],
    speed_kmh: Optional[float] = None,
    auto_reroute: bool = True,
    provider: str = "osrm",
    osrm_adapter: Optional[OSRMAdapter] = None,
) -> Dict[str, Any]:
    """
    Noise-tolerant route deviation evaluator.
    Requires consecutive off-route readings above accuracy-adjusted threshold before triggering reroute.
    """
    now = datetime.now(timezone.utc)
    cross_track_m, travelled_km, total_poly_km = point_to_polyline_metrics(lat, lng, polyline)
    if total_poly_km > 0:
        route.distance_travelled_km = travelled_km

    # Dynamic accuracy-adjusted deviation threshold (suppress GPS noise spikes)
    acc = float(accuracy_m or 15.0)
    if acc > 120.0:
        # Very coarse / unreliable GPS fix: do not increment deviation counter
        return {
            "cross_track_distance_m": cross_track_m,
            "distance_travelled_km": float(route.distance_travelled_km or 0.0),
            "deviation_detected": False,
            "reroute_triggered": False,
            "reroute_status": "SUPPRESSED_POOR_GPS_ACCURACY",
        }

    # Allow wider margin at highway speeds or with moderate GPS uncertainty
    speed_margin = 15.0 if (speed_kmh or 0.0) >= 60.0 else 0.0
    threshold_m = max(DEFAULT_DEVIATION_THRESHOLD_M, acc * 1.5 + speed_margin)
    is_off = len(polyline) >= 2 and cross_track_m > threshold_m

    if is_off:
        route.consecutive_off_route_count = int(route.consecutive_off_route_count or 0) + 1
        route.deviation_status = "OFF_ROUTE_SUSPECTED"
    else:
        route.consecutive_off_route_count = 0
        route.deviation_status = "ON_ROUTE"
        return {
            "cross_track_distance_m": cross_track_m,
            "distance_travelled_km": float(route.distance_travelled_km or 0.0),
            "deviation_detected": False,
            "reroute_triggered": False,
            "reroute_status": "ON_ROUTE",
        }

    # Raise OFF_ROUTE alert once threshold crossed significantly (>= 300m or confirmed deviation)
    if cross_track_m > 300.0 or route.consecutive_off_route_count >= DEFAULT_CONSECUTIVE_OFF_ROUTE_REQUIRED:
        existing_off = (
            db.query(RouteAlert)
            .filter(
                RouteAlert.route_id == route.id,
                RouteAlert.alert_type == RouteAlertType.OFF_ROUTE,
                RouteAlert.is_resolved.is_(False),
            )
            .first()
        )
        if not existing_off:
            off_alert = RouteAlert(
                organization_id=route.organization_id,
                route_id=route.id,
                driver_id=route.driver_id,
                alert_type=RouteAlertType.OFF_ROUTE,
                severity=AlertSeverity.WARNING,
                message=f"Driver off planned route by {int(round(cross_track_m))}m",
                metadata_json=json.dumps({"distance_m": int(round(cross_track_m))}),
            )
            db.add(off_alert)
            route_event_broadcaster.broadcast(
                str(route.id),
                "ALERT_OFF_ROUTE",
                {"route_id": route.id, "distance_m": int(round(cross_track_m))},
                organization_id=route.organization_id,
            )

    deviation_confirmed = route.consecutive_off_route_count >= DEFAULT_CONSECUTIVE_OFF_ROUTE_REQUIRED
    if not deviation_confirmed:
        return {
            "cross_track_distance_m": cross_track_m,
            "distance_travelled_km": float(route.distance_travelled_km or 0.0),
            "deviation_detected": False,
            "reroute_triggered": False,
            "reroute_status": f"CONFIRMING_DEVIATION_{route.consecutive_off_route_count}_OF_{DEFAULT_CONSECUTIVE_OFF_ROUTE_REQUIRED}",
        }

    # Check rerouting cooldown
    if route.last_reroute_at:
        last_rr = route.last_reroute_at
        if last_rr.tzinfo is None:
            last_rr = last_rr.replace(tzinfo=timezone.utc)
        if (now - last_rr).total_seconds() < DEFAULT_REROUTE_COOLDOWN_SECONDS:
            route.deviation_status = "DEVIATION_COOLDOWN"
            return {
                "cross_track_distance_m": cross_track_m,
                "distance_travelled_km": float(route.distance_travelled_km or 0.0),
                "deviation_detected": True,
                "reroute_triggered": False,
                "reroute_status": "COOLDOWN_ACTIVE",
            }

    if not auto_reroute:
        route.deviation_status = "OFF_ROUTE_CONFIRMED"
        return {
            "cross_track_distance_m": cross_track_m,
            "distance_travelled_km": float(route.distance_travelled_km or 0.0),
            "deviation_detected": True,
            "reroute_triggered": False,
            "reroute_status": "AUTO_REROUTE_DISABLED",
        }

    # Execute dynamic reroute while preserving completed and locked stops
    rerouted, status_msg = execute_dynamic_reroute(
        db=db,
        route=route,
        origin_lat=lat,
        origin_lng=lng,
        reason=f"Automatic reroute after {route.consecutive_off_route_count} consecutive off-route observations ({int(round(cross_track_m))}m)",
        trigger_source="AUTO_DEVIATION",
        provider=provider,
        osrm_adapter=osrm_adapter,
    )
    return {
        "cross_track_distance_m": cross_track_m,
        "distance_travelled_km": float(route.distance_travelled_km or 0.0),
        "deviation_detected": True,
        "reroute_triggered": rerouted,
        "reroute_status": status_msg,
    }


def execute_dynamic_reroute(
    db: Session,
    route: DeliveryRoute,
    origin_lat: float,
    origin_lng: float,
    reason: str,
    trigger_source: str = "AUTO_DEVIATION",
    triggered_by_id: Optional[int] = None,
    provider: str = "osrm",
    osrm_adapter: Optional[OSRMAdapter] = None,
) -> Tuple[bool, str]:
    """
    Recalculate remaining road route from current vehicle GPS position,
    preserving completed/locked stops and saving an immutable RouteRevision.
    """
    now = datetime.now(timezone.utc)
    remaining_stops: List[RouteStop] = [
        s
        for s in sorted(route.stops, key=lambda x: x.sequence_order)
        if s.status in (RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED)
    ]
    if not remaining_stops:
        return False, "NO_REMAINING_STOPS"

    waypoints = [
        Waypoint(
            index=idx,
            latitude=float(stop.latitude),
            longitude=float(stop.longitude),
            label=stop.location_name,
            service_duration_min=float(stop.service_duration_min or STOP_SERVICE_MINUTES),
        )
        for idx, stop in enumerate(remaining_stops)
    ]

    veh_type = route.vehicle.vehicle_type if route.vehicle else VehicleType.VAN
    effective_osrm = osrm_adapter or OSRMAdapter(timeout_seconds=3.0, max_retries=0)
    try:
        plan = RoutingEngine.compute_route(
            start=(origin_lat, origin_lng),
            waypoints=waypoints,
            vehicle_type=veh_type,
            objective="MANUAL",
            provider=provider,
            return_to_hub=False,
            osrm_adapter=effective_osrm,
        )
    except Exception:
        route.deviation_status = "REROUTE_PROVIDER_UNAVAILABLE"
        return False, "ROUTING_PROVIDER_UNAVAILABLE"

    if not plan or float(plan.total_distance_m or 0.0) <= 0.0 and len(waypoints) > 0:
        route.deviation_status = "REROUTE_FAILED_PRESERVED"
        return False, "ROUTING_PROVIDER_UNAVAILABLE"

    new_dist_km = round(plan.total_distance_m / 1000.0, 2)
    new_eta_min = round(plan.total_duration_s / 60.0, 1)

    if plan.geometry and len(plan.geometry) >= 2:
        tn_ok, _ = geography_service.validate_geometry_in_tamil_nadu(plan.geometry)
        # Keep genuine TN compliance guard when origin is inside Tamil Nadu
        if geography_service.point_in_tamil_nadu(origin_lat, origin_lng) and not tn_ok:
            route.deviation_status = "REROUTE_TN_BOUNDARY_VIOLATION"
            return False, "REROUTE_EXITED_TAMIL_NADU"

    prev_geometry = route.route_geometry
    new_geom_json = json.dumps(plan.geometry) if plan.geometry else prev_geometry
    prev_dist = float(route.remaining_distance_km or route.total_distance_km or 0.0)
    prev_eta = float(route.remaining_duration_min or route.estimated_duration_min or 0.0)

    # Refresh turn-by-turn navigation steps toward next uncompleted stop
    try:
        from app.services.routing.alternatives import compute_alternative_road_routes

        first_stop = remaining_stops[0]
        alt_bundle = compute_alternative_road_routes(
            origin_lat,
            origin_lng,
            float(first_stop.latitude),
            float(first_stop.longitude),
            vehicle_type=veh_type,
            provider=provider,
            max_alternatives=3,
            osrm_adapter=effective_osrm,
            db=db,
        )
        route.navigation_steps_json = json.dumps(
            {
                "steps": (alt_bundle["alternatives"][0].get("steps") or []) if alt_bundle.get("alternatives") else [],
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
                    for a in (alt_bundle.get("alternatives") or [])
                ],
            }
        )
    except Exception:
        pass

    next_rev_num = (
        db.query(RouteRevision).filter(RouteRevision.route_id == route.id).count() + 1
    )
    revision = RouteRevision(
        route_id=route.id,
        revision_number=next_rev_num,
        previous_geometry=prev_geometry,
        updated_geometry=new_geom_json,
        recalculation_reason=reason[:255],
        trigger_source=trigger_source,
        previous_distance_km=prev_dist,
        updated_distance_km=new_dist_km,
        previous_eta_min=prev_eta,
        updated_eta_min=new_eta_min,
        created_by_id=triggered_by_id,
    )
    db.add(revision)

    if plan.geometry:
        route.route_geometry = new_geom_json
    route.remaining_distance_km = new_dist_km
    route.remaining_duration_min = new_eta_min
    route.current_eta_at = now + timedelta(minutes=new_eta_min)
    if route.original_eta_at:
        orig = route.original_eta_at
        if orig.tzinfo is None:
            orig = orig.replace(tzinfo=timezone.utc)
        route.eta_delay_minutes = round((route.current_eta_at - orig).total_seconds() / 60.0, 1)
    route.consecutive_off_route_count = 0
    route.last_reroute_at = now
    route.deviation_status = "REROUTED"
    route.eta_source = f"REROUTED_{plan.provider_used.upper()}"
    route.eta_calculated_at = now

    # Resolve open off-route alert automatically after successful reroute
    open_alerts = (
        db.query(RouteAlert)
        .filter(
            RouteAlert.route_id == route.id,
            RouteAlert.alert_type == RouteAlertType.OFF_ROUTE,
            RouteAlert.is_resolved.is_(False),
        )
        .all()
    )
    for al in open_alerts:
        al.is_resolved = True
        al.resolved_at = now

    route_event_broadcaster.broadcast(
        str(route.id),
        "ROUTE_REROUTED",
        {
            "route_id": route.id,
            "revision_number": next_rev_num,
            "reason": reason,
            "remaining_distance_km": new_dist_km,
            "remaining_duration_min": new_eta_min,
            "provider_used": plan.provider_used,
            "current_eta_ist": format_ist_iso(route.current_eta_at),
        },
        organization_id=route.organization_id,
    )
    return True, "REROUTED_SUCCESS"


def format_ist_iso(dt: Optional[datetime]) -> Optional[str]:
    """Convert UTC timestamp into Asia/Kolkata (IST) ISO string for India UI presentation."""
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST_TZ).isoformat()


def _cardinal_bearing(lat1: float, lng1: float, lat2: float, lng2: float) -> str:
    d_lng = math.radians(lng2 - lng1)
    r_lat1 = math.radians(lat1)
    r_lat2 = math.radians(lat2)
    x = math.sin(d_lng) * math.cos(r_lat2)
    y = math.cos(r_lat1) * math.sin(r_lat2) - math.sin(r_lat1) * math.cos(r_lat2) * math.cos(d_lng)
    deg = (math.degrees(math.atan2(x, y)) + 360.0) % 360.0
    dirs = ["North", "Northeast", "East", "Southeast", "South", "Southwest", "West", "Northwest"]
    return dirs[int((deg + 22.5) // 45) % 8]


def compute_navigation_progress(
    route: DeliveryRoute,
    lat: Optional[float],
    lng: Optional[float],
) -> Dict[str, Any]:
    """Resolve current heading instruction, next turn maneuver, and route progress percentage."""
    steps: List[Dict[str, Any]] = []
    if route.navigation_steps_json:
        try:
            parsed = json.loads(route.navigation_steps_json)
            if isinstance(parsed, dict):
                steps = parsed.get("steps") or []
            elif isinstance(parsed, list):
                steps = parsed
        except Exception:
            steps = []

    total_km = max(0.0, float(route.total_distance_km or 0.0))
    travelled_km = max(0.0, float(route.distance_travelled_km or 0.0))
    progress_pct = round(min(100.0, (travelled_km / total_km) * 100.0), 1) if total_km > 0.05 else 0.0

    remaining_stops = [
        s for s in sorted(route.stops, key=lambda x: x.sequence_order)
        if s.status in (RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED)
    ]
    next_stop = remaining_stops[0] if remaining_stops else None

    if lat is not None and lng is not None and next_stop is not None:
        heading_dir = _cardinal_bearing(float(lat), float(lng), float(next_stop.latitude), float(next_stop.longitude))
        current_direction = f"Head {heading_dir} toward {next_stop.location_name}"
    elif next_stop is not None:
        current_direction = f"Proceed toward {next_stop.location_name}"
    else:
        current_direction = "Navigation complete"

    next_turn_instruction = current_direction
    distance_to_next_turn_m: Optional[float] = None
    if steps:
        # Select first upcoming non-depart step if available, otherwise first step
        chosen_step = next((st for st in steps[1:] if st.get("instruction")), steps[0])
        next_turn_instruction = str(chosen_step.get("instruction") or current_direction)
        if lat is not None and lng is not None and isinstance(chosen_step.get("location"), list) and len(chosen_step["location"]) >= 2:
            distance_to_next_turn_m = round(
                haversine_km(float(lat), float(lng), float(chosen_step["location"][0]), float(chosen_step["location"][1])) * 1000.0,
                1,
            )
        elif chosen_step.get("distance_m") is not None:
            distance_to_next_turn_m = round(float(chosen_step["distance_m"]), 1)
    elif lat is not None and lng is not None and next_stop is not None:
        distance_to_next_turn_m = round(
            haversine_km(float(lat), float(lng), float(next_stop.latitude), float(next_stop.longitude)) * 1000.0,
            1,
        )

    return {
        "current_direction": current_direction,
        "next_turn_instruction": next_turn_instruction,
        "distance_to_next_turn_m": distance_to_next_turn_m,
        "route_progress_pct": progress_pct,
    }
