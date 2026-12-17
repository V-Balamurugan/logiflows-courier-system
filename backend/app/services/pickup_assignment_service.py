"""Rapido-style automatic nearby pickup assignment, geofence verification, and auto-switch workflow."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.dispatch_network import (
    AgentPresence,
    AssignmentOffer,
    GeofenceEvent,
    PickupRequest,
    ShipmentJourney,
    ShipmentLeg,
)
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    ParcelStatus,
    ScanType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.parcel import Parcel
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.custody import CustodyScanRequest
from app.services.custody_service import CustodyService
from app.services.geography_service import point_in_tamil_nadu
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.routing.base import VEHICLE_SPEED_KMH, validate_lat_lng
from app.services.routing.local import estimate_road_distance_km, haversine_km
from app.services.routing.osrm import OSRMAdapter
from app.services.service_area_service import ServiceAreaService

SEARCH_RADII_KM: Tuple[float, ...] = (2.0, 5.0, 10.0, 20.0)
ARRIVAL_GEOFENCE_RADIUS_M = 75.0
ROUTE_DEVIATION_THRESHOLD_M = 50.0
DEFAULT_OFFER_TTL_SECONDS = 30
GPS_STALE_MINUTES = 120


def mask_phone_number(phone: Optional[str]) -> str:
    if not phone:
        return "Hidden until accepted"
    clean = phone.strip()
    if len(clean) <= 4:
        return "****"
    return f"{'*' * max(4, len(clean) - 4)}{clean[-4:]}"


def mask_street_address(address: Optional[str], city: Optional[str]) -> str:
    if not address:
        return city or "Locality masked until offer accepted"
    parts = [p.strip() for p in address.split(",") if p.strip()]
    tail = ", ".join(parts[-2:]) if len(parts) >= 2 else parts[-1]
    return f"Near {tail}" + (f", {city}" if city and city.lower() not in tail.lower() else "")


def _point_to_polyline_min_distance_m(lat: float, lng: float, geometry: Sequence[Sequence[float]]) -> float:
    """Compute approximate minimum distance in meters from GPS point to route polyline vertices."""
    if not geometry:
        return 0.0
    best_km = float("inf")
    for pt in geometry:
        if len(pt) >= 2:
            d = haversine_km(lat, lng, float(pt[0]), float(pt[1]))
            if d < best_km:
                best_km = d
    return round(best_km * 1000.0, 1) if math.isfinite(best_km) else 0.0


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class PickupAssignmentService:
    """Handles agent online/GPS state, nearby search, 30s Rapido offers, atomic accept lock, and geofence auto-switch."""

    @staticmethod
    def serialize_presence(p: AgentPresence, user: Optional[User] = None, vehicle: Optional[Vehicle] = None) -> Dict[str, Any]:
        u = user or p.agent
        v = vehicle or p.vehicle
        return {
            "agent_id": p.user_id,
            "agent_name": u.full_name if u else f"Agent #{p.user_id}",
            "organization_id": p.organization_id,
            "branch_id": p.branch_id,
            "vehicle_id": p.vehicle_id,
            "vehicle_number": v.vehicle_number if v else None,
            "vehicle_type": v.vehicle_type.value if v and v.vehicle_type else None,
            "is_online": p.is_online,
            "is_available": p.is_available,
            "auto_accept_dedicated": p.auto_accept_dedicated,
            "current_latitude": p.current_latitude,
            "current_longitude": p.current_longitude,
            "gps_accuracy_m": p.gps_accuracy_m,
            "heading_deg": p.heading_deg,
            "speed_kmh": p.speed_kmh,
            "last_gps_at": p.last_gps_at.isoformat() if p.last_gps_at else None,
            "active_task_count": p.active_task_count,
            "max_concurrent_tasks": p.max_concurrent_tasks,
            "reliability_score": p.reliability_score,
            "is_simulated": p.is_simulated,
        }

    @classmethod
    def update_agent_availability(
        cls,
        db: Session,
        agent_user: User,
        is_online: bool,
        is_available: Optional[bool] = None,
        auto_accept_dedicated: Optional[bool] = None,
        vehicle_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> AgentPresence:
        if not agent_user.organization_id:
            raise HTTPException(status_code=400, detail="Agent must belong to a courier organization")

        presence = db.query(AgentPresence).filter(AgentPresence.user_id == agent_user.id).first()
        resolved_branch_id = branch_id or (presence.branch_id if presence else None) or agent_user.branch_id
        resolved_vehicle_id = vehicle_id or (presence.vehicle_id if presence else None)
        if not resolved_vehicle_id and resolved_branch_id:
            veh = (
                db.query(Vehicle)
                .filter(
                    Vehicle.branch_id == resolved_branch_id,
                    Vehicle.is_active == True,
                )
                .order_by(Vehicle.id.asc())
                .first()
            )
            if veh:
                resolved_vehicle_id = veh.id

        # Default coords from branch if agent doesn't pass GPS yet
        lat, lng = latitude, longitude
        if (lat is not None or lng is not None) and (lat is None or lng is None):
            raise HTTPException(status_code=422, detail="Both latitude and longitude must be provided together")
        if lat is not None and lng is not None:
            from app.services.regional_service import RegionalActivationService

            lat, lng = validate_lat_lng(lat, lng, "Agent location")
            RegionalActivationService.ensure_point_in_serviceable_region(
                db, lat, lng, role_label="Agent location"
            )
        elif presence is None and resolved_branch_id:
            b = db.query(Branch).filter(Branch.id == resolved_branch_id).first()
            if b and b.latitude is not None and b.longitude is not None:
                lat, lng = float(b.latitude), float(b.longitude)

        now = datetime.now(timezone.utc)
        if presence is None:
            presence = AgentPresence(
                organization_id=agent_user.organization_id,
                user_id=agent_user.id,
                branch_id=resolved_branch_id,
                vehicle_id=resolved_vehicle_id,
                is_online=is_online,
                is_available=(is_available if is_available is not None else is_online),
                auto_accept_dedicated=bool(auto_accept_dedicated) if auto_accept_dedicated is not None else False,
                current_latitude=lat,
                current_longitude=lng,
                last_gps_at=now if lat is not None else None,
            )
            db.add(presence)
        else:
            presence.is_online = is_online
            presence.is_available = (
                is_available
                if is_available is not None
                else (is_online and presence.active_task_count < presence.max_concurrent_tasks)
            )
            if auto_accept_dedicated is not None:
                presence.auto_accept_dedicated = auto_accept_dedicated
            if resolved_branch_id is not None:
                presence.branch_id = resolved_branch_id
            if resolved_vehicle_id is not None:
                presence.vehicle_id = resolved_vehicle_id
            if lat is not None and lng is not None:
                presence.current_latitude = lat
                presence.current_longitude = lng
                presence.last_gps_at = now

        db.commit()
        db.refresh(presence)
        return presence

    @classmethod
    def update_agent_location(
        cls,
        db: Session,
        agent_user: User,
        latitude: float,
        longitude: float,
        gps_accuracy_m: float = 15.0,
        heading_deg: Optional[float] = None,
        speed_kmh: Optional[float] = None,
        is_simulated: bool = False,
    ) -> Dict[str, Any]:
        from app.services.regional_service import RegionalActivationService

        lat, lng = validate_lat_lng(latitude, longitude, "Agent GPS coordinate")
        RegionalActivationService.ensure_point_in_serviceable_region(
            db, lat, lng, role_label="Agent GPS coordinate"
        )

        presence = db.query(AgentPresence).filter(AgentPresence.user_id == agent_user.id).first()
        now = datetime.now(timezone.utc)
        if presence is None:
            if not agent_user.organization_id:
                raise HTTPException(status_code=400, detail="Agent has no assigned organization")
            presence = AgentPresence(
                organization_id=agent_user.organization_id,
                user_id=agent_user.id,
                branch_id=agent_user.branch_id,
                is_online=True,
                is_available=True,
                current_latitude=lat,
                current_longitude=lng,
                gps_accuracy_m=gps_accuracy_m,
                heading_deg=heading_deg,
                speed_kmh=speed_kmh,
                last_gps_at=now,
                is_simulated=is_simulated,
            )
            db.add(presence)
        else:
            presence.current_latitude = lat
            presence.current_longitude = lng
            presence.gps_accuracy_m = gps_accuracy_m
            presence.heading_deg = heading_deg
            presence.speed_kmh = speed_kmh
            presence.last_gps_at = now
            presence.is_simulated = is_simulated

        # Evaluate active pickup geofences (75m arrival) and leg deviation (>50m)
        triggered_geofences: List[Dict[str, Any]] = []
        deviation_alerts: List[Dict[str, Any]] = []

        active_pickups = (
            db.query(PickupRequest)
            .filter(
                PickupRequest.assigned_agent_id == agent_user.id,
                PickupRequest.status.in_(["ACCEPTED", "EN_ROUTE_TO_SENDER", "PICKED_UP", "EN_ROUTE_TO_BRANCH"]),
            )
            .all()
        )
        for pr in active_pickups:
            if pr.status in {"ACCEPTED", "EN_ROUTE_TO_SENDER"}:
                dist_m = round(haversine_km(lat, lng, pr.sender_latitude, pr.sender_longitude) * 1000.0, 1)
                if dist_m <= ARRIVAL_GEOFENCE_RADIUS_M:
                    evt = GeofenceEvent(
                        organization_id=pr.organization_id,
                        parcel_id=pr.parcel_id,
                        pickup_request_id=pr.id,
                        agent_id=agent_user.id,
                        event_type="ARRIVED_AT_SENDER_GEOFENCE",
                        latitude=lat,
                        longitude=lng,
                        distance_to_target_m=dist_m,
                        geofence_radius_m=ARRIVAL_GEOFENCE_RADIUS_M,
                    )
                    db.add(evt)
                    triggered_geofences.append(
                        {"event_type": "ARRIVED_AT_SENDER_GEOFENCE", "parcel_id": pr.parcel_id, "distance_m": dist_m}
                    )
            elif pr.status in {"PICKED_UP", "EN_ROUTE_TO_BRANCH"} and pr.selected_branch_id:
                branch = db.query(Branch).filter(Branch.id == pr.selected_branch_id).first()
                if branch and branch.latitude is not None and branch.longitude is not None:
                    dist_m = round(haversine_km(lat, lng, float(branch.latitude), float(branch.longitude)) * 1000.0, 1)
                    if dist_m <= ARRIVAL_GEOFENCE_RADIUS_M:
                        evt = GeofenceEvent(
                            organization_id=pr.organization_id,
                            parcel_id=pr.parcel_id,
                            pickup_request_id=pr.id,
                            agent_id=agent_user.id,
                            event_type="ARRIVED_AT_ORIGIN_BRANCH_GEOFENCE",
                            latitude=lat,
                            longitude=lng,
                            distance_to_target_m=dist_m,
                            geofence_radius_m=ARRIVAL_GEOFENCE_RADIUS_M,
                        )
                        db.add(evt)
                        triggered_geofences.append(
                            {
                                "event_type": "ARRIVED_AT_ORIGIN_BRANCH_GEOFENCE",
                                "parcel_id": pr.parcel_id,
                                "distance_m": dist_m,
                            }
                        )

            # Check active ShipmentLeg geometry deviation (> 50m)
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == pr.parcel_id).first()
            if journey:
                active_leg = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.status == "IN_PROGRESS")
                    .first()
                )
                if active_leg and active_leg.alternatives_json:
                    try:
                        alts = json.loads(active_leg.alternatives_json)
                        sel = next(
                            (a for a in alts if a.get("alternative_id") == active_leg.selected_alternative_id),
                            alts[0] if alts else None,
                        )
                        if sel and sel.get("geometry"):
                            off_m = _point_to_polyline_min_distance_m(lat, lng, sel["geometry"])
                            if off_m > ROUTE_DEVIATION_THRESHOLD_M:
                                # Recompute fresh route segment while keeping completed legs intact
                                if active_leg.dest_lat is not None and active_leg.dest_lng is not None:
                                    reroute = compute_alternative_road_routes(
                                        lat, lng, active_leg.dest_lat, active_leg.dest_lng, max_alternatives=3
                                    )
                                    active_leg.alternatives_json = json.dumps(reroute["alternatives"])
                                    active_leg.selected_alternative_id = reroute["selected_alternative_id"]
                                    if reroute["alternatives"]:
                                        active_leg.estimated_distance_km = reroute["alternatives"][0]["distance_km"]
                                        active_leg.estimated_duration_min = reroute["alternatives"][0]["duration_min"]
                                    deviation_alerts.append(
                                        {
                                            "leg_id": active_leg.id,
                                            "leg_type": active_leg.leg_type,
                                            "deviation_m": off_m,
                                            "rerouted": True,
                                            "new_alternatives_count": reroute["alternatives_count"],
                                        }
                                    )
                    except Exception:
                        pass

        db.commit()
        db.refresh(presence)
        return {
            "presence": cls.serialize_presence(presence),
            "triggered_geofences": triggered_geofences,
            "deviation_alerts": deviation_alerts,
        }

    @classmethod
    def find_nearby_agents(
        cls,
        db: Session,
        organization_id: int,
        target_lat: float,
        target_lng: float,
        weight_kg: float = 1.0,
        branch_lat: Optional[float] = None,
        branch_lng: Optional[float] = None,
        exclude_agent_ids: Optional[Sequence[int]] = None,
        osrm_adapter: Optional[OSRMAdapter] = None,
    ) -> Dict[str, Any]:
        """Search expanding radii (2 -> 5 -> 10 -> 20 km) and score candidates by 50/20/15/10/5 weights."""
        excluded_set = set(exclude_agent_ids or [])
        now = datetime.now(timezone.utc)
        presences = (
            db.query(AgentPresence)
            .filter(AgentPresence.organization_id == organization_id)
            .all()
        )
        sender_to_branch_km = (
            round(estimate_road_distance_km(target_lat, target_lng, branch_lat, branch_lng), 2)
            if branch_lat is not None and branch_lng is not None
            else 4.0
        )
        sender_to_branch_min = round((sender_to_branch_km / 30.0) * 60.0, 1)

        excluded_audit: List[Dict[str, Any]] = []
        pool: List[Tuple[AgentPresence, Optional[Vehicle], float, float]] = []

        for p in presences:
            user = db.query(User).filter(User.id == p.user_id).first()
            if not user or not user.is_active or user.role != UserRole.DELIVERY_AGENT:
                continue
            vehicle = db.query(Vehicle).filter(Vehicle.id == p.vehicle_id).first() if p.vehicle_id else None

            if p.user_id in excluded_set:
                excluded_audit.append({"agent_id": p.user_id, "exclusion_reason": "Already declined or timed out"})
                continue
            if not p.is_online:
                excluded_audit.append({"agent_id": p.user_id, "exclusion_reason": "Agent is OFFLINE"})
                continue
            if not p.is_available or p.active_task_count >= p.max_concurrent_tasks:
                excluded_audit.append({"agent_id": p.user_id, "exclusion_reason": "Agent at max concurrent workload"})
                continue
            if p.current_latitude is None or p.current_longitude is None:
                excluded_audit.append({"agent_id": p.user_id, "exclusion_reason": "No GPS coordinate available"})
                continue
            gps_ts = _ensure_utc(p.last_gps_at)
            if gps_ts is not None and (now - gps_ts).total_seconds() > GPS_STALE_MINUTES * 60:
                excluded_audit.append({"agent_id": p.user_id, "exclusion_reason": "GPS telemetry stale"})
                continue
            if vehicle and vehicle.max_weight_kg and weight_kg > float(vehicle.max_weight_kg):
                excluded_audit.append(
                    {
                        "agent_id": p.user_id,
                        "exclusion_reason": f"Payload {weight_kg} kg exceeds vehicle capacity {vehicle.max_weight_kg} kg",
                    }
                )
                continue

            straight_km = haversine_km(float(p.current_latitude), float(p.current_longitude), target_lat, target_lng)
            pool.append((p, vehicle, straight_km, sender_to_branch_min))

        # Expanding concentric search rings: 2km -> 5km -> 10km -> 20km
        selected_ring: Optional[float] = None
        ring_candidates: List[Tuple[AgentPresence, Optional[Vehicle], float, float]] = []
        for r_km in SEARCH_RADII_KM:
            inside_ring = [item for item in pool if item[2] <= r_km]
            if inside_ring:
                selected_ring = r_km
                ring_candidates = inside_ring
                break

        if not ring_candidates:
            for p, _, straight_km, _ in pool:
                excluded_audit.append(
                    {
                        "agent_id": p.user_id,
                        "exclusion_reason": f"Outside max {SEARCH_RADII_KM[-1]} km search radius ({straight_km:.1f} km away)",
                    }
                )
            return {
                "search_radius_km": SEARCH_RADII_KM[-1],
                "candidates": [],
                "excluded": excluded_audit,
                "eta_source": "NONE",
            }

        # Try OSRM road ETA matrix for top 10 closest ring candidates
        ring_candidates.sort(key=lambda item: item[2])
        shortlisted = ring_candidates[:10]
        road_etas_min: Dict[int, Tuple[float, float]] = {}
        eta_source = "ROAD_ESTIMATE"
        try:
            adapter = osrm_adapter or OSRMAdapter()
            pts = [(target_lat, target_lng)] + [
                (float(p.current_latitude), float(p.current_longitude)) for p, _, _, _ in shortlisted
            ]
            matrix = adapter.compute_distance_duration_matrix(pts)
            if matrix is not None:
                dists_m, durs_s = matrix
                eta_source = "OSRM_TABLE"
                for idx, (p, _, _, _) in enumerate(shortlisted):
                    dist_m = dists_m[idx + 1][0]
                    dur_s = durs_s[idx + 1][0]
                    road_etas_min[p.user_id] = (round(dist_m / 1000.0, 2), round(dur_s / 60.0, 1))
        except Exception:
            pass

        scored_candidates: List[Dict[str, Any]] = []
        for p, vehicle, straight_km, s2b_min in shortlisted:
            v_type = vehicle.vehicle_type if vehicle and vehicle.vehicle_type else VehicleType.BIKE
            speed = VEHICLE_SPEED_KMH.get(v_type, 28.0)
            if p.user_id in road_etas_min:
                road_km, pickup_eta_min = road_etas_min[p.user_id]
            else:
                road_km = round(max(0.2, estimate_road_distance_km(float(p.current_latitude), float(p.current_longitude), target_lat, target_lng)), 2)
                pickup_eta_min = round((road_km / max(12.0, speed)) * 60.0, 1)

            f_pickup = max(0.0, 1.0 - min(pickup_eta_min, 60.0) / 60.0)
            f_branch = max(0.0, 1.0 - min(s2b_min, 90.0) / 90.0)
            f_workload = max(0.0, 1.0 - (p.active_task_count / float(max(1, p.max_concurrent_tasks))))
            max_cap = float(vehicle.max_weight_kg) if (vehicle and vehicle.max_weight_kg) else 25.0
            f_capacity = max(0.0, min(1.0, (max_cap - weight_kg) / max(1.0, max_cap)))
            f_reliability = max(0.0, min(1.0, float(p.reliability_score)))

            score = round(
                (0.50 * f_pickup + 0.20 * f_branch + 0.15 * f_workload + 0.10 * f_capacity + 0.05 * f_reliability) * 100.0,
                2,
            )
            u = db.query(User).filter(User.id == p.user_id).first()
            scored_candidates.append(
                {
                    "agent_id": p.user_id,
                    "agent_name": u.full_name if u else f"Agent #{p.user_id}",
                    "vehicle_id": p.vehicle_id,
                    "vehicle_number": vehicle.vehicle_number if vehicle else None,
                    "vehicle_type": v_type.value,
                    "auto_accept_dedicated": p.auto_accept_dedicated,
                    "score": score,
                    "distance_km": road_km,
                    "pickup_eta_min": pickup_eta_min,
                    "sender_to_branch_min": s2b_min,
                    "workload_score": round(f_workload, 3),
                    "capacity_score": round(f_capacity, 3),
                    "reliability_score": round(f_reliability, 3),
                    "score_breakdown": {
                        "pickup_eta_weight_50": round(0.50 * f_pickup * 100.0, 2),
                        "sender_to_branch_weight_20": round(0.20 * f_branch * 100.0, 2),
                        "workload_weight_15": round(0.15 * f_workload * 100.0, 2),
                        "capacity_weight_10": round(0.10 * f_capacity * 100.0, 2),
                        "reliability_weight_5": round(0.05 * f_reliability * 100.0, 2),
                    },
                    "latitude": p.current_latitude,
                    "longitude": p.current_longitude,
                }
            )

        scored_candidates.sort(key=lambda c: (-c["score"], c["pickup_eta_min"]))
        return {
            "search_radius_km": selected_ring or SEARCH_RADII_KM[-1],
            "candidates": scored_candidates,
            "excluded": excluded_audit,
            "eta_source": eta_source,
        }

    @classmethod
    def serialize_offer_for_user(
        cls,
        db: Session,
        offer: AssignmentOffer,
        viewer: User,
    ) -> Dict[str, Any]:
        """Mask sender contact/address PII while offer is OFFERED; reveal full details once ACCEPTED."""
        parcel = db.query(Parcel).filter(Parcel.id == offer.parcel_id).first()
        pr = db.query(PickupRequest).filter(PickupRequest.id == offer.pickup_request_id).first() if offer.pickup_request_id else None
        branch = db.query(Branch).filter(Branch.id == pr.selected_branch_id).first() if (pr and pr.selected_branch_id) else None
        is_accepted = offer.status in {"ACCEPTED", "COMPLETED"}
        is_dispatcher = viewer.role in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}
        reveal_pii = is_accepted or is_dispatcher

        now = datetime.now(timezone.utc)
        exp = _ensure_utc(offer.expires_at)
        seconds_remaining = max(0, int((exp - now).total_seconds())) if exp and offer.status == "OFFERED" else 0

        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == offer.parcel_id).first()
        active_leg = None
        if journey:
            active_leg = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.status == "IN_PROGRESS")
                .order_by(ShipmentLeg.sequence_order.asc())
                .first()
            )
            if active_leg is None:
                active_leg = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id)
                    .order_by(ShipmentLeg.sequence_order.asc())
                    .first()
                )

        alternatives = []
        if active_leg and active_leg.alternatives_json:
            try:
                alternatives = json.loads(active_leg.alternatives_json)
            except Exception:
                alternatives = []

        return {
            "offer_id": offer.id,
            "pickup_request_id": offer.pickup_request_id,
            "parcel_id": offer.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "offer_type": offer.offer_type,
            "status": offer.status,
            "pickup_status": pr.status if pr else None,
            "parcel_status": parcel.delivery_status.value if parcel else None,
            "agent_id": offer.agent_id,
            "vehicle_id": offer.vehicle_id,
            "score": offer.score,
            "pickup_eta_min": offer.pickup_eta_min,
            "sender_to_branch_min": offer.sender_to_branch_min,
            "distance_km": offer.distance_km,
            "expires_at": offer.expires_at.isoformat() if offer.expires_at else None,
            "seconds_remaining": seconds_remaining,
            "score_breakdown": json.loads(offer.score_breakdown_json) if offer.score_breakdown_json else {},
            "pii_masked": not reveal_pii,
            "sender_name": (parcel.sender_name if reveal_pii else "Consignor (masked)") if parcel else None,
            "sender_phone": (parcel.sender_phone if reveal_pii else mask_phone_number(parcel.sender_phone)) if parcel else None,
            "sender_address": (parcel.sender_address if reveal_pii else mask_street_address(parcel.sender_address, parcel.sender_city)) if parcel else None,
            "sender_city": parcel.sender_city if parcel else None,
            "sender_pincode": parcel.sender_pincode if parcel else None,
            "sender_latitude": pr.sender_latitude if pr else (parcel.origin_latitude if parcel else None),
            "sender_longitude": pr.sender_longitude if pr else (parcel.origin_longitude if parcel else None),
            "weight_kg": parcel.weight_kg if parcel else None,
            "special_instructions": parcel.special_instructions if parcel else None,
            "origin_branch": {
                "id": branch.id,
                "branch_name": branch.branch_name,
                "city": branch.city,
                "latitude": branch.latitude,
                "longitude": branch.longitude,
            }
            if branch
            else None,
            "active_navigation_leg": {
                "leg_id": active_leg.id,
                "leg_type": active_leg.leg_type,
                "source_label": active_leg.source_label,
                "source_lat": active_leg.source_lat,
                "source_lng": active_leg.source_lng,
                "dest_label": active_leg.dest_label,
                "dest_lat": active_leg.dest_lat,
                "dest_lng": active_leg.dest_lng,
                "selected_alternative_id": active_leg.selected_alternative_id,
                "alternatives": alternatives,
            }
            if active_leg
            else None,
        }

    @classmethod
    def expire_stale_offers(cls, db: Session, organization_id: Optional[int] = None) -> List[int]:
        """Sweep expired OFFERED offers and cascade them automatically."""
        now = datetime.now(timezone.utc)
        q = db.query(AssignmentOffer).filter(
            AssignmentOffer.status == "OFFERED",
            AssignmentOffer.expires_at.isnot(None),
            AssignmentOffer.expires_at < now,
        )
        if organization_id is not None:
            q = q.filter(AssignmentOffer.organization_id == organization_id)
        expired = q.all()
        cascaded_pickups: List[int] = []
        for offer in expired:
            cls.reject_or_expire_offer(db, offer.id, actor_user=None, reason="OFFER_TIMEOUT_30S", expired=True)
            if offer.pickup_request_id:
                cascaded_pickups.append(offer.pickup_request_id)
        return cascaded_pickups

    @classmethod
    def create_and_dispatch_pickup(
        cls,
        db: Session,
        parcel: Parcel,
        sender_lat: float,
        sender_lng: float,
        selected_branch: Optional[Branch] = None,
        branch_selection_reason: Optional[str] = None,
        branch_candidates: Optional[List[Dict[str, Any]]] = None,
        offer_ttl_seconds: int = DEFAULT_OFFER_TTL_SECONDS,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create PickupRequest (idempotently) and send first Rapido-style ranked offer."""
        org_id = (
            selected_branch.organization_id
            if selected_branch
            else (parcel.origin_branch.organization_id if parcel.origin_branch else None)
        )
        if org_id is None:
            raise HTTPException(status_code=400, detail="Organization context required for pickup dispatch")

        if idempotency_key:
            existing_idem = db.query(PickupRequest).filter(PickupRequest.idempotency_key == idempotency_key).first()
            if existing_idem:
                active_offer = (
                    db.query(AssignmentOffer)
                    .filter(
                        AssignmentOffer.pickup_request_id == existing_idem.id,
                        AssignmentOffer.status.in_(["OFFERED", "ACCEPTED"]),
                    )
                    .first()
                )
                return {"pickup_request": existing_idem, "offer": active_offer, "escalated": existing_idem.status == "ESCALATED_TO_DISPATCHER"}

        pr = db.query(PickupRequest).filter(PickupRequest.parcel_id == parcel.id).first()
        if selected_branch is None:
            branch_res = ServiceAreaService.select_nearest_branch(
                db=db,
                organization_id=org_id,
                sender_lat=sender_lat,
                sender_lng=sender_lng,
                pincode=parcel.sender_pincode,
                district=parcel.sender_district,
                weight_kg=parcel.weight_kg,
            )
            selected_branch = branch_res["selected_branch"]
            branch_selection_reason = branch_res["selection_reason"]
            branch_candidates = branch_res["candidates"]

        if pr is None:
            pr = PickupRequest(
                organization_id=org_id,
                parcel_id=parcel.id,
                selected_branch_id=selected_branch.id,
                branch_selection_reason=branch_selection_reason,
                branch_candidates_json=json.dumps(branch_candidates or []),
                sender_latitude=sender_lat,
                sender_longitude=sender_lng,
                pickup_window_start=parcel.pickup_window_start,
                pickup_window_end=parcel.pickup_window_end,
                status="REQUESTED",
                idempotency_key=idempotency_key,
            )
            db.add(pr)
            db.flush()

        # Check if offer already accepted or offered
        already_accepted = (
            db.query(AssignmentOffer)
            .filter(
                AssignmentOffer.parcel_id == parcel.id,
                AssignmentOffer.offer_type == "PICKUP",
                AssignmentOffer.status == "ACCEPTED",
            )
            .first()
        )
        if already_accepted:
            db.commit()
            return {"pickup_request": pr, "offer": already_accepted, "escalated": False}

        prior_excluded = [
            o.agent_id
            for o in db.query(AssignmentOffer)
            .filter(
                AssignmentOffer.pickup_request_id == pr.id,
                AssignmentOffer.status.in_(["REJECTED", "EXPIRED"]),
            )
            .all()
        ]
        nearby = cls.find_nearby_agents(
            db=db,
            organization_id=org_id,
            target_lat=sender_lat,
            target_lng=sender_lng,
            weight_kg=parcel.weight_kg,
            branch_lat=selected_branch.latitude,
            branch_lng=selected_branch.longitude,
            exclude_agent_ids=prior_excluded,
        )
        pr.current_search_radius_km = nearby["search_radius_km"]
        candidates = nearby["candidates"]
        if not candidates:
            pr.status = "ESCALATED_TO_DISPATCHER"
            pr.escalated_reason = (
                "No online available delivery agents within 20 km radius"
                if not prior_excluded
                else "All nearby agents declined or expired; dispatcher intervention required"
            )
            db.commit()
            db.refresh(pr)
            return {"pickup_request": pr, "offer": None, "escalated": True, "excluded": nearby["excluded"]}

        # Cancel any lingering stale OFFERED rows before issuing the next ranked offer
        stale_offered = (
            db.query(AssignmentOffer)
            .filter(AssignmentOffer.pickup_request_id == pr.id, AssignmentOffer.status == "OFFERED")
            .all()
        )
        for s in stale_offered:
            s.status = "SUPERSEDED"

        top = candidates[0]
        now = datetime.now(timezone.utc)
        offer = AssignmentOffer(
            organization_id=org_id,
            pickup_request_id=pr.id,
            parcel_id=parcel.id,
            agent_id=top["agent_id"],
            vehicle_id=top["vehicle_id"],
            offer_type="PICKUP",
            score=top["score"],
            pickup_eta_min=top["pickup_eta_min"],
            sender_to_branch_min=top["sender_to_branch_min"],
            workload_score=top["workload_score"],
            capacity_score=top["capacity_score"],
            reliability_score=top["reliability_score"],
            distance_km=top["distance_km"],
            score_breakdown_json=json.dumps(top["score_breakdown"]),
            status="OFFERED",
            expires_at=now + timedelta(seconds=offer_ttl_seconds),
        )
        db.add(offer)
        pr.status = "OFFERED"
        db.commit()
        db.refresh(offer)
        db.refresh(pr)

        if top.get("auto_accept_dedicated"):
            agent_user = db.query(User).filter(User.id == top["agent_id"]).first()
            if agent_user:
                return cls.accept_offer(db, offer.id, agent_user)

        return {"pickup_request": pr, "offer": offer, "escalated": False, "candidates": candidates}

    @classmethod
    def accept_offer(cls, db: Session, offer_id: int, agent_user: User) -> Dict[str, Any]:
        """Atomically accept an OFFERED assignment with double-accept optimistic concurrency + DB unique index guard."""
        offer = db.query(AssignmentOffer).filter(AssignmentOffer.id == offer_id).first()
        if not offer:
            raise HTTPException(status_code=404, detail="Assignment offer not found")

        is_admin = agent_user.role in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}
        if offer.agent_id != agent_user.id and not is_admin:
            raise HTTPException(status_code=403, detail="This offer belongs to a different delivery agent")

        now = datetime.now(timezone.utc)
        exp = _ensure_utc(offer.expires_at)
        if offer.status != "OFFERED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Offer is already '{offer.status}' and cannot be accepted.",
            )
        if exp and now > exp:
            cls.reject_or_expire_offer(db, offer.id, actor_user=None, reason="OFFER_EXPIRED", expired=True)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Offer acceptance window (30s) has expired and cascaded.",
            )

        # Atomic conditional update + DB partial unique index enforcement (uq_active_offer_parcel_type)
        try:
            res = db.execute(
                update(AssignmentOffer)
                .where(
                    AssignmentOffer.id == offer_id,
                    AssignmentOffer.status == "OFFERED",
                    AssignmentOffer.version_id == offer.version_id,
                )
                .values(
                    status="ACCEPTED",
                    responded_at=now,
                    version_id=offer.version_id + 1,
                )
            )
            if res.rowcount != 1:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Offer was already claimed concurrently.",
                )
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Parcel already has an active accepted assignment.",
            )

        db.refresh(offer)
        # Supersede any competing OFFERED rows on same parcel + offer_type
        db.execute(
            update(AssignmentOffer)
            .where(
                AssignmentOffer.parcel_id == offer.parcel_id,
                AssignmentOffer.offer_type == offer.offer_type,
                AssignmentOffer.id != offer.id,
                AssignmentOffer.status.in_(["OFFERED", "CANDIDATE"]),
            )
            .values(status="SUPERSEDED")
        )

        # Increment agent active task count
        presence = db.query(AgentPresence).filter(AgentPresence.user_id == offer.agent_id).first()
        if presence:
            presence.active_task_count = int(presence.active_task_count or 0) + 1
            presence.is_available = presence.active_task_count < presence.max_concurrent_tasks

        parcel = db.query(Parcel).filter(Parcel.id == offer.parcel_id).first()
        pr = db.query(PickupRequest).filter(PickupRequest.id == offer.pickup_request_id).first() if offer.pickup_request_id else None

        if offer.offer_type == "PICKUP":
            if pr:
                pr.status = "ACCEPTED"
                pr.assigned_agent_id = offer.agent_id
                pr.assigned_vehicle_id = offer.vehicle_id

            if parcel and parcel.delivery_status == ParcelStatus.BOOKED:
                parcel.delivery_status = ParcelStatus.PICKUP_SCHEDULED
                db.add(
                    TrackingHistory(
                        parcel_id=parcel.id,
                        from_status=ParcelStatus.BOOKED,
                        status=ParcelStatus.PICKUP_SCHEDULED,
                        source="RAPIDO_DISPATCH",
                        branch_id=pr.selected_branch_id if pr else parcel.origin_branch_id,
                        employee_id=offer.agent_id,
                        location_name=f"{parcel.sender_city} Doorstep Pickup",
                        latitude=pr.sender_latitude if pr else parcel.origin_latitude,
                        longitude=pr.sender_longitude if pr else parcel.origin_longitude,
                        remarks="Nearby pickup agent accepted Rapido dispatch offer and is en route to sender.",
                    )
                )

            # Create standard DeliveryAssignment record for interoperability with existing dispatch views
            existing_da = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == offer.parcel_id,
                    DeliveryAssignment.assignment_type == AssignmentType.PICKUP,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .first()
            )
            if not existing_da:
                db.add(
                    DeliveryAssignment(
                        parcel_id=offer.parcel_id,
                        employee_id=offer.agent_id,
                        vehicle_id=offer.vehicle_id,
                        assignment_type=AssignmentType.PICKUP,
                        status=AssignmentStatus.IN_PROGRESS,
                        notes="Rapido-style auto-assigned doorstep pickup",
                    )
                )

            # Activate Leg 1 (PICKUP_TO_SENDER) in ShipmentJourney with alternative road routes from agent -> sender
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == offer.parcel_id).first()
            if journey:
                leg1 = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "PICKUP_TO_SENDER")
                    .first()
                )
                if leg1:
                    src_lat = presence.current_latitude if (presence and presence.current_latitude) else (pr.sender_latitude if pr else 13.08)
                    src_lng = presence.current_longitude if (presence and presence.current_longitude) else (pr.sender_longitude if pr else 80.27)
                    dst_lat = pr.sender_latitude if pr else (parcel.origin_latitude or 13.08)
                    dst_lng = pr.sender_longitude if pr else (parcel.origin_longitude or 80.27)
                    alts = compute_alternative_road_routes(float(src_lat), float(src_lng), float(dst_lat), float(dst_lng), max_alternatives=3)
                    leg1.source_lat = float(src_lat)
                    leg1.source_lng = float(src_lng)
                    leg1.assigned_agent_id = offer.agent_id
                    leg1.assigned_vehicle_id = offer.vehicle_id
                    leg1.alternatives_json = json.dumps(alts["alternatives"])
                    leg1.selected_alternative_id = alts["selected_alternative_id"]
                    if alts["alternatives"]:
                        leg1.estimated_distance_km = alts["alternatives"][0]["distance_km"]
                        leg1.estimated_duration_min = alts["alternatives"][0]["duration_min"]
                    leg1.status = "IN_PROGRESS"
                    leg1.started_at = now
                journey.journey_status = "IN_PROGRESS"
                journey.current_leg_sequence = 1

        db.commit()
        db.refresh(offer)
        if pr:
            db.refresh(pr)
        return {"pickup_request": pr, "offer": offer, "escalated": pr.status == "ESCALATED_TO_DISPATCHER" if pr else False}

    @classmethod
    def reject_or_expire_offer(
        cls,
        db: Session,
        offer_id: int,
        actor_user: Optional[User] = None,
        reason: str = "Agent declined offer",
        expired: bool = False,
    ) -> Dict[str, Any]:
        offer = db.query(AssignmentOffer).filter(AssignmentOffer.id == offer_id).first()
        if not offer:
            raise HTTPException(status_code=404, detail="Offer not found")
        if actor_user and actor_user.role == UserRole.DELIVERY_AGENT and offer.agent_id != actor_user.id:
            raise HTTPException(status_code=403, detail="Unauthorized to reject another agent's offer")
        if offer.status != "OFFERED":
            return {"status": offer.status, "cascaded_offer": None, "escalated": False}

        now = datetime.now(timezone.utc)
        offer.status = "EXPIRED" if expired else "REJECTED"
        offer.responded_at = now
        offer.rejection_reason = reason

        pr = db.query(PickupRequest).filter(PickupRequest.id == offer.pickup_request_id).first() if offer.pickup_request_id else None
        parcel = db.query(Parcel).filter(Parcel.id == offer.parcel_id).first()
        if pr:
            pr.attempt_count = int(pr.attempt_count or 0) + 1
        db.commit()

        if pr and parcel and offer.offer_type == "PICKUP":
            branch = db.query(Branch).filter(Branch.id == pr.selected_branch_id).first() if pr.selected_branch_id else None
            return cls.create_and_dispatch_pickup(
                db=db,
                parcel=parcel,
                sender_lat=pr.sender_latitude,
                sender_lng=pr.sender_longitude,
                selected_branch=branch,
            )
        return {"status": offer.status, "cascaded_offer": None, "escalated": False}

    @classmethod
    def mark_arrived_at_sender(
        cls,
        db: Session,
        offer_id: int,
        agent_user: User,
        latitude: float,
        longitude: float,
        override_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        offer = db.query(AssignmentOffer).filter(AssignmentOffer.id == offer_id).first()
        if not offer or offer.status != "ACCEPTED":
            raise HTTPException(status_code=409, detail="No active ACCEPTED offer found")
        if offer.agent_id != agent_user.id and agent_user.role == UserRole.DELIVERY_AGENT:
            raise HTTPException(status_code=403, detail="Unauthorized offer action")

        pr = db.query(PickupRequest).filter(PickupRequest.id == offer.pickup_request_id).first()
        if not pr:
            raise HTTPException(status_code=404, detail="Pickup request missing")

        dist_m = round(haversine_km(latitude, longitude, pr.sender_latitude, pr.sender_longitude) * 1000.0, 1)
        if dist_m > ARRIVAL_GEOFENCE_RADIUS_M and not override_reason:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Geofence check failed: agent is {dist_m:.1f}m from sender pin (must be within {int(ARRIVAL_GEOFENCE_RADIUS_M)}m).",
            )

        now = datetime.now(timezone.utc)
        offer.arrived_at = now
        pr.status = "ARRIVED_AT_SENDER"
        db.add(
            GeofenceEvent(
                organization_id=pr.organization_id,
                parcel_id=pr.parcel_id,
                pickup_request_id=pr.id,
                agent_id=agent_user.id,
                event_type="ARRIVED_AT_SENDER",
                latitude=latitude,
                longitude=longitude,
                distance_to_target_m=dist_m,
                geofence_radius_m=ARRIVAL_GEOFENCE_RADIUS_M,
            )
        )
        db.commit()
        return {"pickup_status": pr.status, "distance_to_sender_m": dist_m, "geofence_verified": dist_m <= ARRIVAL_GEOFENCE_RADIUS_M}

    @classmethod
    def verify_and_pickup_parcel(
        cls,
        db: Session,
        offer_id: int,
        agent_user: User,
        scanned_code: str,
        actual_weight_kg: Optional[float] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify parcel QR/tracking, record chain-of-custody pickup, and auto-switch destination to Origin Branch."""
        offer = db.query(AssignmentOffer).filter(AssignmentOffer.id == offer_id).first()
        if not offer or offer.status != "ACCEPTED":
            raise HTTPException(status_code=409, detail="Offer must be ACCEPTED before parcel verification")
        if offer.agent_id != agent_user.id and agent_user.role == UserRole.DELIVERY_AGENT:
            raise HTTPException(status_code=403, detail="Unauthorized agent for offer")

        parcel = db.query(Parcel).filter(Parcel.id == offer.parcel_id).first()
        pr = db.query(PickupRequest).filter(PickupRequest.id == offer.pickup_request_id).first()
        if not parcel or not pr:
            raise HTTPException(status_code=404, detail="Parcel or pickup request not found")

        clean_scan = scanned_code.strip()
        if clean_scan != parcel.tracking_number and not clean_scan.startswith(f"LFQR.{parcel.tracking_number}."):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Scanned code does not match assigned parcel '{parcel.tracking_number}'.",
            )

        lat = latitude if latitude is not None else pr.sender_latitude
        lng = longitude if longitude is not None else pr.sender_longitude

        # Execute cryptographic custody scan -> PICKED_UP
        scan_note = notes or "Doorstep parcel QR & condition verified by pickup agent."
        if actual_weight_kg is not None:
            scan_note += f" Verified weight: {actual_weight_kg} kg."
        CustodyService.process_scan(
            db=db,
            current_user=agent_user,
            req=CustodyScanRequest(
                tracking_number=clean_scan,
                scan_type=ScanType.PICKUP_VERIFICATION,
                branch_id=pr.selected_branch_id or parcel.origin_branch_id,
                vehicle_id=offer.vehicle_id,
                latitude=lat,
                longitude=lng,
                notes=scan_note,
            ),
        )

        now = datetime.now(timezone.utc)
        offer.picked_up_at = now
        pr.status = "EN_ROUTE_TO_BRANCH"

        branch = db.query(Branch).filter(Branch.id == (pr.selected_branch_id or parcel.origin_branch_id)).first()
        branch_lat = float(branch.latitude) if (branch and branch.latitude is not None) else lat
        branch_lng = float(branch.longitude) if (branch and branch.longitude is not None) else lng

        # Complete Leg 1 and AUTOMATICALLY SWITCH ACTIVE NAVIGATION to Leg 2 (Origin Branch)
        alts = compute_alternative_road_routes(lat, lng, branch_lat, branch_lng, max_alternatives=3)
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        leg2_payload: Optional[Dict[str, Any]] = None
        if journey:
            leg1 = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "PICKUP_TO_SENDER")
                .first()
            )
            if leg1:
                leg1.status = "COMPLETED"
                leg1.completed_at = now
                if leg1.started_at:
                    started = _ensure_utc(leg1.started_at)
                    leg1.actual_duration_min = round(max(0.5, (now - started).total_seconds() / 60.0), 1)
            leg2 = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "PICKUP_TO_BRANCH")
                .first()
            )
            if leg2:
                leg2.source_lat = lat
                leg2.source_lng = lng
                leg2.assigned_agent_id = offer.agent_id
                leg2.assigned_vehicle_id = offer.vehicle_id
                leg2.alternatives_json = json.dumps(alts["alternatives"])
                leg2.selected_alternative_id = alts["selected_alternative_id"]
                if alts["alternatives"]:
                    leg2.estimated_distance_km = alts["alternatives"][0]["distance_km"]
                    leg2.estimated_duration_min = alts["alternatives"][0]["duration_min"]
                leg2.status = "IN_PROGRESS"
                leg2.started_at = now
                leg2_payload = {
                    "leg_id": leg2.id,
                    "leg_type": leg2.leg_type,
                    "dest_branch_id": branch.id if branch else None,
                    "dest_label": branch.branch_name if branch else "Origin Branch",
                    "dest_lat": branch_lat,
                    "dest_lng": branch_lng,
                    "selected_alternative_id": alts["selected_alternative_id"],
                    "alternatives": alts["alternatives"],
                }
            journey.current_leg_sequence = 2

        db.commit()
        return {
            "status": "PICKED_UP_AUTO_SWITCHED_TO_BRANCH",
            "parcel_status": ParcelStatus.PICKED_UP.value,
            "pickup_status": pr.status,
            "destination_switched": True,
            "next_destination": leg2_payload
            or {
                "dest_branch_id": branch.id if branch else None,
                "dest_label": branch.branch_name if branch else "Origin Branch",
                "dest_lat": branch_lat,
                "dest_lng": branch_lng,
                "selected_alternative_id": alts["selected_alternative_id"],
                "alternatives": alts["alternatives"],
            },
        }

    @classmethod
    def handover_at_origin_branch(
        cls,
        db: Session,
        offer_id: int,
        actor_user: User,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Complete branch drop-off custody transfer and free agent pickup capacity."""
        offer = db.query(AssignmentOffer).filter(AssignmentOffer.id == offer_id).first()
        if not offer or offer.status != "ACCEPTED":
            raise HTTPException(status_code=409, detail="Active accepted offer required for branch handover")
        parcel = db.query(Parcel).filter(Parcel.id == offer.parcel_id).first()
        pr = db.query(PickupRequest).filter(PickupRequest.id == offer.pickup_request_id).first()
        if not parcel or not pr:
            raise HTTPException(status_code=404, detail="Parcel or pickup request not found")

        branch_id = pr.selected_branch_id or parcel.origin_branch_id
        branch = db.query(Branch).filter(Branch.id == branch_id).first()
        lat = latitude if latitude is not None else (branch.latitude if branch else pr.sender_latitude)
        lng = longitude if longitude is not None else (branch.longitude if branch else pr.sender_longitude)

        if (
            latitude is not None
            and longitude is not None
            and branch
            and branch.latitude is not None
            and branch.longitude is not None
            and actor_user.role == UserRole.DELIVERY_AGENT
        ):
            dist_m = round(haversine_km(latitude, longitude, float(branch.latitude), float(branch.longitude)) * 1000.0, 1)
            if dist_m > 120.0:
                raise HTTPException(
                    status_code=409,
                    detail=f"Origin branch handover blocked: agent is {dist_m:.1f}m from {branch.branch_name} (max 120m).",
                )

        CustodyService.process_scan(
            db=db,
            current_user=actor_user,
            req=CustodyScanRequest(
                tracking_number=parcel.tracking_number,
                scan_type=ScanType.ORIGIN_INWARD,
                branch_id=branch_id,
                vehicle_id=offer.vehicle_id,
                latitude=lat,
                longitude=lng,
                notes=notes or f"Origin branch intake scan verified at {branch.branch_name if branch else 'Origin Branch'}.",
            ),
        )

        now = datetime.now(timezone.utc)
        offer.handed_over_at = now
        offer.status = "COMPLETED"
        pr.status = "COMPLETED"

        # Free agent active pickup task capacity
        presence = db.query(AgentPresence).filter(AgentPresence.user_id == offer.agent_id).first()
        if presence:
            presence.active_task_count = max(0, int(presence.active_task_count or 0) - 1)
            presence.is_available = presence.is_online and (presence.active_task_count < presence.max_concurrent_tasks)

        # Complete DeliveryAssignment and Leg 2
        da = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.assignment_type == AssignmentType.PICKUP,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .first()
        )
        if da:
            da.status = AssignmentStatus.COMPLETED
            da.completed_at = now

        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if journey:
            leg2 = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "PICKUP_TO_BRANCH")
                .first()
            )
            if leg2:
                leg2.status = "COMPLETED"
                leg2.completed_at = now
                if leg2.started_at:
                    started = _ensure_utc(leg2.started_at)
                    leg2.actual_duration_min = round(max(0.5, (now - started).total_seconds() / 60.0), 1)
            journey.current_leg_sequence = 3

        db.commit()
        return {
            "status": "HANDED_OVER_AT_ORIGIN_BRANCH",
            "parcel_status": ParcelStatus.AT_ORIGIN_BRANCH.value,
            "pickup_status": pr.status,
            "agent_capacity_released": True,
        }

    @classmethod
    def manual_dispatcher_assign(
        cls,
        db: Session,
        pickup_request_id: int,
        agent_id: int,
        vehicle_id: Optional[int],
        dispatcher_user: User,
        reason: str = "Manual dispatcher escalation assignment",
    ) -> Dict[str, Any]:
        pr = db.query(PickupRequest).filter(PickupRequest.id == pickup_request_id).first()
        if not pr:
            raise HTTPException(status_code=404, detail="Pickup request not found")
        agent = db.query(User).filter(User.id == agent_id, User.role == UserRole.DELIVERY_AGENT, User.is_active == True).first()
        if not agent:
            raise HTTPException(status_code=404, detail="Delivery agent not found or inactive")

        now = datetime.now(timezone.utc)
        # Supersede old pending offers
        db.execute(
            update(AssignmentOffer)
            .where(
                AssignmentOffer.pickup_request_id == pr.id,
                AssignmentOffer.status.in_(["OFFERED", "CANDIDATE"]),
            )
            .values(status="SUPERSEDED")
        )
        presence = db.query(AgentPresence).filter(AgentPresence.user_id == agent.id).first()
        resolved_veh = vehicle_id or (presence.vehicle_id if presence else None)
        offer = AssignmentOffer(
            organization_id=pr.organization_id,
            pickup_request_id=pr.id,
            parcel_id=pr.parcel_id,
            agent_id=agent.id,
            vehicle_id=resolved_veh,
            offer_type="PICKUP",
            score=100.0,
            pickup_eta_min=10.0,
            sender_to_branch_min=15.0,
            workload_score=1.0,
            capacity_score=1.0,
            reliability_score=presence.reliability_score if presence else 0.9,
            distance_km=2.0,
            score_breakdown_json=json.dumps({"manual_override_by": dispatcher_user.id, "reason": reason}),
            status="OFFERED",
            expires_at=now + timedelta(minutes=15),
        )
        db.add(offer)
        db.flush()
        return cls.accept_offer(db, offer.id, agent)
