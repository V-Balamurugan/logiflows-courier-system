"""Business logic and atomic transaction management for Phase 15 dynamic route optimization."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import secrets
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.exc import StaleDataError

from app.dependencies.auth_deps import (
    verify_branch_tenant,
    verify_employee_tenant,
    verify_vehicle_tenant,
)
from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.enums import (
    AlertSeverity,
    AssignmentStatus,
    AssignmentType,
    CoordinateSource,
    CoordinateVerificationStatus,
    ManifestStatus,
    ParcelStatus,
    RouteAlertType,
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
from app.models.linehaul import BagItem, LinehaulManifest, LinehaulManifestItem
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.route import DeliveryRoute, RouteRevision, RouteStop
from app.models.telemetry import DriverLocation, RouteAlert
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.route import (
    DeliveryRouteResponse,
    DriverAllocationCandidate,
    DriverLocationResponse,
    DriverTelemetryInput,
    DriverTelemetryResponse,
    ProofOfDeliveryCreateRequest,
    ProofOfDeliveryResponse,
    RouteAlertResponse,
    RouteAllocationRecommendationResponse,
    RouteAutoAssignRequest,
    RouteAutoAssignResponse,
    RouteCancelRequest,
    RouteCreateRequest,
    RouteDispatchRequest,
    RouteETAResponse,
    RouteHistoryDetailResponse,
    RouteImportStopsRequest,
    RouteImportStopsResponse,
    RoutePreviewRequest,
    RoutePreviewResponse,
    RoutePreviewStop,
    RouteReoptimizeRequest,
    RouteRerouteRequest,
    RouteRevisionResponse,
    RouteStopInput,
    RouteStopResponse,
    RouteStopUpdateRequest,
    RouteTrailResponse,
    VehicleAllocationCandidate,
)
from app.services.broadcaster import broadcast_fleet, route_event_broadcaster
from app.services.audit_service import record_audit_log
from app.services import route_deviation_service
from app.services.geocoding_service import GeocodingService, normalize_address
from app.services.routing.base import validate_lat_lng
from app.services.routing.ortools_optimizer import ORToolsRoutingOptimizer
from app.services.routing_providers import (
    VEHICLE_SPEED_KMH,
    RouteComputationResult,
    RoutingEngine,
    Waypoint,
    derive_branch_vicinity_coords,
    estimate_road_distance_km,
)
from app.services.state_machine import ShipmentStateMachine


MUTABLE_STOP_STATUSES = (
    RouteStopStatus.PENDING,
    RouteStopStatus.EN_ROUTE,
)
TERMINAL_STOP_STATUSES = (
    RouteStopStatus.COMPLETED,
    RouteStopStatus.FAILED,
    RouteStopStatus.SKIPPED,
)
TERMINAL_PARCEL_STATUSES = (
    ParcelStatus.DELIVERED,
    ParcelStatus.CANCELLED,
    ParcelStatus.RETURN_TO_ORIGIN,
)
DELIVERY_ELIGIBLE_STATUSES = (
    ParcelStatus.PICKED_UP,
    ParcelStatus.AT_ORIGIN_BRANCH,
    ParcelStatus.AT_DESTINATION_BRANCH,
    ParcelStatus.DELIVERY_FAILED,
)
PICKUP_ELIGIBLE_STATUSES = (
    ParcelStatus.BOOKED,
    ParcelStatus.PICKUP_SCHEDULED,
)
PRIORITY_SERVICES = {
    ServiceType.EXPRESS,
    ServiceType.SAME_DAY,
    ServiceType.OVERNIGHT,
}


@dataclass
class _ResolvedStopInput:
    """Normalized stop metadata prior to optimizer permutation or persistence."""

    parcel: Optional[Parcel]
    stop_type: RouteStopType
    location_name: str
    address: Optional[str]
    latitude: float
    longitude: float
    coords_source: str
    parcel_weight_kg: float
    priority: int
    notes: Optional[str]
    coordinate_source: CoordinateSource = CoordinateSource.BRANCH_VICINITY_ESTIMATE
    confidence: Optional[float] = None
    verification_status: CoordinateVerificationStatus = CoordinateVerificationStatus.UNVERIFIED
    normalized_address: Optional[str] = None
    stop_priority: StopPriority = StopPriority.NORMAL
    service_minutes: float = 5.0
    time_window_start: Optional[datetime] = None
    time_window_end: Optional[datetime] = None


class RouteService:
    """Orchestrates stateless optimization previews, persisted route plans, and execution."""

    @staticmethod
    def _ensure_manager(current_user: User) -> None:
        if current_user.role not in (
            UserRole.SUPER_ADMIN,
            UserRole.ORG_ADMIN,
            UserRole.BRANCH_MANAGER,
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only dispatch managers or admins may plan, modify, or dispatch routes",
            )

    @staticmethod
    def _validate_branch(db: Session, current_user: User, branch_id: int) -> Branch:
        branch = verify_branch_tenant(db, current_user, branch_id)
        if not branch.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Branch '{branch.branch_name}' is inactive and cannot anchor routes",
            )
        if branch.latitude is None or branch.longitude is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Branch '{branch.branch_name}' does not have depot latitude/longitude configured",
            )
        return branch

    @staticmethod
    def _validate_vehicle(
        db: Session,
        current_user: User,
        branch: Branch,
        vehicle_id: int,
        total_weight_kg: float = 0.0,
        require_available: bool = False,
        exclude_route_id: Optional[int] = None,
    ) -> Vehicle:
        vehicle = verify_vehicle_tenant(db, current_user, vehicle_id)
        if vehicle.organization_id != branch.organization_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Selected vehicle belongs to a different organization than the route branch",
            )
        if vehicle.branch_id is not None and vehicle.branch_id != branch.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Vehicle {vehicle.vehicle_number} is assigned to a different branch hub",
            )
        if not vehicle.is_active or vehicle.status == VehicleStatus.RETIRED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Vehicle {vehicle.vehicle_number} is retired or inactive",
            )
        if require_available:
            if vehicle.status != VehicleStatus.AVAILABLE:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vehicle {vehicle.vehicle_number} is currently '{vehicle.status.value}' and unavailable for dispatch",
                )
            route_conflict_q = db.query(DeliveryRoute).filter(
                DeliveryRoute.vehicle_id == vehicle.id,
                DeliveryRoute.is_active_dispatch == True,
            )
            if exclude_route_id is not None:
                route_conflict_q = route_conflict_q.filter(DeliveryRoute.id != exclude_route_id)
            conflict_route = route_conflict_q.first()
            if conflict_route:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vehicle {vehicle.vehicle_number} is already dispatched on route {conflict_route.route_code}",
                )
            conflict_manifest = (
                db.query(LinehaulManifest)
                .filter(
                    LinehaulManifest.vehicle_id == vehicle.id,
                    LinehaulManifest.status.in_(
                        [ManifestStatus.DRAFT, ManifestStatus.SEALED, ManifestStatus.IN_TRANSIT]
                    ),
                )
                .first()
            )
            if conflict_manifest:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vehicle {vehicle.vehicle_number} is locked on linehaul manifest {conflict_manifest.manifest_number}",
                )
            if float(total_weight_kg) > float(vehicle.max_weight_kg):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Route cargo weight {total_weight_kg:.2f} kg exceeds vehicle "
                        f"{vehicle.vehicle_number} capacity {vehicle.max_weight_kg:.2f} kg"
                    ),
                )
        else:
            if vehicle.status == VehicleStatus.MAINTENANCE:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vehicle {vehicle.vehicle_number} is in MAINTENANCE",
                )
            if total_weight_kg > 0 and float(total_weight_kg) > float(vehicle.max_weight_kg):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Route cargo weight {total_weight_kg:.2f} kg exceeds vehicle "
                        f"{vehicle.vehicle_number} capacity {vehicle.max_weight_kg:.2f} kg"
                    ),
                )
        return vehicle

    @staticmethod
    def _validate_driver(db: Session, current_user: User, branch: Branch, driver_id: int) -> User:
        driver = verify_employee_tenant(db, current_user, driver_id)
        if driver.organization_id != branch.organization_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Selected driver belongs to a different organization",
            )
        if not driver.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Selected driver account is inactive",
            )
        if driver.role not in (UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected driver must hold DELIVERY_AGENT or BRANCH_MANAGER role",
            )
        if driver.branch_id is not None and driver.branch_id != branch.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Selected driver is assigned to a different branch hub",
            )
        return driver

    @staticmethod
    def _generate_route_code(db: Session, branch: Branch) -> str:
        prefix = (branch.branch_code or "HUB").upper().replace(" ", "")[:8]
        date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
        for _ in range(10):
            candidate = f"RTE-{prefix}-{date_part}-{secrets.token_hex(2).upper()}"
            exists = db.query(DeliveryRoute.id).filter(DeliveryRoute.route_code == candidate).first()
            if not exists:
                return candidate
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to allocate unique route code",
        )

    @staticmethod
    def _verify_parcel_for_route(
        db: Session,
        current_user: User,
        branch: Branch,
        parcel: Parcel,
        stop_type: RouteStopType,
        strict_lock_check: bool,
    ) -> None:
        origin_org_id = parcel.origin_branch.organization_id if parcel.origin_branch else None
        dest_org_id = parcel.dest_branch.organization_id if parcel.dest_branch else None
        if branch.organization_id not in (origin_org_id, dest_org_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        if branch.id not in (parcel.origin_branch_id, parcel.dest_branch_id):
            if current_user.role == UserRole.BRANCH_MANAGER:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Parcel {parcel.tracking_number} does not originate at or terminate at branch '{branch.branch_name}'",
            )

        if not strict_lock_check:
            return

        if parcel.delivery_status in TERMINAL_PARCEL_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} is already in terminal state '{parcel.delivery_status.value}'",
            )
        if parcel.delivery_status == ParcelStatus.ON_HOLD:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} is currently ON_HOLD and cannot be routed",
            )
        if stop_type == RouteStopType.PICKUP and parcel.delivery_status not in PICKUP_ELIGIBLE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} cannot be scheduled for PICKUP while '{parcel.delivery_status.value}'",
            )
        if stop_type == RouteStopType.DELIVERY and parcel.delivery_status not in DELIVERY_ELIGIBLE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} cannot be scheduled for DELIVERY while '{parcel.delivery_status.value}'",
            )

        active_stop = (
            db.query(RouteStop)
            .filter(RouteStop.parcel_id == parcel.id, RouteStop.is_active == True)
            .first()
        )
        if active_stop:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} is already allocated to an active route stop",
            )

        active_assignment = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .first()
        )
        if active_assignment:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} already has an active delivery assignment",
            )

        active_bag = (
            db.query(BagItem)
            .filter(BagItem.parcel_id == parcel.id, BagItem.is_active == True)
            .first()
        )
        if active_bag:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} is sealed/packed in an active consolidation bag",
            )

        active_manifest = (
            db.query(LinehaulManifestItem)
            .filter(LinehaulManifestItem.parcel_id == parcel.id, LinehaulManifestItem.is_active == True)
            .first()
        )
        if active_manifest:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel {parcel.tracking_number} is currently loaded on an active linehaul manifest",
            )

    @staticmethod
    def _resolve_stops(
        db: Session,
        current_user: User,
        branch: Branch,
        stops_input: Optional[List[RouteStopInput]],
        parcel_ids_input: Optional[List[int]],
        strict_lock_check: bool,
    ) -> List[_ResolvedStopInput]:
        normalized_inputs: List[RouteStopInput] = list(stops_input or [])
        seen_parcel_ids = {s.parcel_id for s in normalized_inputs if s.parcel_id is not None}

        if parcel_ids_input:
            for pid in parcel_ids_input:
                if pid in seen_parcel_ids:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail=f"Duplicate parcel_id {pid} provided across stops and parcel_ids",
                    )
                seen_parcel_ids.add(pid)
                normalized_inputs.append(RouteStopInput(parcel_id=pid, stop_type=RouteStopType.DELIVERY))

        if not normalized_inputs:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="At least one stop or parcel_id is required",
            )

        parcels_by_id: Dict[int, Parcel] = {}
        if seen_parcel_ids:
            parcels = (
                db.query(Parcel)
                .options(joinedload(Parcel.origin_branch), joinedload(Parcel.dest_branch))
                .filter(Parcel.id.in_(list(seen_parcel_ids)))
                .all()
            )
            parcels_by_id = {p.id: p for p in parcels}

        resolved: List[_ResolvedStopInput] = []
        for item in normalized_inputs:
            if item.parcel_id is None:
                resolved.append(
                    _ResolvedStopInput(
                        parcel=None,
                        stop_type=item.stop_type,
                        location_name=item.location_name or "Waypoint",
                        address=item.address,
                        latitude=float(item.latitude),
                        longitude=float(item.longitude),
                        coords_source="EXPLICIT",
                        parcel_weight_kg=0.0,
                        priority=0,
                        notes=item.notes,
                        coordinate_source=CoordinateSource.MANUAL,
                        confidence=0.85,
                        verification_status=CoordinateVerificationStatus.VERIFIED,
                        normalized_address=normalize_address(item.address or ""),
                        stop_priority=getattr(item, "priority", StopPriority.NORMAL) or StopPriority.NORMAL,
                        service_minutes=float(getattr(item, "service_minutes", 5.0) or 5.0),
                        time_window_start=getattr(item, "time_window_start", None),
                        time_window_end=getattr(item, "time_window_end", None),
                    )
                )
                continue

            parcel = parcels_by_id.get(item.parcel_id)
            if not parcel:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

            RouteService._verify_parcel_for_route(
                db=db,
                current_user=current_user,
                branch=branch,
                parcel=parcel,
                stop_type=item.stop_type,
                strict_lock_check=strict_lock_check,
            )

            is_pickup = item.stop_type == RouteStopType.PICKUP
            norm_addr = normalize_address(
                (parcel.sender_address if is_pickup else parcel.receiver_address) or "",
                city=(parcel.sender_city if is_pickup else parcel.receiver_city) or "",
                state=(parcel.sender_state if is_pickup else parcel.receiver_state) or "",
                pincode=(parcel.sender_pincode if is_pickup else parcel.receiver_pincode) or "",
            )
            if item.latitude is not None and item.longitude is not None:
                lat, lng = float(item.latitude), float(item.longitude)
                coords_source = "EXPLICIT"
                coord_src = CoordinateSource.MANUAL
                conf = 0.85
                v_stat = CoordinateVerificationStatus.VERIFIED
            elif is_pickup and parcel.origin_latitude is not None and parcel.origin_longitude is not None:
                lat, lng = float(parcel.origin_latitude), float(parcel.origin_longitude)
                coords_source = "PARCEL_STORED"
                coord_src = (
                    parcel.origin_coordinate_source
                    if parcel.origin_coordinate_source and parcel.origin_coordinate_source != CoordinateSource.BRANCH_VICINITY_ESTIMATE
                    else CoordinateSource.VERIFIED_GPS
                )
                conf = parcel.origin_confidence if parcel.origin_confidence is not None else 0.95
                v_stat = parcel.origin_verification_status if parcel.origin_verification_status is not None else CoordinateVerificationStatus.VERIFIED
            elif not is_pickup and parcel.dest_latitude is not None and parcel.dest_longitude is not None:
                lat, lng = float(parcel.dest_latitude), float(parcel.dest_longitude)
                coords_source = "PARCEL_STORED"
                coord_src = (
                    parcel.dest_coordinate_source
                    if parcel.dest_coordinate_source and parcel.dest_coordinate_source != CoordinateSource.BRANCH_VICINITY_ESTIMATE
                    else CoordinateSource.VERIFIED_GPS
                )
                conf = parcel.dest_confidence if parcel.dest_confidence is not None else 0.95
                v_stat = parcel.dest_verification_status if parcel.dest_verification_status is not None else CoordinateVerificationStatus.VERIFIED
            else:
                pincode = (
                    parcel.sender_pincode if is_pickup else parcel.receiver_pincode
                ) or branch.pincode
                lat, lng = derive_branch_vicinity_coords(
                    float(branch.latitude),
                    float(branch.longitude),
                    pincode,
                    parcel.tracking_number,
                )
                coords_source = "BRANCH_VICINITY_ESTIMATE"
                coord_src = CoordinateSource.BRANCH_VICINITY_ESTIMATE
                conf = 0.40
                v_stat = CoordinateVerificationStatus.UNVERIFIED

            default_loc = (
                f"{parcel.sender_name} ({parcel.sender_city})"
                if is_pickup
                else f"{parcel.receiver_name} ({parcel.receiver_city})"
            )
            default_addr = (
                f"{parcel.sender_address}, {parcel.sender_city} {parcel.sender_pincode}"
                if is_pickup
                else f"{parcel.receiver_address}, {parcel.receiver_city} {parcel.receiver_pincode}"
            )
            resolved.append(
                _ResolvedStopInput(
                    parcel=parcel,
                    stop_type=item.stop_type,
                    location_name=item.location_name or default_loc,
                    address=item.address or default_addr,
                    latitude=lat,
                    longitude=lng,
                    coords_source=coords_source,
                    parcel_weight_kg=float(parcel.weight_kg or 0.0),
                    priority=1 if parcel.service_type in PRIORITY_SERVICES else 0,
                    notes=item.notes,
                    coordinate_source=coord_src,
                    confidence=conf,
                    verification_status=v_stat,
                    normalized_address=norm_addr,
                    stop_priority=getattr(item, "priority", StopPriority.NORMAL) or (StopPriority.HIGH if parcel.service_type in PRIORITY_SERVICES else StopPriority.NORMAL),
                    service_minutes=(
                        float(item.service_minutes)
                        if getattr(item, "service_minutes", None) not in (None, 5.0)
                        else __import__("app.ml.recommendations", fromlist=["estimate_predicted_stop_service_minutes"]).estimate_predicted_stop_service_minutes(parcel, base_minutes=5.0)
                    ),
                    time_window_start=getattr(item, "time_window_start", None),
                    time_window_end=getattr(item, "time_window_end", None),
                )
            )
        return resolved

    @staticmethod
    def _get_route_scoped(db: Session, current_user: User, route_id: int) -> DeliveryRoute:
        route = (
            db.query(DeliveryRoute)
            .options(
                joinedload(DeliveryRoute.branch),
                joinedload(DeliveryRoute.vehicle),
                joinedload(DeliveryRoute.driver),
                joinedload(DeliveryRoute.stops).joinedload(RouteStop.parcel),
            )
            .filter(DeliveryRoute.id == route_id)
            .first()
        )
        if not route:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")

        if current_user.role == UserRole.SUPER_ADMIN:
            return route

        if not current_user.organization_id or route.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")

        if current_user.role == UserRole.BRANCH_MANAGER:
            if current_user.branch_id and route.branch_id != current_user.branch_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")
        elif current_user.role == UserRole.DELIVERY_AGENT:
            if route.driver_id != current_user.id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")
        elif current_user.role == UserRole.CUSTOMER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers cannot access internal dispatch routes",
            )
        return route

    @staticmethod
    def _parse_geometry(route_geometry: Optional[str]) -> List[List[float]]:
        if not route_geometry:
            return []
        try:
            parsed = json.loads(route_geometry)
            if isinstance(parsed, list):
                return [[float(pt[0]), float(pt[1])] for pt in parsed if isinstance(pt, (list, tuple)) and len(pt) >= 2]
        except Exception:
            return []
        return []

    @staticmethod
    def to_route_response(route: DeliveryRoute) -> DeliveryRouteResponse:
        max_w = float(route.vehicle.max_weight_kg) if route.vehicle else None
        util_pct = round((float(route.total_weight_kg) / max_w) * 100.0, 1) if max_w and max_w > 0 else None
        saved_pct = (
            round((float(route.distance_saved_km) / float(route.baseline_distance_km)) * 100.0, 1)
            if route.baseline_distance_km and route.baseline_distance_km > 0
            else 0.0
        )
        ordered_stops = sorted(route.stops, key=lambda s: s.sequence_order)
        stop_responses = [
            RouteStopResponse(
                id=s.id,
                route_id=s.route_id,
                parcel_id=s.parcel_id,
                tracking_number=s.parcel.tracking_number if s.parcel else None,
                receiver_name=s.parcel.receiver_name if s.parcel else None,
                parcel_weight_kg=float(s.parcel.weight_kg) if s.parcel else None,
                assignment_id=s.assignment_id,
                sequence_order=s.sequence_order,
                stop_type=s.stop_type,
                priority=getattr(s, "priority", StopPriority.NORMAL) or StopPriority.NORMAL,
                service_minutes=float(getattr(s, "service_minutes", 5.0) or 5.0),
                time_window_start=s.time_window_start,
                time_window_end=s.time_window_end,
                status=s.status,
                is_active=s.is_active,
                location_name=s.location_name,
                address=s.address,
                latitude=s.latitude,
                longitude=s.longitude,
                coords_source=s.coords_source,
                coordinate_source=s.coordinate_source or CoordinateSource.BRANCH_VICINITY_ESTIMATE,
                confidence=s.confidence,
                verification_status=s.verification_status or CoordinateVerificationStatus.UNVERIFIED,
                last_verified_at=s.last_verified_at,
                normalized_address=s.normalized_address,
                distance_from_prev_km=s.distance_from_prev_km,
                eta_minutes_from_start=s.eta_minutes_from_start,
                estimated_arrival_at=s.estimated_arrival_at,
                arrived_at=s.arrived_at,
                completed_at=s.completed_at,
                failure_reason=s.failure_reason,
                notes=s.notes,
            )
            for s in ordered_stops
        ]
        nav_steps: List[Dict[str, Any]] = []
        nav_alts: List[Dict[str, Any]] = []
        if getattr(route, "navigation_steps_json", None):
            try:
                nav_blob = json.loads(route.navigation_steps_json)
                if isinstance(nav_blob, dict):
                    nav_steps = nav_blob.get("steps") or []
                    nav_alts = nav_blob.get("alternatives") or []
                elif isinstance(nav_blob, list):
                    nav_steps = nav_blob
            except Exception:
                pass

        return DeliveryRouteResponse(
            id=route.id,
            route_code=route.route_code,
            organization_id=route.organization_id,
            branch_id=route.branch_id,
            branch_name=route.branch.branch_name if route.branch else None,
            vehicle_id=route.vehicle_id,
            vehicle_number=route.vehicle.vehicle_number if route.vehicle else None,
            vehicle_type=route.vehicle.vehicle_type.value if route.vehicle else None,
            vehicle_max_weight_kg=max_w,
            driver_id=route.driver_id,
            driver_name=route.driver.full_name if route.driver else None,
            status=route.status,
            is_active_dispatch=route.is_active_dispatch,
            optimization_objective=route.optimization_objective,
            provider_used=route.provider_used,
            is_fallback=route.is_fallback,
            fallback_reason=route.fallback_reason,
            return_to_hub=route.return_to_hub,
            start_latitude=route.start_latitude,
            start_longitude=route.start_longitude,
            total_distance_km=route.total_distance_km,
            baseline_distance_km=route.baseline_distance_km,
            distance_saved_km=route.distance_saved_km,
            distance_saved_pct=saved_pct,
            estimated_duration_min=route.estimated_duration_min,
            total_weight_kg=route.total_weight_kg,
            utilization_pct=util_pct,
            total_stops=route.total_stops,
            completed_stops=route.completed_stops,
            geometry_points=RouteService._parse_geometry(route.route_geometry),
            planned_polyline=route.planned_polyline,
            navigation_steps=nav_steps,
            alternatives=nav_alts,
            optimization_summary=route.optimization_summary,
            current_latitude=route.current_latitude,
            current_longitude=route.current_longitude,
            last_telemetry_at=route.last_telemetry_at,
            eta_source=route.eta_source,
            eta_calculated_at=route.eta_calculated_at,
            current_eta_ist=route_deviation_service.format_ist_iso(route.current_eta_at),
            remaining_distance_km=float(route.remaining_distance_km if route.remaining_distance_km is not None else route.total_distance_km),
            remaining_duration_min=float(route.remaining_duration_min if route.remaining_duration_min is not None else route.estimated_duration_min),
            deviation_status=route.deviation_status,
            notes=route.notes,
            version_id=route.version_id,
            idempotency_key=route.idempotency_key,
            has_low_confidence_stops=route.has_low_confidence_stops,
            low_confidence_override_reason=route.low_confidence_override_reason,
            low_confidence_overridden_by_id=route.low_confidence_overridden_by_id,
            low_confidence_overridden_at=route.low_confidence_overridden_at,
            dispatched_at=route.dispatched_at,
            started_at=route.started_at,
            completed_at=route.completed_at,
            cancelled_at=route.cancelled_at,
            created_at=route.created_at,
            updated_at=route.updated_at,
            stops=stop_responses,
        )

    @staticmethod
    def preview_route(
        db: Session, current_user: User, req: RoutePreviewRequest
    ) -> RoutePreviewResponse:
        RouteService._ensure_manager(current_user)
        branch = RouteService._validate_branch(db, current_user, req.branch_id)

        vehicle: Optional[Vehicle] = None
        if req.vehicle_id is not None:
            vehicle = verify_vehicle_tenant(db, current_user, req.vehicle_id)
            if vehicle.organization_id != branch.organization_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Selected vehicle belongs to a different organization",
                )
            if vehicle.branch_id is not None and vehicle.branch_id != branch.id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Vehicle {vehicle.vehicle_number} belongs to a different branch hub",
                )

        resolved_stops = RouteService._resolve_stops(
            db=db,
            current_user=current_user,
            branch=branch,
            stops_input=req.stops,
            parcel_ids_input=req.parcel_ids,
            strict_lock_check=False,
        )

        total_weight = round(sum(s.parcel_weight_kg for s in resolved_stops), 2)
        waypoints = [
            Waypoint(
                index=idx,
                latitude=s.latitude,
                longitude=s.longitude,
                label=s.location_name,
                priority=s.priority,
            )
            for idx, s in enumerate(resolved_stops)
        ]

        comp: RouteComputationResult = RoutingEngine.compute_route(
            start=(float(branch.latitude), float(branch.longitude)),
            waypoints=waypoints,
            vehicle_type=vehicle.vehicle_type if vehicle else VehicleType.VAN,
            objective=req.objective.value,
            provider=req.provider,
            return_to_hub=req.return_to_hub,
        )

        low_conf_count = sum(
            1
            for s in resolved_stops
            if s.coordinate_source == CoordinateSource.BRANCH_VICINITY_ESTIMATE
            or (s.confidence is not None and s.confidence < 0.60)
        )
        has_low_conf = bool(low_conf_count > 0)

        preview_stops: List[RoutePreviewStop] = []
        cum_eta = 0.0
        for seq_pos, orig_idx in enumerate(comp.ordered_indices):
            s = resolved_stops[orig_idx]
            leg_dist = comp.leg_distances_km[seq_pos] if seq_pos < len(comp.leg_distances_km) else 0.0
            leg_dur = comp.leg_durations_min[seq_pos] if seq_pos < len(comp.leg_durations_min) else 0.0
            cum_eta = round(cum_eta + leg_dur, 1)
            preview_stops.append(
                RoutePreviewStop(
                    sequence_order=seq_pos + 1,
                    parcel_id=s.parcel.id if s.parcel else None,
                    tracking_number=s.parcel.tracking_number if s.parcel else None,
                    stop_type=s.stop_type,
                    location_name=s.location_name,
                    address=s.address,
                    latitude=s.latitude,
                    longitude=s.longitude,
                    coords_source=s.coords_source,
                    coordinate_source=s.coordinate_source,
                    confidence=s.confidence,
                    verification_status=s.verification_status,
                    parcel_weight_kg=s.parcel_weight_kg,
                    distance_from_prev_km=round(leg_dist, 3),
                    eta_minutes_from_start=cum_eta,
                )
            )

        max_w = float(vehicle.max_weight_kg) if vehicle else None
        util_pct = round((total_weight / max_w) * 100.0, 1) if max_w and max_w > 0 else None
        cap_exceeded = bool(max_w is not None and total_weight > max_w)

        return RoutePreviewResponse(
            branch_id=branch.id,
            branch_name=branch.branch_name,
            start_latitude=float(branch.latitude),
            start_longitude=float(branch.longitude),
            vehicle_id=vehicle.id if vehicle else None,
            vehicle_number=vehicle.vehicle_number if vehicle else None,
            vehicle_max_weight_kg=max_w,
            total_weight_kg=total_weight,
            utilization_pct=util_pct,
            capacity_exceeded=cap_exceeded,
            objective=req.objective,
            return_to_hub=req.return_to_hub,
            provider_used=comp.provider_used,
            is_fallback=comp.is_fallback,
            fallback_reason=comp.fallback_reason,
            has_low_confidence_stops=has_low_conf,
            low_confidence_stops_count=low_conf_count,
            baseline_distance_km=comp.baseline_distance_km,
            total_distance_km=comp.total_distance_km,
            distance_saved_km=comp.distance_saved_km,
            distance_saved_pct=comp.distance_saved_pct,
            estimated_duration_min=comp.total_duration_min,
            geometry_points=[[float(lat), float(lng)] for lat, lng in comp.geometry_points],
            stops=preview_stops,
        )

    @staticmethod
    def create_route(
        db: Session, current_user: User, req: RouteCreateRequest
    ) -> DeliveryRouteResponse:
        RouteService._ensure_manager(current_user)
        branch = RouteService._validate_branch(db, current_user, req.branch_id)
        resolved_stops = RouteService._resolve_stops(
            db=db,
            current_user=current_user,
            branch=branch,
            stops_input=req.stops,
            parcel_ids_input=req.parcel_ids,
            strict_lock_check=True,
        )

        total_weight = round(sum(s.parcel_weight_kg for s in resolved_stops), 2)
        vehicle: Optional[Vehicle] = None
        if req.vehicle_id is not None:
            vehicle = RouteService._validate_vehicle(
                db, current_user, branch, req.vehicle_id, total_weight_kg=total_weight
            )
        driver: Optional[User] = None
        if req.driver_id is not None:
            driver = RouteService._validate_driver(db, current_user, branch, req.driver_id)

        waypoints = [
            Waypoint(
                index=idx,
                latitude=s.latitude,
                longitude=s.longitude,
                label=s.location_name,
                priority=s.priority,
            )
            for idx, s in enumerate(resolved_stops)
        ]
        comp = RoutingEngine.compute_route(
            start=(float(branch.latitude), float(branch.longitude)),
            waypoints=waypoints,
            vehicle_type=vehicle.vehicle_type if vehicle else VehicleType.VAN,
            objective=req.objective.value,
            provider=req.provider,
            return_to_hub=req.return_to_hub,
        )

        now = datetime.now(timezone.utc)
        has_low_conf = any(
            s.coordinate_source == CoordinateSource.BRANCH_VICINITY_ESTIMATE
            or (s.confidence is not None and s.confidence < 0.60)
            for s in resolved_stops
        )
        route = DeliveryRoute(
            route_code=RouteService._generate_route_code(db, branch),
            organization_id=branch.organization_id,
            branch_id=branch.id,
            vehicle_id=vehicle.id if vehicle else None,
            driver_id=driver.id if driver else None,
            status=RouteStatus.PLANNED,
            is_active_dispatch=False,
            optimization_objective=req.objective,
            provider_used=comp.provider_used,
            is_fallback=comp.is_fallback,
            fallback_reason=comp.fallback_reason,
            return_to_hub=req.return_to_hub,
            has_low_confidence_stops=has_low_conf,
            start_latitude=float(branch.latitude),
            start_longitude=float(branch.longitude),
            total_distance_km=comp.total_distance_km,
            baseline_distance_km=comp.baseline_distance_km,
            distance_saved_km=comp.distance_saved_km,
            estimated_duration_min=comp.total_duration_min,
            total_weight_kg=total_weight,
            total_stops=len(resolved_stops),
            completed_stops=0,
            route_geometry=json.dumps([[float(lat), float(lng)] for lat, lng in comp.geometry_points]),
            notes=req.notes,
            created_by_id=current_user.id,
        )

        try:
            db.add(route)
            db.flush()

            cum_eta = 0.0
            for seq_pos, orig_idx in enumerate(comp.ordered_indices):
                s = resolved_stops[orig_idx]
                leg_dist = comp.leg_distances_km[seq_pos] if seq_pos < len(comp.leg_distances_km) else 0.0
                leg_dur = comp.leg_durations_min[seq_pos] if seq_pos < len(comp.leg_durations_min) else 0.0
                cum_eta = round(cum_eta + leg_dur, 1)
                db.add(
                    RouteStop(
                        route_id=route.id,
                        parcel_id=s.parcel.id if s.parcel else None,
                        sequence_order=seq_pos + 1,
                        stop_type=s.stop_type,
                        priority=s.stop_priority,
                        service_minutes=s.service_minutes,
                        service_duration_min=s.service_minutes,
                        time_window_start=s.time_window_start,
                        time_window_end=s.time_window_end,
                        status=RouteStopStatus.PENDING,
                        is_active=(s.parcel is not None),
                        location_name=s.location_name,
                        address=s.address,
                        latitude=s.latitude,
                        longitude=s.longitude,
                        coords_source=s.coords_source,
                        coordinate_source=s.coordinate_source,
                        confidence=s.confidence,
                        verification_status=s.verification_status,
                        normalized_address=s.normalized_address,
                        last_verified_at=now,
                        distance_from_prev_km=round(leg_dist, 3),
                        eta_minutes_from_start=cum_eta,
                        estimated_arrival_at=now + timedelta(minutes=cum_eta),
                        notes=s.notes,
                    )
                )
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="One or more parcels or resources were claimed concurrently by another route",
            )

        return RouteService.get_route(db, current_user, route.id)

    @staticmethod
    def list_routes(
        db: Session,
        current_user: User,
        branch_id: Optional[int] = None,
        status_filter: Optional[RouteStatus] = None,
        vehicle_id: Optional[int] = None,
        driver_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 50,
        scoped_org_id: Optional[int] = None,
    ) -> List[DeliveryRouteResponse]:
        if current_user.role == UserRole.CUSTOMER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers cannot access internal dispatch routes",
            )

        q = db.query(DeliveryRoute).options(
            joinedload(DeliveryRoute.branch),
            joinedload(DeliveryRoute.vehicle),
            joinedload(DeliveryRoute.driver),
            joinedload(DeliveryRoute.stops).joinedload(RouteStop.parcel),
        )

        if current_user.role == UserRole.SUPER_ADMIN:
            if scoped_org_id:
                q = q.filter(DeliveryRoute.organization_id == scoped_org_id)
        else:
            if not current_user.organization_id:
                return []
            q = q.filter(DeliveryRoute.organization_id == current_user.organization_id)
            if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
                q = q.filter(DeliveryRoute.branch_id == current_user.branch_id)
            elif current_user.role == UserRole.DELIVERY_AGENT:
                q = q.filter(DeliveryRoute.driver_id == current_user.id)

        if branch_id is not None:
            q = q.filter(DeliveryRoute.branch_id == branch_id)
        if status_filter is not None:
            q = q.filter(DeliveryRoute.status == status_filter)
        if vehicle_id is not None:
            q = q.filter(DeliveryRoute.vehicle_id == vehicle_id)
        if driver_id is not None:
            q = q.filter(DeliveryRoute.driver_id == driver_id)

        routes = q.order_by(DeliveryRoute.id.desc()).offset(skip).limit(limit).all()
        return [RouteService.to_route_response(r) for r in routes]

    @staticmethod
    def get_route(db: Session, current_user: User, route_id: int) -> DeliveryRouteResponse:
        route = RouteService._get_route_scoped(db, current_user, route_id)
        return RouteService.to_route_response(route)

    @staticmethod
    def reoptimize_route(
        db: Session, current_user: User, route_id: int, req: RouteReoptimizeRequest
    ) -> DeliveryRouteResponse:
        RouteService._ensure_manager(current_user)
        route = RouteService._get_route_scoped(db, current_user, route_id)
        return RouteService._execute_reoptimize(db, current_user, route, req)

    @staticmethod
    def driver_optimize_route(
        db: Session, current_user: User, route_id: int, req: RouteReoptimizeRequest
    ) -> DeliveryRouteResponse:
        route = RouteService._get_route_scoped(db, current_user, route_id)
        if current_user.role == UserRole.DELIVERY_AGENT:
            if route.driver_id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Delivery agents may only optimize routes assigned directly to them",
                )
        else:
            RouteService._ensure_manager(current_user)
        return RouteService._execute_reoptimize(db, current_user, route, req)

    @staticmethod
    def _execute_reoptimize(
        db: Session, current_user: User, route: DeliveryRoute, req: RouteReoptimizeRequest
    ) -> DeliveryRouteResponse:
        if req.idempotency_key:
            if route.idempotency_key == req.idempotency_key:
                return RouteService.to_route_response(route)
            route.idempotency_key = req.idempotency_key

        if route.status in (RouteStatus.COMPLETED, RouteStatus.CANCELLED):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot re-optimize a route in '{route.status.value}' status",
            )
        if req.expected_version_id is not None and route.version_id != req.expected_version_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Route version conflict (expected {req.expected_version_id}, current {route.version_id})",
            )

        ordered_stops = sorted(route.stops, key=lambda s: s.sequence_order)
        if not ordered_stops:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Route has no stops to re-optimize",
            )

        # Keep all already-progressed stops fixed ahead of mutable pending/en-route stops
        fixed_prefix = [s for s in ordered_stops if s.status not in MUTABLE_STOP_STATUSES]
        mutable_stops = [s for s in ordered_stops if s.status in MUTABLE_STOP_STATUSES]

        if not mutable_stops:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="All stops on this route are already completed or arrived; nothing remains to reorder",
            )

        return_to_hub = req.return_to_hub if req.return_to_hub is not None else route.return_to_hub
        if req.objective == RouteObjective.MANUAL:
            if not req.manual_stop_ids or set(req.manual_stop_ids) != {s.id for s in mutable_stops}:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="manual_stop_ids must contain the exact set of pending/en-route stop IDs on this route",
                )
            stops_by_id = {s.id: s for s in mutable_stops}
            input_stops = [stops_by_id[sid] for sid in req.manual_stop_ids]
        else:
            input_stops = list(mutable_stops)

        hub_lat = float(route.start_latitude or (route.branch.latitude if route.branch else 0.0))
        hub_lng = float(route.start_longitude or (route.branch.longitude if route.branch else 0.0))
        start_coord = (
            (float(fixed_prefix[-1].latitude), float(fixed_prefix[-1].longitude))
            if fixed_prefix
            else (hub_lat, hub_lng)
        )

        waypoints = [
            Waypoint(
                index=idx,
                latitude=s.latitude,
                longitude=s.longitude,
                label=s.location_name,
                priority=1 if (s.parcel and s.parcel.service_type in PRIORITY_SERVICES) else 0,
            )
            for idx, s in enumerate(input_stops)
        ]
        veh_type = route.vehicle.vehicle_type if route.vehicle else VehicleType.VAN
        comp = RoutingEngine.compute_route(
            start=start_coord,
            waypoints=waypoints,
            vehicle_type=veh_type,
            objective=req.objective.value,
            provider=req.provider,
            return_to_hub=(return_to_hub and not fixed_prefix),
        )

        reordered_mutable = [input_stops[idx] for idx in comp.ordered_indices]
        new_full_stops = fixed_prefix + reordered_mutable

        now = datetime.now(timezone.utc)
        fixed_dist = round(sum(float(s.distance_from_prev_km or 0.0) for s in fixed_prefix), 3)
        fixed_eta = float(fixed_prefix[-1].eta_minutes_from_start) if fixed_prefix else 0.0
        cum_eta = fixed_eta

        for pos, stop_obj in enumerate(reordered_mutable):
            leg_dist = comp.leg_distances_km[pos] if pos < len(comp.leg_distances_km) else 0.0
            leg_dur = comp.leg_durations_min[pos] if pos < len(comp.leg_durations_min) else 0.0
            cum_eta = round(cum_eta + leg_dur, 1)
            stop_obj.sequence_order = len(fixed_prefix) + pos + 1
            stop_obj.distance_from_prev_km = round(leg_dist, 3)
            stop_obj.eta_minutes_from_start = cum_eta
            stop_obj.estimated_arrival_at = now + timedelta(minutes=cum_eta)

        # Build complete route geometry starting at depot through all ordered stops
        full_geom: List[List[float]] = [[round(hub_lat, 6), round(hub_lng, 6)]]
        if not fixed_prefix and comp.geometry_points:
            full_geom = [[float(lat), float(lng)] for lat, lng in comp.geometry_points]
        else:
            for fs_idx, fs in enumerate(fixed_prefix):
                fs.sequence_order = fs_idx + 1
                full_geom.append([round(fs.latitude, 6), round(fs.longitude, 6)])
            for lat, lng in comp.geometry_points[1:]:
                full_geom.append([float(lat), float(lng)])
            if return_to_hub and fixed_prefix:
                tail = new_full_stops[-1]
                back_km = round(estimate_road_distance_km(tail.latitude, tail.longitude, hub_lat, hub_lng), 3)
                back_min = (back_km / VEHICLE_SPEED_KMH.get(veh_type, 35.0)) * 60.0
                cum_eta = round(cum_eta + back_min, 1)
                full_geom.append([round(hub_lat, 6), round(hub_lng, 6)])
                comp_tail_dist = back_km
            else:
                comp_tail_dist = 0.0
            route_total_extra = comp_tail_dist
        if not fixed_prefix:
            route_total_extra = 0.0

        total_distance = round(fixed_dist + comp.total_distance_km + route_total_extra, 2)
        baseline_distance = max(route.baseline_distance_km or 0.0, total_distance) if route.status != RouteStatus.PLANNED else comp.baseline_distance_km
        if req.objective == RouteObjective.MANUAL:
            # Keep original unoptimized baseline when manually reordering so savings accurately reflect manual vs baseline
            baseline_distance = max(route.baseline_distance_km or 0.0, comp.baseline_distance_km)
        saved_km = round(max(0.0, baseline_distance - total_distance), 2)

        route.optimization_objective = req.objective
        route.return_to_hub = return_to_hub
        route.provider_used = comp.provider_used
        route.is_fallback = comp.is_fallback
        route.fallback_reason = comp.fallback_reason
        route.baseline_distance_km = round(baseline_distance, 2)
        route.total_distance_km = total_distance
        route.distance_saved_km = saved_km
        route.estimated_duration_min = comp.total_duration_min if not fixed_prefix else round(cum_eta, 1)
        route.route_geometry = json.dumps(full_geom)
        route.updated_at = now
        record_audit_log(
            db,
            action="ROUTE_REOPTIMIZED",
            resource_type="ROUTE",
            resource_id=route.route_code,
            actor=current_user,
            organization_id=route.organization_id,
            details={
                "objective": req.objective.value if hasattr(req.objective, "value") else str(req.objective),
                "total_distance_km": total_distance,
            },
        )

        try:
            db.commit()
        except StaleDataError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Route was modified concurrently. Please refresh and retry.",
            )

        route_event_broadcaster.broadcast(
            str(route.id),
            "ROUTE_REOPTIMIZED",
            {
                "route_id": route.id,
                "route_code": route.route_code,
                "total_distance_km": float(route.total_distance_km or 0.0),
                "total_duration_min": float(route.estimated_duration_min or 0.0),
            },
        )

        return RouteService.get_route(db, current_user, route.id)

    @staticmethod
    def dispatch_route(
        db: Session, current_user: User, route_id: int, req: RouteDispatchRequest
    ) -> DeliveryRouteResponse:
        RouteService._ensure_manager(current_user)
        route = RouteService._get_route_scoped(db, current_user, route_id)

        if req.idempotency_key:
            existing_dispatch = (
                db.query(DeliveryRoute)
                .filter(DeliveryRoute.idempotency_key == req.idempotency_key)
                .first()
            )
            if existing_dispatch:
                return RouteService.to_route_response(existing_dispatch)
            route.idempotency_key = req.idempotency_key

        if route.status != RouteStatus.PLANNED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Only PLANNED routes can be dispatched (current: '{route.status.value}')",
            )
        if req.expected_version_id is not None and route.version_id != req.expected_version_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Route version conflict (expected {req.expected_version_id}, current {route.version_id})",
            )

        if route.has_low_confidence_stops:
            override = (req.low_confidence_override_reason or "").strip()
            if len(override) < 10:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        "Automatic dispatch blocked: route contains low-confidence or estimated coordinates. "
                        "An authorized manager must provide a low_confidence_override_reason with at least 10 characters."
                    ),
                )
            route.low_confidence_override_reason = override
            route.low_confidence_overridden_by_id = current_user.id
            route.low_confidence_overridden_at = datetime.now(timezone.utc)

        ordered_stops = sorted(route.stops, key=lambda s: s.sequence_order)
        if not ordered_stops:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot dispatch an empty route with zero stops",
            )

        vehicle_id = req.vehicle_id or route.vehicle_id
        driver_id = req.driver_id or route.driver_id
        if not vehicle_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A vehicle_id must be selected before dispatching a route",
            )
        if not driver_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A driver_id must be selected before dispatching a route",
            )

        branch = RouteService._validate_branch(db, current_user, route.branch_id)
        vehicle = RouteService._validate_vehicle(
            db,
            current_user,
            branch,
            vehicle_id,
            total_weight_kg=float(route.total_weight_kg or 0.0),
            require_available=True,
            exclude_route_id=route.id,
        )
        driver = RouteService._validate_driver(db, current_user, branch, driver_id)

        active_driver_route = (
            db.query(DeliveryRoute)
            .filter(
                DeliveryRoute.driver_id == driver.id,
                DeliveryRoute.is_active_dispatch == True,
                DeliveryRoute.id != route.id,
            )
            .first()
        )
        if active_driver_route:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Driver '{driver.full_name}' is already assigned to active dispatch route {active_driver_route.route_code}",
            )

        # Atomic conditional CAS lock on vehicle eliminates double-dispatch races
        veh_lock = db.execute(
            update(Vehicle)
            .where(Vehicle.id == vehicle.id, Vehicle.status == VehicleStatus.AVAILABLE)
            .values(status=VehicleStatus.ASSIGNED)
        )
        if veh_lock.rowcount == 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Vehicle {vehicle.vehicle_number} was dispatched concurrently; please retry with another vehicle",
            )

        now = datetime.now(timezone.utc)
        broadcasts: List[Dict[str, Any]] = []

        try:
            for stop_obj in ordered_stops:
                stop_obj.estimated_arrival_at = now + timedelta(minutes=float(stop_obj.eta_minutes_from_start or 0.0))
                parcel = stop_obj.parcel
                if not parcel:
                    continue

                if parcel.delivery_status in TERMINAL_PARCEL_STATUSES or parcel.delivery_status == ParcelStatus.ON_HOLD:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Parcel {parcel.tracking_number} cannot be dispatched in '{parcel.delivery_status.value}' status",
                    )

                existing_assign = (
                    db.query(DeliveryAssignment)
                    .filter(
                        DeliveryAssignment.parcel_id == parcel.id,
                        DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                    )
                    .first()
                )
                if existing_assign:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Parcel {parcel.tracking_number} already has an active delivery assignment",
                    )

                active_bag = (
                    db.query(BagItem)
                    .filter(BagItem.parcel_id == parcel.id, BagItem.is_active == True)
                    .first()
                )
                active_manifest = (
                    db.query(LinehaulManifestItem)
                    .filter(LinehaulManifestItem.parcel_id == parcel.id, LinehaulManifestItem.is_active == True)
                    .first()
                )
                if active_bag or active_manifest:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Parcel {parcel.tracking_number} is locked on an active linehaul bag or manifest",
                    )

                assign_type = (
                    AssignmentType.PICKUP
                    if stop_obj.stop_type == RouteStopType.PICKUP
                    else AssignmentType.LAST_MILE
                )
                assignment = DeliveryAssignment(
                    parcel_id=parcel.id,
                    employee_id=driver.id,
                    vehicle_id=vehicle.id,
                    assignment_type=assign_type,
                    status=AssignmentStatus.ASSIGNED,
                    notes=f"Route {route.route_code} Stop #{stop_obj.sequence_order}",
                )
                db.add(assignment)
                db.flush()
                stop_obj.assignment_id = assignment.id

                remarks = (
                    f"Dispatched on route {route.route_code} "
                    f"(Stop #{stop_obj.sequence_order}, Vehicle {vehicle.vehicle_number})"
                )
                if stop_obj.stop_type == RouteStopType.PICKUP:
                    if parcel.delivery_status == ParcelStatus.BOOKED:
                        ShipmentStateMachine.transition(
                            db=db,
                            current_user=current_user,
                            parcel=parcel,
                            to_status=ParcelStatus.PICKUP_SCHEDULED,
                            remarks=remarks,
                            location_name=branch.branch_name,
                            branch_id=branch.id,
                            source="ROUTE_DISPATCH",
                            commit=False,
                        )
                        broadcasts.append(
                            {
                                "tracking_number": parcel.tracking_number,
                                "to_status": ParcelStatus.PICKUP_SCHEDULED,
                                "location": branch.branch_name,
                                "remarks": remarks,
                                "timestamp": now,
                            }
                        )
                    elif parcel.delivery_status != ParcelStatus.PICKUP_SCHEDULED:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"Parcel {parcel.tracking_number} is not eligible for PICKUP dispatch ({parcel.delivery_status.value})",
                        )
                else:
                    if parcel.delivery_status not in DELIVERY_ELIGIBLE_STATUSES:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=f"Parcel {parcel.tracking_number} is not eligible for DELIVERY dispatch ({parcel.delivery_status.value})",
                        )
                    ShipmentStateMachine.transition(
                        db=db,
                        current_user=current_user,
                        parcel=parcel,
                        to_status=ParcelStatus.OUT_FOR_DELIVERY,
                        remarks=remarks,
                        location_name=branch.branch_name,
                        branch_id=branch.id,
                        source="ROUTE_DISPATCH",
                        commit=False,
                    )
                    broadcasts.append(
                        {
                            "tracking_number": parcel.tracking_number,
                            "to_status": ParcelStatus.OUT_FOR_DELIVERY,
                            "location": branch.branch_name,
                            "remarks": remarks,
                            "timestamp": now,
                        }
                    )

            route.vehicle_id = vehicle.id
            route.driver_id = driver.id
            route.status = RouteStatus.DISPATCHED
            route.is_active_dispatch = True
            route.dispatched_at = now
            route.updated_at = now
            if req.notes:
                route.notes = f"{route.notes} | Dispatch: {req.notes}" if route.notes else req.notes

            db.commit()
        except HTTPException:
            db.rollback()
            raise
        except (IntegrityError, StaleDataError):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent dispatch conflict on route, vehicle, or parcel; please refresh and retry",
            )
        except Exception:
            db.rollback()
            raise

        for b in broadcasts:
            ShipmentStateMachine.broadcast_milestone(**b)

        route_event_broadcaster.broadcast(
            str(route.id),
            "ROUTE_DISPATCHED",
            {
                "route_id": route.id,
                "route_code": route.route_code,
                "driver_id": route.driver_id,
                "vehicle_id": route.vehicle_id,
            },
        )
        route_event_broadcaster.broadcast(
            str(route.id),
            "DRIVER_ASSIGNED",
            {
                "route_id": route.id,
                "route_code": route.route_code,
                "driver_id": route.driver_id,
                "vehicle_id": route.vehicle_id,
            },
        )

        return RouteService.get_route(db, current_user, route.id)

    @staticmethod
    def start_route(db: Session, current_user: User, route_id: int) -> DeliveryRouteResponse:
        route = RouteService._get_route_scoped(db, current_user, route_id)
        if route.status != RouteStatus.DISPATCHED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Only DISPATCHED routes can be started (current: '{route.status.value}')",
            )

        now = datetime.now(timezone.utc)
        route.status = RouteStatus.IN_PROGRESS
        route.started_at = now
        route.updated_at = now
        est_dur = float(route.estimated_duration_min or 0.0)
        if not route.original_eta_at and est_dur > 0:
            route.original_eta_at = now + timedelta(minutes=est_dur)
        route.current_eta_at = route.original_eta_at or (now + timedelta(minutes=est_dur))
        route.remaining_distance_km = float(route.total_distance_km or 0.0)
        route.remaining_duration_min = est_dur
        if route.vehicle and route.vehicle.status in (VehicleStatus.AVAILABLE, VehicleStatus.ASSIGNED):
            route.vehicle.status = VehicleStatus.IN_TRANSIT

        ordered_stops = sorted(route.stops, key=lambda s: s.sequence_order)
        for s in ordered_stops:
            if s.assignment and s.assignment.status == AssignmentStatus.ASSIGNED:
                s.assignment.status = AssignmentStatus.IN_PROGRESS
        first_pending = next((s for s in ordered_stops if s.status == RouteStopStatus.PENDING), None)
        if first_pending:
            first_pending.status = RouteStopStatus.EN_ROUTE

        db.commit()
        route_event_broadcaster.broadcast(
            str(route.id),
            "ROUTE_STARTED",
            {
                "route_id": route.id,
                "route_code": route.route_code,
                "started_at": now.isoformat(),
            },
        )
        return RouteService.get_route(db, current_user, route.id)

    @staticmethod
    def update_stop_status(
        db: Session,
        current_user: User,
        route_id: int,
        stop_id: int,
        req: RouteStopUpdateRequest,
    ) -> DeliveryRouteResponse:
        route = RouteService._get_route_scoped(db, current_user, route_id)
        if route.status not in (RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Stops can only be updated on DISPATCHED or IN_PROGRESS routes (current: '{route.status.value}')",
            )

        stop_obj = next((s for s in route.stops if s.id == stop_id), None)
        if not stop_obj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route stop not found")

        if stop_obj.status in TERMINAL_STOP_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Stop #{stop_obj.sequence_order} is already finalized ('{stop_obj.status.value}')",
            )
        if req.status == RouteStopStatus.PENDING:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot revert an active stop back to PENDING",
            )

        now = datetime.now(timezone.utc)
        if route.status == RouteStatus.DISPATCHED:
            route.status = RouteStatus.IN_PROGRESS
            route.started_at = route.started_at or now
            if route.vehicle and route.vehicle.status in (VehicleStatus.AVAILABLE, VehicleStatus.ASSIGNED):
                route.vehicle.status = VehicleStatus.IN_TRANSIT

        broadcasts: List[Dict[str, Any]] = []
        lat = req.latitude if req.latitude is not None else stop_obj.latitude
        lng = req.longitude if req.longitude is not None else stop_obj.longitude

        try:
            if req.status in (RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED):
                stop_obj.status = req.status
                if req.status == RouteStopStatus.ARRIVED and not stop_obj.arrived_at:
                    stop_obj.arrived_at = now
                if stop_obj.assignment and stop_obj.assignment.status == AssignmentStatus.ASSIGNED:
                    stop_obj.assignment.status = AssignmentStatus.IN_PROGRESS
                if req.notes:
                    stop_obj.notes = req.notes

            elif req.status == RouteStopStatus.COMPLETED:
                stop_obj.status = RouteStopStatus.COMPLETED
                stop_obj.arrived_at = stop_obj.arrived_at or now
                stop_obj.completed_at = now
                stop_obj.is_active = False
                if req.notes:
                    stop_obj.notes = req.notes

                parcel = stop_obj.parcel
                if parcel:
                    target_status = (
                        ParcelStatus.PICKED_UP
                        if stop_obj.stop_type == RouteStopType.PICKUP
                        else ParcelStatus.DELIVERED
                    )
                    if parcel.delivery_status != target_status:
                        remarks = f"Completed on route {route.route_code} stop #{stop_obj.sequence_order} at {stop_obj.location_name}"
                        ShipmentStateMachine.transition(
                            db=db,
                            current_user=current_user,
                            parcel=parcel,
                            to_status=target_status,
                            remarks=remarks,
                            location_name=stop_obj.location_name,
                            branch_id=route.branch_id,
                            latitude=lat,
                            longitude=lng,
                            source="ROUTE_STOP_COMPLETE",
                            commit=False,
                        )
                        broadcasts.append(
                            {
                                "tracking_number": parcel.tracking_number,
                                "to_status": target_status,
                                "location": stop_obj.location_name,
                                "latitude": lat,
                                "longitude": lng,
                                "remarks": remarks,
                                "timestamp": now,
                            }
                        )
                if stop_obj.assignment and stop_obj.assignment.status != AssignmentStatus.COMPLETED:
                    stop_obj.assignment.status = AssignmentStatus.COMPLETED
                    stop_obj.assignment.completed_at = now

            elif req.status == RouteStopStatus.FAILED:
                stop_obj.status = RouteStopStatus.FAILED
                stop_obj.completed_at = now
                stop_obj.is_active = False
                stop_obj.failure_reason = req.failure_reason
                if req.notes:
                    stop_obj.notes = req.notes

                parcel = stop_obj.parcel
                if parcel:
                    if stop_obj.stop_type == RouteStopType.DELIVERY and parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
                        remarks = f"Delivery failed on route {route.route_code} stop #{stop_obj.sequence_order}: {req.failure_reason}"
                        ShipmentStateMachine.transition(
                            db=db,
                            current_user=current_user,
                            parcel=parcel,
                            to_status=ParcelStatus.DELIVERY_FAILED,
                            remarks=remarks,
                            location_name=stop_obj.location_name,
                            branch_id=route.branch_id,
                            latitude=lat,
                            longitude=lng,
                            source="ROUTE_STOP_FAILED",
                            commit=False,
                        )
                        broadcasts.append(
                            {
                                "tracking_number": parcel.tracking_number,
                                "to_status": ParcelStatus.DELIVERY_FAILED,
                                "location": stop_obj.location_name,
                                "latitude": lat,
                                "longitude": lng,
                                "remarks": remarks,
                                "timestamp": now,
                            }
                        )
                    elif (
                        stop_obj.stop_type == RouteStopType.PICKUP
                        and parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED
                        and current_user.role in (UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN)
                    ):
                        remarks = f"Pickup failed on route {route.route_code} stop #{stop_obj.sequence_order}: {req.failure_reason}"
                        ShipmentStateMachine.transition(
                            db=db,
                            current_user=current_user,
                            parcel=parcel,
                            to_status=ParcelStatus.BOOKED,
                            remarks=remarks,
                            location_name=stop_obj.location_name,
                            branch_id=route.branch_id,
                            latitude=lat,
                            longitude=lng,
                            source="ROUTE_STOP_FAILED",
                            commit=False,
                        )
                        broadcasts.append(
                            {
                                "tracking_number": parcel.tracking_number,
                                "to_status": ParcelStatus.BOOKED,
                                "location": stop_obj.location_name,
                                "latitude": lat,
                                "longitude": lng,
                                "remarks": remarks,
                                "timestamp": now,
                            }
                        )

                if stop_obj.assignment:
                    stop_obj.assignment.status = AssignmentStatus.FAILED
                    stop_obj.assignment.completed_at = now

            elif req.status == RouteStopStatus.SKIPPED:
                stop_obj.status = RouteStopStatus.SKIPPED
                stop_obj.completed_at = now
                stop_obj.is_active = False
                if req.notes:
                    stop_obj.notes = req.notes

                if stop_obj.assignment and stop_obj.assignment.status in (
                    AssignmentStatus.ASSIGNED,
                    AssignmentStatus.IN_PROGRESS,
                ):
                    stop_obj.assignment.status = AssignmentStatus.CANCELLED
                    stop_obj.assignment.completed_at = now

                parcel = stop_obj.parcel
                if parcel:
                    if stop_obj.stop_type == RouteStopType.DELIVERY and parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
                        remarks = f"Stop #{stop_obj.sequence_order} skipped on route {route.route_code}; returned parcel to branch pool"
                        ShipmentStateMachine.transition(
                            db=db,
                            current_user=current_user,
                            parcel=parcel,
                            to_status=ParcelStatus.AT_DESTINATION_BRANCH,
                            remarks=remarks,
                            location_name=route.branch.branch_name if route.branch else "Branch Hub",
                            branch_id=route.branch_id,
                            source="ROUTE_STOP_SKIPPED",
                            commit=False,
                        )
                        broadcasts.append(
                            {
                                "tracking_number": parcel.tracking_number,
                                "to_status": ParcelStatus.AT_DESTINATION_BRANCH,
                                "location": route.branch.branch_name if route.branch else "Branch Hub",
                                "remarks": remarks,
                                "timestamp": now,
                            }
                        )
                    elif (
                        stop_obj.stop_type == RouteStopType.PICKUP
                        and parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED
                        and current_user.role in (UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN)
                    ):
                        remarks = f"Pickup stop #{stop_obj.sequence_order} skipped on route {route.route_code}"
                        ShipmentStateMachine.transition(
                            db=db,
                            current_user=current_user,
                            parcel=parcel,
                            to_status=ParcelStatus.BOOKED,
                            remarks=remarks,
                            location_name=route.branch.branch_name if route.branch else "Branch Hub",
                            branch_id=route.branch_id,
                            source="ROUTE_STOP_SKIPPED",
                            commit=False,
                        )
                        broadcasts.append(
                            {
                                "tracking_number": parcel.tracking_number,
                                "to_status": ParcelStatus.BOOKED,
                                "location": route.branch.branch_name if route.branch else "Branch Hub",
                                "remarks": remarks,
                                "timestamp": now,
                            }
                        )

            db.flush()

            completed_count = sum(1 for s in route.stops if s.status == RouteStopStatus.COMPLETED)
            route.completed_stops = completed_count
            all_terminal = all(s.status in TERMINAL_STOP_STATUSES for s in route.stops)
            if all_terminal:
                route.status = RouteStatus.COMPLETED
                route.is_active_dispatch = False
                route.completed_at = now
                if route.vehicle and route.vehicle.status in (VehicleStatus.ASSIGNED, VehicleStatus.IN_TRANSIT):
                    route.vehicle.status = VehicleStatus.AVAILABLE
            else:
                # Guard against ShipmentStateMachine prematurely releasing a shared route vehicle mid-tour
                if route.vehicle and route.vehicle.status == VehicleStatus.AVAILABLE:
                    route.vehicle.status = VehicleStatus.IN_TRANSIT

            route.updated_at = now
            db.commit()
            if all_terminal:
                try:
                    from app.integrations.firebase_realtime import FirebaseRealtimeTrackingService

                    FirebaseRealtimeTrackingService.end_sessions_for_route(db, route_id=route.id, reason="COMPLETED")
                except Exception:
                    pass
        except HTTPException:
            db.rollback()
            raise
        except StaleDataError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Route was updated concurrently; please refresh and retry",
            )
        except Exception:
            db.rollback()
            raise

        for b in broadcasts:
            ShipmentStateMachine.broadcast_milestone(**b)

        if req.status == RouteStopStatus.COMPLETED:
            route_event_broadcaster.broadcast(
                str(route.id),
                "STOP_COMPLETED",
                {
                    "route_id": route.id,
                    "route_code": route.route_code,
                    "stop_id": stop_obj.id,
                    "sequence_order": stop_obj.sequence_order,
                },
            )
        elif req.status == RouteStopStatus.FAILED:
            route_event_broadcaster.broadcast(
                str(route.id),
                "DELIVERY_FAILED",
                {
                    "route_id": route.id,
                    "route_code": route.route_code,
                    "stop_id": stop_obj.id,
                    "sequence_order": stop_obj.sequence_order,
                    "failure_reason": req.failure_reason,
                },
            )

        return RouteService.get_route(db, current_user, route.id)

    @staticmethod
    def cancel_route(
        db: Session, current_user: User, route_id: int, req: RouteCancelRequest
    ) -> DeliveryRouteResponse:
        RouteService._ensure_manager(current_user)
        route = RouteService._get_route_scoped(db, current_user, route_id)
        if route.status in (RouteStatus.COMPLETED, RouteStatus.CANCELLED):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot cancel route in '{route.status.value}' status",
            )

        now = datetime.now(timezone.utc)
        branch_name = route.branch.branch_name if route.branch else "Branch Hub"
        broadcasts: List[Dict[str, Any]] = []

        try:
            for stop_obj in sorted(route.stops, key=lambda s: s.sequence_order):
                if stop_obj.status not in TERMINAL_STOP_STATUSES:
                    stop_obj.status = RouteStopStatus.SKIPPED
                    stop_obj.is_active = False
                    stop_obj.completed_at = now

                    if stop_obj.assignment and stop_obj.assignment.status in (
                        AssignmentStatus.ASSIGNED,
                        AssignmentStatus.IN_PROGRESS,
                    ):
                        stop_obj.assignment.status = AssignmentStatus.CANCELLED
                        stop_obj.assignment.completed_at = now

                    parcel = stop_obj.parcel
                    if parcel:
                        if parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
                            remarks = f"Route {route.route_code} cancelled ({req.cancellation_reason})"
                            ShipmentStateMachine.transition(
                                db=db,
                                current_user=current_user,
                                parcel=parcel,
                                to_status=ParcelStatus.AT_DESTINATION_BRANCH,
                                remarks=remarks,
                                location_name=branch_name,
                                branch_id=route.branch_id,
                                source="ROUTE_CANCEL",
                                commit=False,
                            )
                            broadcasts.append(
                                {
                                    "tracking_number": parcel.tracking_number,
                                    "to_status": ParcelStatus.AT_DESTINATION_BRANCH,
                                    "location": branch_name,
                                    "remarks": remarks,
                                    "timestamp": now,
                                }
                            )
                        elif parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED:
                            remarks = f"Pickup route {route.route_code} cancelled ({req.cancellation_reason})"
                            ShipmentStateMachine.transition(
                                db=db,
                                current_user=current_user,
                                parcel=parcel,
                                to_status=ParcelStatus.BOOKED,
                                remarks=remarks,
                                location_name=branch_name,
                                branch_id=route.branch_id,
                                source="ROUTE_CANCEL",
                                commit=False,
                            )
                            broadcasts.append(
                                {
                                    "tracking_number": parcel.tracking_number,
                                    "to_status": ParcelStatus.BOOKED,
                                    "location": branch_name,
                                    "remarks": remarks,
                                    "timestamp": now,
                                }
                            )
                else:
                    stop_obj.is_active = False

            was_active_dispatch = route.is_active_dispatch
            route.status = RouteStatus.CANCELLED
            route.is_active_dispatch = False
            route.cancelled_at = now
            route.updated_at = now
            route.notes = (
                f"{route.notes} | Cancelled: {req.cancellation_reason}"
                if route.notes
                else f"Cancelled: {req.cancellation_reason}"
            )

            if (
                was_active_dispatch
                and route.vehicle
                and route.vehicle.status in (VehicleStatus.ASSIGNED, VehicleStatus.IN_TRANSIT)
            ):
                route.vehicle.status = VehicleStatus.AVAILABLE

            db.commit()
            try:
                from app.integrations.firebase_realtime import FirebaseRealtimeTrackingService

                FirebaseRealtimeTrackingService.end_sessions_for_route(db, route_id=route.id, reason="CANCELLED")
            except Exception:
                pass
        except HTTPException:
            db.rollback()
            raise
        except StaleDataError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Route was modified concurrently during cancellation",
            )
        except Exception:
            db.rollback()
            raise

        for b in broadcasts:
            ShipmentStateMachine.broadcast_milestone(**b)

        route_event_broadcaster.broadcast(
            str(route.id),
            "ROUTE_CANCELLED",
            {
                "route_id": route.id,
                "route_code": route.route_code,
                "cancelled_at": now.isoformat(),
            },
        )

        return RouteService.get_route(db, current_user, route.id)

    @staticmethod
    def get_route_allocation_recommendations(
        db: Session, current_user: User, route_id: int
    ) -> RouteAllocationRecommendationResponse:
        """
        Explainable driver and vehicle allocation scoring.
        Evaluates availability, workload, shift, branch, capacity, and active commitments.
        """
        RouteService._ensure_manager(current_user)
        route = RouteService._get_route_scoped(db, current_user, route_id)

        # 1. Driver candidates in branch
        drivers = (
            db.query(User)
            .filter(
                User.organization_id == route.organization_id,
                User.branch_id == route.branch_id,
                User.role.in_([UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER]),
                User.is_active == True,
            )
            .all()
        )

        recommended_drivers: List[DriverAllocationCandidate] = []
        for d in drivers:
            blocking: List[str] = []
            suitability: List[str] = []

            # Check if active in other route
            active_route = (
                db.query(DeliveryRoute)
                .filter(
                    DeliveryRoute.driver_id == d.id,
                    DeliveryRoute.is_active_dispatch == True,
                    DeliveryRoute.id != route.id,
                )
                .first()
            )
            if active_route:
                blocking.append(f"Currently active on dispatched route {active_route.route_code}")

            # Active parcel assignments
            active_assigns_count = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.employee_id == d.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .count()
            )

            is_eligible = len(blocking) == 0
            score = 100.0 if is_eligible else 0.0
            if is_eligible:
                suitability.append("Available without active route dispatch")
                if active_assigns_count == 0:
                    suitability.append("Zero current active assignments (clean slate)")
                    score += 20.0
                else:
                    suitability.append(f"Manageable existing workload ({active_assigns_count} active assignments)")
                    score -= min(50.0, active_assigns_count * 5.0)

                if d.id == route.driver_id:
                    suitability.append("Currently assigned driver on planned route")
                    score += 15.0

            recommended_drivers.append(
                DriverAllocationCandidate(
                    driver_id=d.id,
                    driver_name=d.full_name or d.email,
                    employee_code=getattr(d, "employee_code", None),
                    is_eligible=is_eligible,
                    current_active_routes=1 if active_route else 0,
                    current_active_assignments=active_assigns_count,
                    shift=getattr(d, "shift", "Day"),
                    score=round(score, 1),
                    suitability_reasons=suitability,
                    blocking_reasons=blocking,
                )
            )

        recommended_drivers.sort(key=lambda c: (c.is_eligible, c.score), reverse=True)

        # 2. Vehicle candidates in branch
        vehicles = (
            db.query(Vehicle)
            .filter(
                Vehicle.organization_id == route.organization_id,
                Vehicle.branch_id == route.branch_id,
            )
            .all()
        )

        recommended_vehicles: List[VehicleAllocationCandidate] = []
        route_weight = float(route.total_weight_kg or 0.0)

        for v in vehicles:
            blocking: List[str] = []
            suitability: List[str] = []

            max_w = float(v.max_weight_kg or 0.0)
            util_pct = round((route_weight / max_w) * 100.0, 1) if max_w > 0 else 0.0

            # Active dispatch check
            active_route_v = (
                db.query(DeliveryRoute)
                .filter(
                    DeliveryRoute.vehicle_id == v.id,
                    DeliveryRoute.is_active_dispatch == True,
                    DeliveryRoute.id != route.id,
                )
                .first()
            )
            if active_route_v:
                blocking.append(f"Vehicle active in dispatched route {active_route_v.route_code}")

            if v.status != VehicleStatus.AVAILABLE and v.id != route.vehicle_id:
                blocking.append(f"Vehicle status is '{v.status.value}' (must be AVAILABLE)")

            if max_w < route_weight:
                blocking.append(
                    f"Route weight ({route_weight} kg) exceeds maximum capacity ({max_w} kg)"
                )

            is_eligible = len(blocking) == 0
            score = 100.0 if is_eligible else 0.0

            if is_eligible:
                suitability.append(f"Available with {max_w} kg rated payload capacity")
                if 40.0 <= util_pct <= 90.0:
                    suitability.append(f"Optimal payload utilization ({util_pct}%)")
                    score += 25.0
                elif util_pct < 40.0:
                    suitability.append(f"Under-utilized capacity ({util_pct}%), feasible for dispatch")
                    score += 10.0
                else:
                    suitability.append(f"Near-maximum capacity utilization ({util_pct}%)")
                    score += 5.0

                if v.id == route.vehicle_id:
                    suitability.append("Currently assigned vehicle on planned route")
                    score += 15.0

            recommended_vehicles.append(
                VehicleAllocationCandidate(
                    vehicle_id=v.id,
                    vehicle_number=v.vehicle_number,
                    vehicle_type=v.vehicle_type.value,
                    max_weight_kg=max_w,
                    is_eligible=is_eligible,
                    capacity_utilization_pct=util_pct if max_w > 0 else None,
                    status=v.status.value,
                    score=round(score, 1),
                    suitability_reasons=suitability,
                    blocking_reasons=blocking,
                )
            )

        recommended_vehicles.sort(key=lambda c: (c.is_eligible, c.score), reverse=True)

        return RouteAllocationRecommendationResponse(
            route_id=route.id,
            route_code=route.route_code,
            total_weight_kg=route_weight,
            estimated_duration_min=float(route.estimated_duration_min or 0.0),
            recommended_drivers=recommended_drivers,
            recommended_vehicles=recommended_vehicles,
        )

    @staticmethod
    def ingest_driver_telemetry(
        db: Session,
        current_user: User,
        route_id: int,
        telemetry: DriverTelemetryInput,
    ) -> DriverTelemetryResponse:
        """
        Ingest continuous GPS telemetry stream, evaluate freshness, and recalculate remaining ETAs.
        """
        route = RouteService._get_route_scoped(db, current_user, route_id)
        if route.status not in (RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot ingest GPS telemetry for route in '{route.status.value}' state (must be DISPATCHED or IN_PROGRESS)",
            )

        if current_user.role == UserRole.DELIVERY_AGENT and route.driver_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Delivery agents may only submit telemetry for their own assigned route",
            )

        validate_lat_lng(telemetry.latitude, telemetry.longitude, "Driver GPS telemetry")
        now = datetime.now(timezone.utc)
        reported_ts = telemetry.timestamp or now
        if reported_ts.tzinfo is None:
            reported_ts = reported_ts.replace(tzinfo=timezone.utc)

        # Reject out-of-order telemetry older than last recorded telemetry
        if route.last_telemetry_at:
            prev_ts = route.last_telemetry_at
            if prev_ts.tzinfo is None:
                prev_ts = prev_ts.replace(tzinfo=timezone.utc)
            if reported_ts < prev_ts:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Stale telemetry: timestamp {reported_ts.isoformat()} is older than last recorded telemetry ({prev_ts.isoformat()})",
                )

            # Rate limit check (minimum 1.0s between telemetry pings)
            delta = (now - prev_ts).total_seconds()
            if delta < 1.0:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Telemetry rate limit exceeded. Minimum interval between pings is 1.0s.",
                )

        # Compute freshness
        age_seconds = max(0.0, (now - reported_ts).total_seconds())
        is_stale = age_seconds > 900.0  # 15 minutes freshness window

        # Store DriverLocation breadcrumb
        loc_record = DriverLocation(
            organization_id=route.organization_id,
            driver_id=current_user.id if current_user.role == UserRole.DELIVERY_AGENT else (route.driver_id or current_user.id),
            route_id=route.id,
            latitude=telemetry.latitude,
            longitude=telemetry.longitude,
            speed_kmh=float(telemetry.speed_kmh or 0.0),
            heading=float(telemetry.heading_deg or 0.0),
            accuracy_m=telemetry.accuracy_m,
            telemetry_source=(telemetry.telemetry_source or "REAL_DEVICE_GPS")[:50],
            is_simulated=bool(telemetry.is_simulated),
            recorded_at=reported_ts,
        )
        db.add(loc_record)

        # Calculate remaining stops
        mutable_stops = [
            s for s in sorted(route.stops, key=lambda s: s.sequence_order)
            if s.status in MUTABLE_STOP_STATUSES
        ]

        next_stop = mutable_stops[0] if mutable_stops else None
        remaining_count = len(mutable_stops)
        remaining_dist_km = 0.0
        remaining_duration_min = 0.0
        next_eta_min: Optional[float] = None

        veh_type = route.vehicle.vehicle_type if route.vehicle else VehicleType.VAN
        speed_kmh = VEHICLE_SPEED_KMH.get(veh_type, 38.0)

        if mutable_stops:
            cur_lat, cur_lng = telemetry.latitude, telemetry.longitude
            cum_minutes = 0.0

            for idx, stop_obj in enumerate(mutable_stops):
                leg_km = round(estimate_road_distance_km(cur_lat, cur_lng, stop_obj.latitude, stop_obj.longitude), 3)
                leg_min = (leg_km / speed_kmh) * 60.0 + float(stop_obj.service_duration_min or 5.0)

                cum_minutes += leg_min
                remaining_dist_km += leg_km
                stop_obj.eta_minutes_from_start = round(cum_minutes, 1)
                stop_obj.estimated_arrival_at = now + timedelta(minutes=cum_minutes)

                if idx == 0:
                    next_eta_min = round(leg_min, 1)

                cur_lat, cur_lng = stop_obj.latitude, stop_obj.longitude

            remaining_duration_min = round(cum_minutes, 1)

        # Evaluate polyline progress, noise-tolerant deviation, and cooldown-throttled rerouting
        skip_heavy_recalc = False
        if not telemetry.auto_reroute and route.current_latitude is not None and route.current_longitude is not None and route.eta_calculated_at:
            from app.core.config import settings
            moved_m = estimate_road_distance_km(
                route.current_latitude, route.current_longitude, telemetry.latitude, telemetry.longitude
            ) * 1000.0
            eta_ts = route.eta_calculated_at.replace(tzinfo=timezone.utc) if route.eta_calculated_at.tzinfo is None else route.eta_calculated_at
            elapsed_s = (now - eta_ts).total_seconds()
            if moved_m < float(settings.GPS_RECALC_MIN_DISTANCE_METERS or 150.0) and elapsed_s < float(settings.GPS_RECALC_COOLDOWN_SECONDS or 45):
                skip_heavy_recalc = True

        dev_outcome: Dict[str, Any] = {"reroute_triggered": False}
        if not skip_heavy_recalc:
            geom_points = RouteService._parse_geometry(route.route_geometry)
            if not geom_points or len(geom_points) < 2:
                hub_pt = [float(route.branch.latitude), float(route.branch.longitude)] if route.branch and route.branch.latitude else None
                stop_pts = [[float(s.latitude), float(s.longitude)] for s in route.stops if s.latitude is not None and s.longitude is not None]
                geom_points = ([hub_pt] if hub_pt else []) + stop_pts

            dev_outcome = route_deviation_service.evaluate_deviation_and_maybe_reroute(
                db=db,
                route=route,
                lat=telemetry.latitude,
                lng=telemetry.longitude,
                accuracy_m=telemetry.accuracy_m,
                polyline=geom_points or [],
                speed_kmh=telemetry.speed_kmh,
                auto_reroute=bool(telemetry.auto_reroute),
            )
            if dev_outcome.get("reroute_triggered"):
                remaining_dist_km = float(route.remaining_distance_km or remaining_dist_km)
                remaining_duration_min = float(route.remaining_duration_min or remaining_duration_min)

        # Check for late alert (> 15 minutes delayed)
        if remaining_duration_min > (float(route.estimated_duration_min or 0.0) + 15.0):
            existing_late = (
                db.query(RouteAlert)
                .filter(
                    RouteAlert.route_id == route.id,
                    RouteAlert.alert_type == RouteAlertType.LATE,
                    RouteAlert.is_resolved == False,
                )
                .first()
            )
            if not existing_late:
                delay_m = round(remaining_duration_min - float(route.estimated_duration_min or 0.0), 1)
                late_alert = RouteAlert(
                    organization_id=route.organization_id,
                    route_id=route.id,
                    driver_id=route.driver_id,
                    alert_type=RouteAlertType.LATE,
                    severity=AlertSeverity.WARNING,
                    message=f"Route is delayed by {delay_m} minutes",
                    metadata_json=json.dumps({"delay_minutes": delay_m}),
                )
                db.add(late_alert)

        # Update route telemetry state & deterministic ETA
        route.current_latitude = telemetry.latitude
        route.current_longitude = telemetry.longitude
        route.last_telemetry_at = reported_ts
        route.remaining_distance_km = round(remaining_dist_km, 2)
        route.remaining_duration_min = remaining_duration_min
        if not dev_outcome.get("reroute_triggered"):
            route.eta_source = "GPS_ADJUSTED"
            route.current_eta_at = now + timedelta(minutes=remaining_duration_min)
            if route.original_eta_at:
                orig_eta = route.original_eta_at
                if orig_eta.tzinfo is None:
                    orig_eta = orig_eta.replace(tzinfo=timezone.utc)
                route.eta_delay_minutes = round((route.current_eta_at - orig_eta).total_seconds() / 60.0, 1)
        route.eta_calculated_at = now
        route.updated_at = now

        db.commit()

        current_eta_ist = route_deviation_service.format_ist_iso(route.current_eta_at)

        route_event_broadcaster.broadcast(
            str(route.id),
            "ETA_CHANGED",
            {
                "route_id": route.id,
                "route_code": route.route_code,
                "remaining_stops_count": remaining_count,
                "remaining_distance_km": round(remaining_dist_km, 2),
                "remaining_duration_min": remaining_duration_min,
                "current_eta_ist": current_eta_ist,
            },
            organization_id=route.organization_id,
        )

        broadcast_fleet(
            route.organization_id,
            "FLEET_LOCATION_UPDATED",
            {
                "route_id": route.id,
                "route_code": route.route_code,
                "driver_id": route.driver_id,
                "driver_name": route.driver.full_name if route.driver else None,
                "latitude": telemetry.latitude,
                "longitude": telemetry.longitude,
                "heading": telemetry.heading_deg or 0.0,
                "speed_kmh": telemetry.speed_kmh or 0.0,
                "accuracy_m": telemetry.accuracy_m,
                "remaining_stops": remaining_count,
                "status": route.status.value,
                "deviation_status": route.deviation_status,
                "is_simulated": bool(telemetry.is_simulated),
                "timestamp": now.isoformat(),
            },
        )

        try:
            from app.core.config import settings as _cfg
            from app.integrations.firebase_realtime import FirebaseRealtimeTrackingService

            if _cfg.FIREBASE_REALTIME_GPS_ENABLED:
                FirebaseRealtimeTrackingService.start_or_get_session(
                    db,
                    actor=current_user,
                    route=route,
                    is_simulated=bool(telemetry.is_simulated),
                )
            FirebaseRealtimeTrackingService.publish_gps_ping(
                db,
                route=route,
                actor=current_user,
                latitude=telemetry.latitude,
                longitude=telemetry.longitude,
                accuracy_meters=telemetry.accuracy_m,
                heading=telemetry.heading_deg,
                speed_kmh=telemetry.speed_kmh,
                is_simulated=bool(telemetry.is_simulated),
                recorded_at=reported_ts,
            )
        except HTTPException:
            raise
        except Exception:
            pass

        nav_prog = route_deviation_service.compute_navigation_progress(route, telemetry.latitude, telemetry.longitude)

        return DriverTelemetryResponse(
            route_id=route.id,
            current_latitude=telemetry.latitude,
            current_longitude=telemetry.longitude,
            freshness_seconds=round(age_seconds, 1),
            is_stale=is_stale,
            next_stop_id=next_stop.id if next_stop else None,
            next_stop_eta_minutes=next_eta_min,
            remaining_stops_count=remaining_count,
            distance_travelled_km=float(route.distance_travelled_km or 0.0),
            remaining_distance_km=round(remaining_dist_km, 2),
            remaining_duration_min=remaining_duration_min,
            eta_source=route.eta_source,
            recalculated_at=now,
            current_eta_ist=current_eta_ist,
            deviation_detected=bool(dev_outcome.get("deviation_detected")),
            reroute_triggered=bool(dev_outcome.get("reroute_triggered")),
            reroute_status=dev_outcome.get("reroute_status"),
            route_version=int(route.version_id or 1),
            telemetry_source=loc_record.telemetry_source,
            is_simulated=bool(loc_record.is_simulated),
            current_direction=nav_prog.get("current_direction"),
            next_turn_instruction=nav_prog.get("next_turn_instruction"),
            distance_to_next_turn_m=nav_prog.get("distance_to_next_turn_m"),
            route_progress_pct=float(nav_prog.get("route_progress_pct") or 0.0),
            accuracy_m=telemetry.accuracy_m,
        )

    @staticmethod
    def get_trail(db: Session, current_user: User, route_id: int) -> RouteTrailResponse:
        """Retrieve chronological breadcrumb GPS coordinates recorded for route."""
        route = RouteService._get_route_scoped(db, current_user, route_id)
        points = (
            db.query(DriverLocation)
            .filter(DriverLocation.route_id == route.id)
            .order_by(DriverLocation.recorded_at.asc())
            .all()
        )
        return RouteTrailResponse(
            route_id=route.id,
            points=[DriverLocationResponse.model_validate(p) for p in points],
            total_points=len(points),
        )

    @staticmethod
    def get_alerts(db: Session, current_user: User, route_id: int) -> List[RouteAlertResponse]:
        """Retrieve operational alerts for an active or past route."""
        route = RouteService._get_route_scoped(db, current_user, route_id)
        alerts = (
            db.query(RouteAlert)
            .filter(RouteAlert.route_id == route.id)
            .order_by(RouteAlert.created_at.desc())
            .all()
        )
        return [RouteAlertResponse.model_validate(a) for a in alerts]

    @staticmethod
    def resolve_alert(db: Session, current_user: User, alert_id: int) -> RouteAlertResponse:
        """Mark an operational alert as resolved."""
        RouteService._ensure_manager(current_user)
        alert = db.query(RouteAlert).filter(RouteAlert.id == alert_id).first()
        if not alert:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
        if current_user.role != UserRole.SUPER_ADMIN and alert.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")

        alert.is_resolved = True
        alert.resolved_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(alert)
        return RouteAlertResponse.model_validate(alert)

    @staticmethod
    def auto_assign(
        db: Session, current_user: User, req: RouteAutoAssignRequest
    ) -> RouteAutoAssignResponse:
        """
        Multi-vehicle fleet optimization: distribute unassigned parcels across available vehicles,
        respecting capacities, shifts, and precedence constraints.
        """
        RouteService._ensure_manager(current_user)
        branch = RouteService._validate_branch(db, current_user, req.branch_id)

        # 1. Fetch eligible parcels
        if req.parcel_ids:
            parcels = (
                db.query(Parcel)
                .filter(
                    Parcel.id.in_(req.parcel_ids),
                    (Parcel.dest_branch_id == branch.id) | (Parcel.origin_branch_id == branch.id),
                )
                .all()
            )
        else:
            active_pids = [
                r[0]
                for r in db.query(RouteStop.parcel_id)
                .filter(RouteStop.parcel_id.isnot(None), RouteStop.is_active == True)
                .all()
            ]
            parcels = (
                db.query(Parcel)
                .filter(
                    Parcel.dest_branch_id == branch.id,
                    Parcel.delivery_status.in_(DELIVERY_ELIGIBLE_STATUSES),
                    ~Parcel.id.in_(active_pids) if active_pids else True,
                )
                .limit(100)
                .all()
            )

        # 2. Fetch eligible vehicles
        if req.vehicle_ids:
            vehicles = (
                db.query(Vehicle)
                .filter(
                    Vehicle.id.in_(req.vehicle_ids),
                    Vehicle.organization_id == branch.organization_id,
                )
                .all()
            )
        else:
            vehicles = (
                db.query(Vehicle)
                .filter(
                    Vehicle.organization_id == branch.organization_id,
                    Vehicle.branch_id == branch.id,
                    Vehicle.status == VehicleStatus.AVAILABLE,
                    Vehicle.is_active == True,
                )
                .all()
            )

        # 3. Fetch eligible drivers
        if req.driver_ids:
            drivers = (
                db.query(User)
                .filter(
                    User.id.in_(req.driver_ids),
                    User.organization_id == branch.organization_id,
                )
                .all()
            )
        else:
            drivers = (
                db.query(User)
                .filter(
                    User.organization_id == branch.organization_id,
                    User.branch_id == branch.id,
                    User.role == UserRole.DELIVERY_AGENT,
                    User.is_active == True,
                )
                .all()
            )

        if not parcels or not vehicles:
            return RouteAutoAssignResponse(
                branch_id=branch.id,
                routes_created=[],
                unassigned_parcel_ids=[p.id for p in parcels],
                total_vehicles_used=0,
                total_parcels_assigned=0,
                total_distance_km=0.0,
                total_estimated_duration_min=0.0,
                optimization_summary="No available parcels or vehicles to optimize",
            )

        # 4. Resolve stops
        resolved_stops = RouteService._resolve_stops(
            db=db,
            current_user=current_user,
            branch=branch,
            stops_input=None,
            parcel_ids_input=[p.id for p in parcels],
            strict_lock_check=True,
        )

        waypoints = [
            Waypoint(
                index=idx,
                latitude=s.latitude,
                longitude=s.longitude,
                label=s.location_name,
                priority=s.priority,
                service_duration_min=s.service_minutes,
                parcel_weight_kg=getattr(s, "parcel_weight_kg", 0.0),
            )
            for idx, s in enumerate(resolved_stops)
        ]

        veh_specs = [
            {
                "vehicle_id": v.id,
                "vehicle_number": v.vehicle_number,
                "capacity_kg": float(v.max_weight_kg or 1000.0),
                "speed_kmh": VEHICLE_SPEED_KMH.get(v.vehicle_type, 38.0),
            }
            for v in vehicles
        ]

        vrp_result = ORToolsRoutingOptimizer.solve_multi_vehicle_vrp(
            depot=(float(branch.latitude), float(branch.longitude)),
            vehicles=veh_specs,
            waypoints=waypoints,
            objective=req.objective.value,
            return_to_hub=req.return_to_hub,
            time_limit_seconds=req.time_limit_seconds,
        )

        created_routes: List[DeliveryRouteResponse] = []
        now = datetime.now(timezone.utc)
        driver_idx = 0

        for assigned in vrp_result.get("assigned_routes", []):
            wp_indices = assigned.get("waypoint_indices", [])
            if not wp_indices:
                continue

            v_id = assigned.get("vehicle_id")
            matched_vehicle = next((v for v in vehicles if v.id == v_id), None)
            matched_driver = drivers[driver_idx] if driver_idx < len(drivers) else None
            driver_idx += 1

            sub_stops = [resolved_stops[idx] for idx in wp_indices]
            sub_weight = round(sum(s.parcel_weight_kg for s in sub_stops), 2)

            route_obj = DeliveryRoute(
                route_code=RouteService._generate_route_code(db, branch),
                organization_id=branch.organization_id,
                branch_id=branch.id,
                vehicle_id=matched_vehicle.id if matched_vehicle else None,
                driver_id=matched_driver.id if matched_driver else None,
                status=RouteStatus.PLANNED,
                is_active_dispatch=False,
                optimization_objective=req.objective,
                provider_used="ortools_multi_vehicle",
                is_fallback=vrp_result.get("solver_status") == "FALLBACK",
                fallback_reason=None if vrp_result.get("solver_status") != "FALLBACK" else "Greedy partition used",
                return_to_hub=req.return_to_hub,
                start_latitude=float(branch.latitude),
                start_longitude=float(branch.longitude),
                total_distance_km=float(assigned.get("total_distance_km", 0.0)),
                baseline_distance_km=float(assigned.get("total_distance_km", 0.0)),
                distance_saved_km=0.0,
                estimated_duration_min=float(assigned.get("total_duration_min", 0.0)),
                total_weight_kg=sub_weight,
                total_stops=len(sub_stops),
                completed_stops=0,
                notes=f"Auto-assigned multi-vehicle fleet optimization ({vrp_result.get('solver_status')})",
                created_by_id=current_user.id,
            )
            db.add(route_obj)
            db.flush()

            cum_eta = 0.0
            prev_lat, prev_lng = float(branch.latitude), float(branch.longitude)
            speed = matched_vehicle.vehicle_type if matched_vehicle else VehicleType.VAN
            speed_val = VEHICLE_SPEED_KMH.get(speed, 38.0)

            geom_pts: List[List[float]] = [[prev_lat, prev_lng]]
            for seq_pos, s in enumerate(sub_stops):
                leg_km = estimate_road_distance_km(prev_lat, prev_lng, s.latitude, s.longitude)
                leg_dur = (leg_km / speed_val) * 60.0 + float(s.service_minutes or 5.0)
                cum_eta = round(cum_eta + leg_dur, 1)

                db.add(
                    RouteStop(
                        route_id=route_obj.id,
                        parcel_id=s.parcel.id if s.parcel else None,
                        sequence_order=seq_pos + 1,
                        stop_type=s.stop_type,
                        priority=s.stop_priority,
                        service_minutes=s.service_minutes,
                        service_duration_min=s.service_minutes,
                        time_window_start=s.time_window_start,
                        time_window_end=s.time_window_end,
                        status=RouteStopStatus.PENDING,
                        is_active=(s.parcel is not None),
                        location_name=s.location_name,
                        address=s.address,
                        latitude=s.latitude,
                        longitude=s.longitude,
                        coords_source=s.coords_source,
                        coordinate_source=s.coordinate_source,
                        confidence=s.confidence,
                        verification_status=s.verification_status,
                        normalized_address=s.normalized_address,
                        last_verified_at=now,
                        distance_from_prev_km=round(leg_km, 3),
                        eta_minutes_from_start=cum_eta,
                        estimated_arrival_at=now + timedelta(minutes=cum_eta),
                        notes=s.notes,
                    )
                )
                prev_lat, prev_lng = s.latitude, s.longitude
                geom_pts.append([prev_lat, prev_lng])

            if req.return_to_hub:
                geom_pts.append([float(branch.latitude), float(branch.longitude)])

            route_obj.route_geometry = json.dumps(geom_pts)
            db.commit()
            created_routes.append(RouteService.get_route(db, current_user, route_obj.id))

        unassigned_pids = [
            resolved_stops[u_idx].parcel.id
            for u_idx in vrp_result.get("unassigned_indices", [])
            if resolved_stops[u_idx].parcel
        ]

        total_dist = sum(r.total_distance_km for r in created_routes)
        total_dur = sum(r.estimated_duration_min for r in created_routes)
        total_parcels = sum(len(r.stops) for r in created_routes)

        return RouteAutoAssignResponse(
            branch_id=branch.id,
            routes_created=created_routes,
            unassigned_parcel_ids=unassigned_pids,
            total_vehicles_used=len(created_routes),
            total_parcels_assigned=total_parcels,
            total_distance_km=round(total_dist, 2),
            total_estimated_duration_min=round(total_dur, 1),
            optimization_summary=f"Solver: {vrp_result.get('solver_status')}, solve_time: {vrp_result.get('solve_time_ms')}ms",
        )

    @staticmethod
    def import_stops(
        db: Session, current_user: User, req: RouteImportStopsRequest
    ) -> RouteImportStopsResponse:
        """
        Bulk import stops from parsed tabular data with address normalization,
        6-digit Indian PIN code validation, and geocoding.
        """
        import re

        RouteService._ensure_manager(current_user)
        branch = RouteService._validate_branch(db, current_user, req.branch_id)

        imported_stops: List[RouteStopInput] = []
        geocoded_count = 0
        warnings: List[str] = []

        for row_idx, row in enumerate(req.stops_data):
            loc_name = str(row.get("location_name") or f"Stop #{row_idx + 1}").strip()
            raw_addr = str(row.get("address") or "").strip()
            pincode = str(row.get("pincode") or "").strip()

            if pincode and not re.match(r"^[1-9][0-9]{5}$", pincode):
                warnings.append(f"Row {row_idx + 1}: Invalid Indian PIN code '{pincode}'")

            full_addr = f"{raw_addr}, {pincode}" if pincode and pincode not in raw_addr else raw_addr

            lat = row.get("latitude")
            lng = row.get("longitude")

            if lat is not None and lng is not None:
                try:
                    f_lat, f_lng = float(lat), float(lng)
                    validate_lat_lng(f_lat, f_lng, f"Row {row_idx + 1}")
                except Exception:
                    f_lat, f_lng = None, None
            else:
                f_lat, f_lng = None, None

            if f_lat is None or f_lng is None:
                if full_addr:
                    geo = GeocodingService.geocode_address(full_addr)
                    if geo and geo.get("latitude") is not None and geo.get("longitude") is not None:
                        f_lat = float(geo["latitude"])
                        f_lng = float(geo["longitude"])
                        geocoded_count += 1

            if f_lat is None or f_lng is None:
                # Fallback to branch vicinity
                v_lat, v_lng = derive_branch_vicinity_coords(float(branch.latitude), float(branch.longitude))
                f_lat, f_lng = v_lat, v_lng
                warnings.append(f"Row {row_idx + 1}: Could not verify coordinates for '{loc_name}', using depot vicinity")

            raw_prio = str(row.get("priority") or "NORMAL").strip().upper()
            prio = StopPriority.NORMAL
            if raw_prio in StopPriority.__members__:
                prio = StopPriority[raw_prio]

            srv_min = float(row.get("service_minutes") or 5.0)

            imported_stops.append(
                RouteStopInput(
                    location_name=loc_name,
                    address=full_addr,
                    latitude=round(f_lat, 6),
                    longitude=round(f_lng, 6),
                    notes=str(row.get("notes") or "").strip() or None,
                    priority=prio,
                    service_minutes=srv_min,
                )
            )

        return RouteImportStopsResponse(
            branch_id=branch.id,
            imported_stops=imported_stops,
            geocoded_count=geocoded_count,
            warnings=warnings,
        )

    @staticmethod
    def reroute_active_route(
        db: Session,
        current_user: User,
        route_id: int,
        req: RouteRerouteRequest,
    ) -> DeliveryRouteResponse:
        """Manually trigger road-network rerouting from current or specified GPS origin."""
        route = RouteService._get_route_scoped(db, current_user, route_id)
        if route.status not in (RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot reroute a route in '{route.status.value}' state.",
            )
        if req.expected_version_id is not None and route.version_id != req.expected_version_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Stale route version detected during concurrent reroute.",
            )

        origin_lat = (
            req.origin_latitude
            if req.origin_latitude is not None
            else (route.current_latitude or (float(route.branch.latitude) if route.branch and route.branch.latitude else None))
        )
        origin_lng = (
            req.origin_longitude
            if req.origin_longitude is not None
            else (route.current_longitude or (float(route.branch.longitude) if route.branch and route.branch.longitude else None))
        )
        if origin_lat is None or origin_lng is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Provide origin GPS coordinates or wait for driver telemetry.",
            )

        ok, msg = route_deviation_service.execute_dynamic_reroute(
            db=db,
            route=route,
            origin_lat=float(origin_lat),
            origin_lng=float(origin_lng),
            reason=req.reason,
            trigger_source="MANUAL_REROUTE",
            triggered_by_id=current_user.id,
            provider=req.provider,
        )
        if not ok:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Rerouting failed ({msg}); preserved existing valid route.",
            )
        db.commit()
        db.refresh(route)
        return RouteService.to_route_response(route)

    @staticmethod
    def get_latest_telemetry(
        db: Session, current_user: User, route_id: int
    ) -> Optional[DriverLocationResponse]:
        """Retrieve latest recorded GPS observation for route."""
        route = RouteService._get_route_scoped(db, current_user, route_id)
        latest = (
            db.query(DriverLocation)
            .filter(DriverLocation.route_id == route.id)
            .order_by(DriverLocation.recorded_at.desc(), DriverLocation.id.desc())
            .first()
        )
        if not latest:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No telemetry recorded for this route yet.",
            )
        return DriverLocationResponse.model_validate(latest)

    @staticmethod
    def get_route_eta(db: Session, current_user: User, route_id: int) -> RouteETAResponse:
        """Retrieve deterministic route ETA in both UTC and Asia/Kolkata local display format."""
        route = RouteService._get_route_scoped(db, current_user, route_id)
        return RouteETAResponse(
            route_id=route.id,
            route_code=route.route_code,
            original_eta_utc=route.original_eta_at,
            current_eta_utc=route.current_eta_at,
            original_eta_ist=route_deviation_service.format_ist_iso(route.original_eta_at),
            current_eta_ist=route_deviation_service.format_ist_iso(route.current_eta_at),
            remaining_distance_km=float(route.remaining_distance_km or route.total_distance_km or 0.0),
            remaining_duration_min=float(route.remaining_duration_min or route.estimated_duration_min or 0.0),
            distance_travelled_km=float(route.distance_travelled_km or 0.0),
            eta_delay_minutes=float(route.eta_delay_minutes or 0.0),
            eta_source=route.eta_source or "LOCAL_ESTIMATE",
            calculated_at_utc=route.eta_calculated_at,
            calculated_at_ist=route_deviation_service.format_ist_iso(route.eta_calculated_at),
        )

    @staticmethod
    def get_route_history(
        db: Session, current_user: User, route_id: int
    ) -> RouteHistoryDetailResponse:
        """Retrieve full route lifecycle metrics, revisions, and GPS breadcrumb summary."""
        route = RouteService._get_route_scoped(db, current_user, route_id)
        revs = (
            db.query(RouteRevision)
            .filter(RouteRevision.route_id == route.id)
            .order_by(RouteRevision.revision_number.asc())
            .all()
        )
        points_count = (
            db.query(DriverLocation).filter(DriverLocation.route_id == route.id).count()
        )
        actual_min: Optional[float] = None
        if route.started_at and route.completed_at:
            s_at = route.started_at.replace(tzinfo=timezone.utc) if route.started_at.tzinfo is None else route.started_at
            c_at = route.completed_at.replace(tzinfo=timezone.utc) if route.completed_at.tzinfo is None else route.completed_at
            actual_min = round((c_at - s_at).total_seconds() / 60.0, 1)

        return RouteHistoryDetailResponse(
            route_id=route.id,
            route_code=route.route_code,
            status=route.status,
            total_distance_km=float(route.total_distance_km or 0.0),
            baseline_distance_km=float(route.baseline_distance_km or 0.0),
            distance_saved_km=float(route.distance_saved_km or 0.0),
            estimated_duration_min=float(route.estimated_duration_min or 0.0),
            actual_duration_min=actual_min,
            completed_stops=int(route.completed_stops or 0),
            total_stops=int(route.total_stops or 0),
            started_at=route.started_at,
            completed_at=route.completed_at,
            revisions=[RouteRevisionResponse.model_validate(r) for r in revs],
            telemetry_points_count=int(points_count),
        )

    @staticmethod
    def complete_route(
        db: Session, current_user: User, route_id: int
    ) -> DeliveryRouteResponse:
        """Mark an IN_PROGRESS route as COMPLETED when stops are handled and release active vehicle."""
        route = RouteService._get_route_scoped(db, current_user, route_id)
        if route.status != RouteStatus.IN_PROGRESS:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Only IN_PROGRESS routes can be completed (current: '{route.status.value}').",
            )
        if current_user.role == UserRole.DELIVERY_AGENT and route.driver_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Delivery agents may only complete their own assigned routes.",
            )

        now = datetime.now(timezone.utc)
        pending_stops = [
            s for s in route.stops if s.status in (RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED)
        ]
        if pending_stops:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot complete route while {len(pending_stops)} stop(s) remain unfinished.",
            )

        route.status = RouteStatus.COMPLETED
        route.is_active_dispatch = False
        route.completed_at = now
        route.remaining_distance_km = 0.0
        route.remaining_duration_min = 0.0
        route.updated_at = now
        if route.vehicle and route.vehicle.status == VehicleStatus.IN_TRANSIT:
            route.vehicle.status = VehicleStatus.AVAILABLE
        db.commit()
        db.refresh(route)
        try:
            from app.integrations.firebase_realtime import FirebaseRealtimeTrackingService

            FirebaseRealtimeTrackingService.end_sessions_for_route(db, route_id=route.id, reason="COMPLETED")
        except Exception:
            pass
        route_event_broadcaster.broadcast(
            str(route.id),
            "ROUTE_COMPLETED",
            {"route_id": route.id, "route_code": route.route_code, "completed_at": now.isoformat()},
            organization_id=route.organization_id,
        )
        return RouteService.to_route_response(route)
