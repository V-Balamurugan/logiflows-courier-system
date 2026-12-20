"""Pre-assignment GPS presence, operational availability states, and geospatial candidate discovery."""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import AgentDispatchStatistics
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence
from app.models.ecosystem import PartnerAgreement
from app.models.enums import (
    AssignmentStatus,
    OperatingStatus,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute
from app.models.telemetry import DriverLocation
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.geography_service import point_in_tamil_nadu
from app.services.routing.base import VEHICLE_SPEED_KMH, validate_lat_lng
from app.services.routing.local import haversine_km

IST_TZ = ZoneInfo("Asia/Kolkata")
VALID_AVAILABILITY_STATES = {
    "OFFLINE",
    "AVAILABLE",
    "BUSY",
    "ON_TRIP",
    "ON_BREAK",
    "UNAVAILABLE",
}


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _parse_shift_time(raw: Optional[str]) -> Optional[time]:
    if not raw:
        return None
    parts = raw.strip().split(":")
    try:
        hh = int(parts[0])
        mm = int(parts[1]) if len(parts) > 1 else 0
        ss = int(parts[2]) if len(parts) > 2 else 0
        return time(hh, mm, ss)
    except Exception:
        return None


def is_within_authorized_shift(user: User, now_utc: datetime) -> bool:
    """Evaluate user shift_start/shift_end in Asia/Kolkata local operational time."""
    if not user.shift_start or not user.shift_end:
        return True
    start_t = _parse_shift_time(user.shift_start)
    end_t = _parse_shift_time(user.shift_end)
    if start_t is None or end_t is None:
        return True
    local_t = ensure_utc(now_utc).astimezone(IST_TZ).time()
    if start_t <= end_t:
        return start_t <= local_t <= end_t
    # Overnight shift (e.g. 22:00 -> 06:00)
    return local_t >= start_t or local_t <= end_t


def _bounding_box_deg(lat: float, lng: float, radius_m: float) -> Tuple[float, float, float, float]:
    """Compute conservative latitude/longitude bounding box around (lat, lng) for SQL prefiltering."""
    radius_km = radius_m / 1000.0
    lat_delta = radius_km / 110.574
    cos_lat = max(0.15, abs(math.cos(math.radians(lat))))
    lng_delta = radius_km / (111.320 * cos_lat)
    return lat - lat_delta, lat + lat_delta, lng - lng_delta, lng + lng_delta


class AgentPresenceService:
    """Manages agent operational states, privacy-bounded pre-assignment GPS presence, and proximity search."""

    @staticmethod
    def _accrue_waiting_time(
        db: Session,
        presence: AgentPresence,
        stats: AgentDispatchStatistics,
        now_utc: datetime,
    ) -> None:
        """Accrue eligible waiting time ONLY while agent was explicitly AVAILABLE."""
        if presence.availability_state == "AVAILABLE" and presence.available_since_at is not None:
            since = ensure_utc(presence.available_since_at)
            if since and now_utc > since:
                delta_sec = max(0.0, (now_utc - since).total_seconds())
                # Reset rolling 24h counter if window expired
                win_start = ensure_utc(stats.stats_window_start_at) or now_utc
                if (now_utc - win_start).total_seconds() > 86400.0:
                    stats.recent_available_working_seconds = 0.0
                    stats.recent_confirmed_assignments = 0
                    stats.recent_completed_assignments = 0
                    stats.stats_window_start_at = now_utc
                stats.recent_available_working_seconds = float(stats.recent_available_working_seconds or 0.0) + delta_sec
                stats.available_waiting_seconds = float(stats.available_waiting_seconds or 0.0) + delta_sec
            presence.available_since_at = now_utc

    @classmethod
    def get_or_create_stats(cls, db: Session, user: User) -> AgentDispatchStatistics:
        stats = (
            db.query(AgentDispatchStatistics)
            .filter(AgentDispatchStatistics.agent_user_id == user.id)
            .first()
        )
        if not stats:
            stats = AgentDispatchStatistics(
                agent_user_id=user.id,
                organization_id=user.organization_id or 1,
                recent_available_working_seconds=0.0,
                recent_confirmed_assignments=0,
                recent_completed_assignments=0,
                available_waiting_seconds=0.0,
                current_workload=0,
            )
            db.add(stats)
            db.flush()
        return stats

    @classmethod
    def set_availability(
        cls,
        db: Session,
        agent_user: User,
        availability_state: Optional[str] = None,
        is_online: Optional[bool] = None,
        is_available: Optional[bool] = None,
        shift_active: Optional[bool] = None,
        vehicle_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        accuracy_m: Optional[float] = None,
        location_source: str = "BROWSER_GPS",
        is_simulated: bool = False,
        now_utc: Optional[datetime] = None,
    ) -> AgentPresence:
        if not agent_user.organization_id:
            raise HTTPException(status_code=400, detail="Agent must belong to an active organization")

        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        if availability_state is not None:
            clean_state = availability_state.strip().upper()
            if clean_state not in VALID_AVAILABILITY_STATES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Invalid availability_state '{availability_state}'. Allowed: {sorted(VALID_AVAILABILITY_STATES)}",
                )
        else:
            if is_online is False:
                clean_state = "OFFLINE"
            elif is_available is True or is_online is True:
                clean_state = "AVAILABLE"
            else:
                clean_state = "UNAVAILABLE"

        presence = db.query(AgentPresence).filter(AgentPresence.user_id == agent_user.id).first()
        stats = cls.get_or_create_stats(db, agent_user)

        resolved_branch_id = branch_id or (presence.branch_id if presence else None) or agent_user.branch_id
        resolved_vehicle_id = vehicle_id if vehicle_id is not None else (presence.vehicle_id if presence else None)
        if resolved_vehicle_id is not None:
            veh = (
                db.query(Vehicle)
                .filter(
                    Vehicle.id == resolved_vehicle_id,
                    Vehicle.organization_id == agent_user.organization_id,
                    Vehicle.is_active == True,
                )
                .first()
            )
            if not veh:
                raise HTTPException(status_code=400, detail="Selected vehicle is invalid or does not belong to your organization")
        elif resolved_branch_id:
            veh = (
                db.query(Vehicle)
                .filter(
                    Vehicle.branch_id == resolved_branch_id,
                    Vehicle.organization_id == agent_user.organization_id,
                    Vehicle.is_active == True,
                    Vehicle.status == VehicleStatus.AVAILABLE,
                )
                .order_by(Vehicle.id.asc())
                .first()
            )
            if veh:
                resolved_vehicle_id = veh.id

        if (latitude is not None or longitude is not None) and (latitude is None or longitude is None):
            raise HTTPException(status_code=422, detail="Both latitude and longitude must be provided together")
        if latitude is not None and longitude is not None:
            lat, lng = validate_lat_lng(latitude, longitude, "Agent location")
            if not point_in_tamil_nadu(lat, lng):
                raise HTTPException(status_code=422, detail="Agent coordinates must reside inside Tamil Nadu")
        else:
            lat, lng = None, None

        effective_online = clean_state != "OFFLINE"
        effective_avail = clean_state == "AVAILABLE"

        if presence is None:
            presence = AgentPresence(
                organization_id=agent_user.organization_id,
                user_id=agent_user.id,
                branch_id=resolved_branch_id,
                vehicle_id=resolved_vehicle_id,
                is_online=effective_online,
                is_available=effective_avail,
                availability_state=clean_state,
                shift_active=shift_active if shift_active is not None else True,
                current_latitude=lat,
                current_longitude=lng,
                gps_accuracy_m=accuracy_m if accuracy_m is not None else (15.0 if lat is not None else None),
                last_gps_at=now if lat is not None else None,
                device_recorded_at=now if lat is not None else None,
                server_received_at=now,
                last_heartbeat_at=now if effective_online else None,
                available_since_at=now if effective_avail else None,
                location_source=location_source,
                is_simulated=is_simulated,
            )
            db.add(presence)
        else:
            # Finalize previously accrued waiting duration before state change
            cls._accrue_waiting_time(db, presence, stats, now)
            presence.is_online = effective_online
            presence.is_available = effective_avail
            presence.availability_state = clean_state
            if shift_active is not None:
                presence.shift_active = shift_active
            if resolved_branch_id is not None:
                presence.branch_id = resolved_branch_id
            if resolved_vehicle_id is not None:
                presence.vehicle_id = resolved_vehicle_id
            presence.server_received_at = now
            presence.last_heartbeat_at = now if effective_online else None
            presence.available_since_at = now if effective_avail else None
            if clean_state == "OFFLINE":
                # Stop tracking beyond active operational period
                presence.location_anomaly_flag = False
                presence.location_anomaly_reason = None
            if lat is not None and lng is not None:
                presence.current_latitude = lat
                presence.current_longitude = lng
                presence.gps_accuracy_m = accuracy_m if accuracy_m is not None else (presence.gps_accuracy_m or 15.0)
                presence.last_gps_at = now
                presence.device_recorded_at = now
                presence.location_source = location_source
                presence.is_simulated = is_simulated

        agent_user.availability_status = clean_state
        db.commit()
        db.refresh(presence)
        return presence

    @classmethod
    def update_location(
        cls,
        db: Session,
        agent_user: User,
        latitude: float,
        longitude: float,
        accuracy_m: float = 15.0,
        heading_deg: Optional[float] = None,
        speed_kmh: Optional[float] = None,
        device_timestamp: Optional[datetime] = None,
        location_source: str = "BROWSER_GPS",
        is_simulated: bool = False,
        now_utc: Optional[datetime] = None,
    ) -> AgentPresence:
        if not agent_user.organization_id:
            raise HTTPException(status_code=400, detail="Agent must belong to an organization")

        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        lat, lng = validate_lat_lng(latitude, longitude, "Agent location")
        if not point_in_tamil_nadu(lat, lng):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Agent location lies outside Tamil Nadu operational boundaries",
            )

        if accuracy_m < 0 or accuracy_m > 5000:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="GPS accuracy must be between 0 and 5000 metres",
            )

        dev_ts = ensure_utc(device_timestamp) or now
        if dev_ts > now + timedelta(seconds=120):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Device GPS timestamp cannot be significantly ahead of server time",
            )

        presence = db.query(AgentPresence).filter(AgentPresence.user_id == agent_user.id).first()
        if presence is None or presence.availability_state == "OFFLINE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Agent is currently OFFLINE. Enable operational availability before streaming GPS presence.",
            )

        stats = cls.get_or_create_stats(db, agent_user)
        cls._accrue_waiting_time(db, presence, stats, now)

        # Teleportation / implausible jump anomaly detection (> 220 km/h over short window)
        anomaly_flag = False
        anomaly_reason = None
        if (
            not is_simulated
            and presence.current_latitude is not None
            and presence.current_longitude is not None
            and presence.last_gps_at is not None
        ):
            prev_ts = ensure_utc(presence.last_gps_at)
            if prev_ts:
                dt_sec = (now - prev_ts).total_seconds()
                if 1.0 <= dt_sec <= 120.0:
                    jump_km = haversine_km(
                        float(presence.current_latitude),
                        float(presence.current_longitude),
                        lat,
                        lng,
                    )
                    implied_kmh = jump_km / (dt_sec / 3600.0)
                    if implied_kmh > 220.0:
                        anomaly_flag = True
                        anomaly_reason = (
                            f"Implausible GPS jump of {jump_km:.2f} km in {dt_sec:.0f}s ({implied_kmh:.0f} km/h)"
                        )

        presence.current_latitude = lat
        presence.current_longitude = lng
        presence.gps_accuracy_m = float(accuracy_m)
        presence.heading_deg = heading_deg
        presence.speed_kmh = speed_kmh
        presence.device_recorded_at = dev_ts
        presence.server_received_at = now
        presence.last_gps_at = now
        presence.last_heartbeat_at = now
        presence.location_source = location_source
        presence.is_simulated = is_simulated
        presence.location_anomaly_flag = anomaly_flag
        presence.location_anomaly_reason = anomaly_reason

        # Also record breadcrumb on active route if driver is currently running one
        active_route = (
            db.query(DeliveryRoute)
            .filter(
                DeliveryRoute.driver_id == agent_user.id,
                DeliveryRoute.status.in_(["DISPATCHED", "IN_PROGRESS"]),
            )
            .order_by(DeliveryRoute.id.desc())
            .first()
        )
        db.add(
            DriverLocation(
                organization_id=agent_user.organization_id,
                driver_id=agent_user.id,
                route_id=active_route.id if active_route else None,
                latitude=lat,
                longitude=lng,
                speed_kmh=float(speed_kmh or 0.0),
                heading=float(heading_deg or 0.0),
                accuracy_m=float(accuracy_m),
                telemetry_source=location_source,
                is_simulated=is_simulated,
                recorded_at=now,
            )
        )

        db.commit()
        db.refresh(presence)
        return presence

    @classmethod
    def expire_stale_heartbeats(
        cls,
        db: Session,
        heartbeat_timeout_seconds: int = 180,
        now_utc: Optional[datetime] = None,
    ) -> int:
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=max(30, heartbeat_timeout_seconds))
        stale = (
            db.query(AgentPresence)
            .filter(
                AgentPresence.availability_state.in_(["AVAILABLE", "BUSY"]),
                AgentPresence.last_heartbeat_at.isnot(None),
                AgentPresence.last_heartbeat_at < cutoff,
            )
            .all()
        )
        count = 0
        for p in stale:
            u = db.query(User).filter(User.id == p.user_id).first()
            if u:
                stats = cls.get_or_create_stats(db, u)
                hb_end = ensure_utc(p.last_heartbeat_at) or cutoff
                cls._accrue_waiting_time(db, p, stats, hb_end)
                u.availability_status = "OFFLINE"
            p.availability_state = "OFFLINE"
            p.is_online = False
            p.is_available = False
            p.available_since_at = None
            count += 1
        if count:
            db.commit()
        return count

    @classmethod
    def serialize_presence(cls, p: AgentPresence, stats: Optional[AgentDispatchStatistics] = None) -> Dict[str, Any]:
        u = p.agent
        v = p.vehicle
        b = p.branch
        return {
            "agent_id": p.user_id,
            "agent_name": u.full_name if u else f"Agent #{p.user_id}",
            "organization_id": p.organization_id,
            "branch_id": p.branch_id,
            "branch_name": b.branch_name if b else None,
            "vehicle_id": p.vehicle_id,
            "vehicle_number": v.vehicle_number if v else None,
            "vehicle_type": v.vehicle_type.value if v and v.vehicle_type else None,
            "is_online": bool(p.is_online),
            "is_available": bool(p.is_available),
            "availability_state": p.availability_state,
            "shift_active": bool(p.shift_active),
            "current_latitude": p.current_latitude,
            "current_longitude": p.current_longitude,
            "gps_accuracy_m": p.gps_accuracy_m,
            "heading_deg": p.heading_deg,
            "speed_kmh": p.speed_kmh,
            "location_source": p.location_source,
            "is_simulated": bool(p.is_simulated),
            "location_anomaly_flag": bool(p.location_anomaly_flag),
            "location_anomaly_reason": p.location_anomaly_reason,
            "last_gps_at": ensure_utc(p.last_gps_at).isoformat() if p.last_gps_at else None,
            "last_heartbeat_at": ensure_utc(p.last_heartbeat_at).isoformat() if p.last_heartbeat_at else None,
            "available_since_at": ensure_utc(p.available_since_at).isoformat() if p.available_since_at else None,
            "active_task_count": int(p.active_task_count or 0),
            "max_concurrent_tasks": int(p.max_concurrent_tasks or 3),
            "stats": {
                "recent_available_working_seconds": float(stats.recent_available_working_seconds or 0.0),
                "recent_confirmed_assignments": int(stats.recent_confirmed_assignments or 0),
                "recent_completed_assignments": int(stats.recent_completed_assignments or 0),
                "available_waiting_seconds": float(stats.available_waiting_seconds or 0.0),
                "last_confirmed_assignment_at": (
                    ensure_utc(stats.last_confirmed_assignment_at).isoformat()
                    if stats and stats.last_confirmed_assignment_at
                    else None
                ),
            }
            if stats
            else None,
        }

    @classmethod
    def discover_eligible_candidates(
        cls,
        db: Session,
        parcel: Parcel,
        pickup_lat: float,
        pickup_lng: float,
        radius_meters: int,
        organization_id: int,
        origin_branch_id: Optional[int],
        max_gps_age_seconds: int = 60,
        max_gps_accuracy_meters: float = 50.0,
        max_agent_workload: int = 3,
        allow_cross_branch: bool = False,
        allow_cross_company: bool = False,
        exclude_agent_ids: Optional[Sequence[int]] = None,
        now_utc: Optional[datetime] = None,
        allow_simulated: bool = True,
    ) -> Dict[str, Any]:
        """
        Geospatial proximity discovery around verified sender pickup coordinates:
        - Bounding-box SQL prefilter followed by exact spherical Haversine distance <= radius_meters
        - Strict tenant, branch, partner agreement, shift, availability, GPS freshness/accuracy & vehicle checks.
        """
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        excluded = set(exclude_agent_ids or [])

        # Authorized organization IDs
        allowed_org_ids = {organization_id}
        if allow_cross_company:
            agreements = (
                db.query(PartnerAgreement)
                .filter(
                    PartnerAgreement.status == "ACTIVE",
                    or_(
                        PartnerAgreement.primary_org_id == organization_id,
                        PartnerAgreement.partner_org_id == organization_id,
                    ),
                )
                .all()
            )
            for ag in agreements:
                allowed_org_ids.add(ag.primary_org_id)
                allowed_org_ids.add(ag.partner_org_id)

        lat_min, lat_max, lng_min, lng_max = _bounding_box_deg(pickup_lat, pickup_lng, float(radius_meters))

        presences = (
            db.query(AgentPresence)
            .filter(
                AgentPresence.organization_id.in_(list(allowed_org_ids)),
                AgentPresence.availability_state == "AVAILABLE",
                AgentPresence.is_online == True,
                AgentPresence.current_latitude.isnot(None),
                AgentPresence.current_longitude.isnot(None),
                AgentPresence.current_latitude.between(lat_min, lat_max),
                AgentPresence.current_longitude.between(lng_min, lng_max),
            )
            .all()
        )

        # Also inspect non-AVAILABLE agents in same org for transparent skip diagnostics
        other_count = (
            db.query(AgentPresence.id)
            .filter(
                AgentPresence.organization_id == organization_id,
                AgentPresence.availability_state != "AVAILABLE",
            )
            .count()
        )

        parcel_vol_cbm = (
            Decimal(str(parcel.length_cm)) * Decimal(str(parcel.width_cm)) * Decimal(str(parcel.height_cm))
        ) / Decimal("1000000.0")
        parcel_weight_dec = Decimal(str(parcel.weight_kg))

        candidates: List[Dict[str, Any]] = []
        skipped: List[Dict[str, Any]] = []

        for p in presences:
            if p.user_id in excluded:
                skipped.append({"agent_id": p.user_id, "reason": "Excluded from wave (already declined/offered)"})
                continue

            straight_m = round(
                haversine_km(pickup_lat, pickup_lng, float(p.current_latitude), float(p.current_longitude)) * 1000.0,
                2,
            )
            if straight_m > float(radius_meters):
                continue  # Strictly enforce Euclidean spherical <= radius_meters (handles exact 1000.0m cleanly)

            user = db.query(User).filter(User.id == p.user_id).first()
            if not user or not user.is_active or user.role != UserRole.DELIVERY_AGENT:
                skipped.append({"agent_id": p.user_id, "reason": "Inactive or non-agent user account"})
                continue

            org = db.query(Organization).filter(Organization.id == user.organization_id).first()
            if not org or not org.is_active:
                skipped.append({"agent_id": p.user_id, "reason": "Organization suspended"})
                continue

            if not allow_cross_company and user.organization_id != organization_id:
                skipped.append({"agent_id": p.user_id, "reason": "Cross-company dispatch prohibited"})
                continue

            target_branch_id = p.branch_id or user.branch_id
            if not target_branch_id:
                skipped.append({"agent_id": p.user_id, "reason": "Agent has no assigned branch"})
                continue

            branch = db.query(Branch).filter(Branch.id == target_branch_id).first()
            if not branch or not branch.is_active or branch.operating_status != OperatingStatus.ACTIVE:
                skipped.append({"agent_id": p.user_id, "reason": "Agent branch is inactive or under maintenance"})
                continue

            if (
                not allow_cross_branch
                and not allow_cross_company
                and origin_branch_id
                and target_branch_id != origin_branch_id
            ):
                skipped.append({"agent_id": p.user_id, "reason": "Outside origin branch scope"})
                continue

            if not p.shift_active or not is_within_authorized_shift(user, now):
                skipped.append({"agent_id": p.user_id, "reason": "Outside authorized working shift"})
                continue

            from app.services.workforce_support_service import (
                is_employee_on_approved_leave,
                is_vehicle_under_maintenance,
            )

            if is_employee_on_approved_leave(db, user.id, now.date()):
                skipped.append({"agent_id": p.user_id, "reason": "Employee on approved leave"})
                continue

            if p.location_anomaly_flag:
                skipped.append({"agent_id": p.user_id, "reason": p.location_anomaly_reason or "GPS anomaly flagged"})
                continue

            if not allow_simulated and p.is_simulated:
                skipped.append({"agent_id": p.user_id, "reason": "Simulated GPS excluded by policy"})
                continue

            gps_ts = ensure_utc(p.last_gps_at)
            if gps_ts is None:
                skipped.append({"agent_id": p.user_id, "reason": "Missing GPS timestamp"})
                continue

            age_s = max(0.0, (now - gps_ts).total_seconds())
            if age_s > float(max_gps_age_seconds):
                skipped.append({"agent_id": p.user_id, "reason": f"Stale GPS ({int(age_s)}s > {max_gps_age_seconds}s)"})
                continue

            acc_m = float(p.gps_accuracy_m if p.gps_accuracy_m is not None else 999.0)
            if acc_m > float(max_gps_accuracy_meters):
                skipped.append(
                    {"agent_id": p.user_id, "reason": f"Poor GPS accuracy ({acc_m:.0f}m > {max_gps_accuracy_meters:.0f}m)"}
                )
                continue

            if not point_in_tamil_nadu(float(p.current_latitude), float(p.current_longitude)):
                skipped.append({"agent_id": p.user_id, "reason": "Agent GPS outside Tamil Nadu"})
                continue

            # Live assignment workload check
            active_assigns = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.employee_id == user.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .count()
            )
            eff_cap = min(int(p.max_concurrent_tasks or max_agent_workload), max_agent_workload)
            if active_assigns >= eff_cap:
                skipped.append(
                    {"agent_id": p.user_id, "reason": f"Agent workload limit reached ({active_assigns}/{eff_cap})"}
                )
                continue

            # Vehicle eligibility validation
            vehicle = None
            if p.vehicle_id:
                vehicle = (
                    db.query(Vehicle)
                    .filter(
                        Vehicle.id == p.vehicle_id,
                        Vehicle.is_active == True,
                        Vehicle.organization_id == user.organization_id,
                    )
                    .first()
                )
            else:
                vehicle = (
                    db.query(Vehicle)
                    .filter(
                        Vehicle.branch_id == target_branch_id,
                        Vehicle.organization_id == user.organization_id,
                        Vehicle.is_active == True,
                        Vehicle.status == VehicleStatus.AVAILABLE,
                    )
                    .order_by(Vehicle.id.asc())
                    .first()
                )

            if not vehicle or vehicle.status != VehicleStatus.AVAILABLE or is_vehicle_under_maintenance(db, vehicle.id):
                skipped.append({"agent_id": p.user_id, "reason": "No available vehicle assigned or vehicle busy/maintenance"})
                continue

            active_veh_assign = (
                db.query(DeliveryAssignment.id)
                .filter(
                    DeliveryAssignment.vehicle_id == vehicle.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .first()
            )
            if active_veh_assign:
                skipped.append({"agent_id": p.user_id, "reason": f"Vehicle {vehicle.vehicle_number} actively locked"})
                continue

            if Decimal(str(vehicle.max_weight_kg)) < parcel_weight_dec:
                skipped.append(
                    {
                        "agent_id": p.user_id,
                        "reason": f"Vehicle {vehicle.vehicle_number} capacity {vehicle.max_weight_kg}kg < {parcel.weight_kg}kg",
                    }
                )
                continue

            if vehicle.max_volume_cbm and Decimal(str(vehicle.max_volume_cbm)) < parcel_vol_cbm:
                skipped.append({"agent_id": p.user_id, "reason": f"Vehicle {vehicle.vehicle_number} volume exceeded"})
                continue

            stats = cls.get_or_create_stats(db, user)
            live_idle_s = float(stats.available_waiting_seconds or 0.0)
            if p.available_since_at:
                since = ensure_utc(p.available_since_at)
                if since and now > since:
                    live_idle_s += (now - since).total_seconds()

            live_avail_s = float(stats.recent_available_working_seconds or 0.0)
            if p.available_since_at:
                since = ensure_utc(p.available_since_at)
                if since and now > since:
                    live_avail_s += (now - since).total_seconds()

            candidates.append(
                {
                    "agent_user_id": user.id,
                    "agent_name": user.full_name,
                    "organization_id": user.organization_id,
                    "branch_id": target_branch_id,
                    "vehicle_id": vehicle.id,
                    "vehicle_number": vehicle.vehicle_number,
                    "vehicle_type": vehicle.vehicle_type.value if vehicle.vehicle_type else VehicleType.BIKE.value,
                    "latitude": float(p.current_latitude),
                    "longitude": float(p.current_longitude),
                    "accuracy_m": acc_m,
                    "straight_line_distance_m": straight_m,
                    "active_assignments": active_assigns,
                    "max_workload": eff_cap,
                    "vehicle_utilization": float(parcel_weight_dec / Decimal(str(vehicle.max_weight_kg)))
                    if float(vehicle.max_weight_kg) > 0
                    else 0.0,
                    "idle_seconds": round(live_idle_s, 1),
                    "recent_available_seconds": round(live_avail_s, 1),
                    "recent_confirmed_assignments": int(stats.recent_confirmed_assignments or 0),
                    "last_confirmed_assignment_at": ensure_utc(stats.last_confirmed_assignment_at),
                }
            )

        return {
            "radius_meters": radius_meters,
            "candidates": candidates,
            "skipped": skipped,
            "non_available_count": other_count,
        }
