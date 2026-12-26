"""FastAPI endpoints for Phase 15 dynamic route optimization and execution."""
import asyncio
from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.dependencies.auth_deps import require_branch_manager_or_higher, require_staff, get_current_user, resolve_scoped_org_id
from app.models.enums import RouteStatus, UserRole, VehicleType
from app.models.user import User
from app.services.routing.alternatives import compute_alternative_road_routes, compute_google_maps_directions
from app.schemas.route import (
    DeliveryRouteResponse,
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
    RouteReoptimizeRequest,
    RouteRerouteRequest,
    RouteStopUpdateRequest,
    RouteTrailResponse,
    StreamTokenResponse,
)
from app.schemas.logistics_company import CompanyRouteRequest, CompanyRouteResponse
from app.services import tamil_nadu_company_service as tn_service
from app.services.broadcaster import (
    create_stream_token,
    route_event_broadcaster,
    verify_and_consume_stream_token,
)
from app.services.pod_service import PodService
from app.services.route_service import RouteService
from app.services.routing_providers import RoutingEngine

router = APIRouter(prefix="/routes", tags=["Route Optimization"])


from pydantic import BaseModel, Field


class RoadAlternativesRequest(BaseModel):
    source_lat: float = Field(..., ge=-90.0, le=90.0)
    source_lng: float = Field(..., ge=-180.0, le=180.0)
    dest_lat: float = Field(..., ge=-90.0, le=90.0)
    dest_lng: float = Field(..., ge=-180.0, le=180.0)
    vehicle_type: VehicleType = VehicleType.VAN
    provider: str = "auto"
    max_alternatives: int = Field(3, ge=1, le=3)


@router.post("/alternatives", response_model=Dict[str, Any])
def get_road_route_alternatives(
    req: RoadAlternativesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Compute up to 3 genuine road-network route alternatives with fuel cost, step instructions, and region validation."""
    from app.services.cache_service import cache_service
    from app.services.regional_service import RegionalActivationService

    policy = RegionalActivationService.get_effective_policy(db)
    reg_key = ",".join(policy.get("active_districts") or []) if policy.get("enforcement_enabled") else "ALL"
    cache_key = (
        f"route_alts:{reg_key}:{req.provider}:{req.vehicle_type.value}:{req.max_alternatives}:"
        f"{round(req.source_lat, 4)},{round(req.source_lng, 4)}->{round(req.dest_lat, 4)},{round(req.dest_lng, 4)}"
    )
    return cache_service.get_or_load(
        cache_key,
        lambda: compute_alternative_road_routes(
            source_lat=req.source_lat,
            source_lng=req.source_lng,
            dest_lat=req.dest_lat,
            dest_lng=req.dest_lng,
            vehicle_type=req.vehicle_type,
            provider=req.provider,
            max_alternatives=req.max_alternatives,
            db=db,
        ),
        ttl_seconds=60,
    )


class DirectionWaypointInput(BaseModel):
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    label: str = Field(..., min_length=1, max_length=160)
    address: Optional[str] = Field(None, max_length=300)


class GoogleMapsDirectionsRequest(BaseModel):
    origin: DirectionWaypointInput
    destination: DirectionWaypointInput
    waypoints: List[DirectionWaypointInput] = Field(default_factory=list, max_length=20)
    vehicle_type: VehicleType = VehicleType.VAN
    objective: str = Field("FASTEST", pattern="^(FASTEST|SHORTEST|SHORTEST_DISTANCE)$")
    optimize_waypoints: bool = True
    provider: str = "auto"
    max_alternatives: int = Field(3, ge=1, le=3)


@router.post("/directions", response_model=Dict[str, Any])
def get_google_maps_directions(
    req: GoogleMapsDirectionsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Compute Google Maps-style multi-stop road directions, waypoint optimization, route alternatives, and turn-by-turn steps."""
    return compute_google_maps_directions(
        origin=req.origin.model_dump(),
        destination=req.destination.model_dump(),
        waypoints=[w.model_dump() for w in req.waypoints],
        vehicle_type=req.vehicle_type,
        objective=req.objective,
        optimize_waypoints=req.optimize_waypoints,
        provider=req.provider,
        max_alternatives=req.max_alternatives,
        db=db,
    )


@router.get("/providers/health", response_model=Dict[str, Any])
def get_providers_health(
    current_user: User = Depends(require_staff),
):
    """Retrieve operational diagnostics for external routing providers and circuit breakers."""
    return RoutingEngine.get_providers_health()


@router.post("/calculate", response_model=CompanyRouteResponse)
def calculate_company_route(
    req: CompanyRouteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Calculate actual road route, alternatives, turn-by-turn steps, and cost across Tamil Nadu companies."""
    return tn_service.compute_company_route(
        db=db,
        source_company_id=req.source_company_id,
        destination_company_id=req.destination_company_id,
        waypoint_company_ids=req.waypoint_company_ids,
        vehicle_type=req.vehicle_type,
        objective=req.objective,
        provider=req.provider,
        allow_fallback_simulation=req.allow_fallback_simulation,
        strict_tamil_nadu=req.strict_tamil_nadu,
        optimize_waypoints=False,
    )


@router.post("/optimize", response_model=CompanyRouteResponse)
def optimize_company_route(
    req: CompanyRouteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Optimize multi-stop company route sequence and compute original vs optimized savings."""
    return tn_service.compute_company_route(
        db=db,
        source_company_id=req.source_company_id,
        destination_company_id=req.destination_company_id,
        waypoint_company_ids=req.waypoint_company_ids,
        vehicle_type=req.vehicle_type,
        objective=req.objective,
        provider=req.provider,
        allow_fallback_simulation=req.allow_fallback_simulation,
        strict_tamil_nadu=req.strict_tamil_nadu,
        optimize_waypoints=True,
    )


@router.get("/active", response_model=List[DeliveryRouteResponse])
def list_active_routes(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List currently DISPATCHED or IN_PROGRESS routes scoped by company/branch/driver."""
    dispatched = RouteService.list_routes(
        db=db,
        current_user=current_user,
        branch_id=branch_id,
        status_filter=RouteStatus.DISPATCHED,
        limit=100,
        scoped_org_id=scoped_org_id,
    )
    in_prog = RouteService.list_routes(
        db=db,
        current_user=current_user,
        branch_id=branch_id,
        status_filter=RouteStatus.IN_PROGRESS,
        limit=100,
        scoped_org_id=scoped_org_id,
    )
    return in_prog + dispatched


@router.get("/history", response_model=List[DeliveryRouteResponse])
def list_history_routes(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List completed and cancelled route plans for Route History screen."""
    completed = RouteService.list_routes(
        db=db,
        current_user=current_user,
        branch_id=branch_id,
        status_filter=RouteStatus.COMPLETED,
        limit=100,
        scoped_org_id=scoped_org_id,
    )
    cancelled = RouteService.list_routes(
        db=db,
        current_user=current_user,
        branch_id=branch_id,
        status_filter=RouteStatus.CANCELLED,
        limit=100,
        scoped_org_id=scoped_org_id,
    )
    return completed + cancelled


@router.post("/preview", response_model=RoutePreviewResponse)
def preview_route(
    req: RoutePreviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Compute a stateless optimized route preview with distance, duration, savings, and geometry."""
    return RouteService.preview_route(db, current_user, req)


@router.post("", response_model=DeliveryRouteResponse, status_code=status.HTTP_201_CREATED)
def create_route(
    req: RouteCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Persist an optimized multi-stop route plan in PLANNED state."""
    return RouteService.create_route(db, current_user, req)


@router.get("", response_model=List[DeliveryRouteResponse])
def list_routes(
    branch_id: Optional[int] = Query(None),
    status_filter: Optional[RouteStatus] = Query(None, alias="status"),
    vehicle_id: Optional[int] = Query(None),
    driver_id: Optional[int] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List tenant/company/branch/agent-scoped route plans."""
    return RouteService.list_routes(
        db=db,
        current_user=current_user,
        branch_id=branch_id,
        status_filter=status_filter,
        vehicle_id=vehicle_id,
        driver_id=driver_id,
        skip=skip,
        limit=limit,
        scoped_org_id=scoped_org_id,
    )


@router.post("/auto-assign", response_model=RouteAutoAssignResponse)
def auto_assign_routes(
    req: RouteAutoAssignRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Multi-vehicle fleet optimization: distribute unassigned parcels across available vehicles."""
    return RouteService.auto_assign(db, current_user, req)


@router.post("/import-stops", response_model=RouteImportStopsResponse)
def import_stops(
    req: RouteImportStopsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Bulk import stops from parsed tabular data with address normalization, Indian PIN validation, and geocoding."""
    return RouteService.import_stops(db, current_user, req)


@router.get("/import-template")
def get_import_template(
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Return standard CSV format for bulk importing delivery stops."""
    csv_content = (
        "location_name,address,pincode,latitude,longitude,notes,priority,service_minutes\n"
        "Customer Stop 1,\"123 MG Road, Indiranagar, Bengaluru\",560038,12.9783,77.6408,\"Deliver before 5 PM\",HIGH,5.0\n"
        "Customer Stop 2,\"456 Brigade Road, Ashok Nagar, Bengaluru\",560025,,,Call upon arrival,NORMAL,5.0\n"
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=logiflows_stops_template.csv"},
    )


@router.post("/stream-token", response_model=StreamTokenResponse)
def get_stream_token(
    current_user: User = Depends(require_staff),
):
    """Generate a single-use 60s stream token for authenticating SSE EventSource connections."""
    token = create_stream_token(
        user_id=current_user.id,
        organization_id=current_user.organization_id or 0,
        role=current_user.role.value,
        branch_id=current_user.branch_id,
    )
    return StreamTokenResponse(
        token=token,
        expires_in_seconds=60,
        stream_url=f"/api/v1/routes/live/fleet?token={token}",
    )


@router.get("/live/fleet")
async def stream_live_fleet(
    request: Request,
    token: Optional[str] = Query(None),
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
    auth_db: Session = Depends(get_db),
):
    """
    Server-Sent Events (SSE) streaming endpoint for tenant-wide live fleet tracking.
    Releases DB session immediately after initial auth lookup and supports Last-Event-ID replay.
    """
    from app.services.broadcaster import format_sse_frame, replay_outbox_events_since

    org_id: Optional[int] = None
    try:
        if token and token.startswith("st_"):
            payload = verify_and_consume_stream_token(token)
            if not payload:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired stream token")
            org_id = payload.get("organization_id")
        else:
            auth_header = request.headers.get("Authorization") or (f"Bearer {token}" if token else "")
            if not auth_header:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
            from app.dependencies.auth_deps import get_current_user_from_token

            user = await get_current_user_from_token(auth_header, auth_db)
            if user.role not in (UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient privileges for fleet live stream")
            org_id = user.organization_id

        if not org_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tenant organization context required")

        replay = replay_outbox_events_since(last_event_id, organization_id=int(org_id), db=auth_db, limit=50)
    finally:
        auth_db.close()
    queue = route_event_broadcaster.subscribe_fleet(org_id)

    async def event_generator():
        seen_ids: set[str] = set()
        initial_data = {
            "type": "FLEET_STREAM_CONNECTED",
            "organization_id": org_id,
            "resync_required": replay["resync_required"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        yield format_sse_frame(initial_data)
        for evt in replay["events"]:
            eid = str(evt.get("event_id") or "")
            if eid:
                seen_ids.add(eid)
            yield format_sse_frame(evt)

        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event_data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    eid = str(event_data.get("event_id") or "")
                    if eid and eid in seen_ids:
                        continue
                    if eid:
                        if len(seen_ids) > 500:
                            seen_ids.clear()
                        seen_ids.add(eid)
                    yield format_sse_frame(event_data)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            route_event_broadcaster.unsubscribe_fleet(org_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/alerts/{alert_id}/resolve", response_model=RouteAlertResponse)
def resolve_route_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Mark an operational alert as resolved."""
    return RouteService.resolve_alert(db, current_user, alert_id)


@router.get("/corridor-shortest-path")
def compute_tn_corridor_shortest_path(
    origin_city: str = Query(..., description="Origin Tamil Nadu city or hub"),
    dest_city: str = Query(..., description="Destination Tamil Nadu city or hub"),
    algorithm: str = Query("astar", pattern="^(dijkstra|astar)$"),
    vehicle_type: str = Query("VAN"),
    objective: str = Query("FASTEST", pattern="^(FASTEST|SHORTEST_DISTANCE)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Run Dijkstra or A* shortest-path graph solver across Tamil Nadu logistics hubs/city nodes."""
    from app.models.logistics_company import LogisticsCompany
    from app.models.enums import VehicleType
    from app.services.routing.graph_solvers import (
        CorridorNode,
        astar_shortest_path,
        build_tamil_nadu_corridor_graph,
        dijkstra_shortest_path,
    )

    try:
        vtype = VehicleType(vehicle_type.upper())
    except ValueError:
        vtype = VehicleType.VAN

    city_rows = (
        db.query(LogisticsCompany.demo_city, LogisticsCompany.latitude, LogisticsCompany.longitude)
        .filter(
            LogisticsCompany.state == "Tamil Nadu",
            LogisticsCompany.is_fallback_location.is_(False),
        )
        .distinct(LogisticsCompany.demo_city)
        .all()
    )
    city_coords = {}
    for c_name, lat, lng in city_rows:
        if c_name and c_name not in city_coords:
            city_coords[c_name] = CorridorNode(node_id=c_name, name=c_name, latitude=float(lat), longitude=float(lng))

    if origin_city not in city_coords or dest_city not in city_coords:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Origin '{origin_city}' or destination '{dest_city}' not found in Tamil Nadu city network.",
        )

    node_map, adj = build_tamil_nadu_corridor_graph(list(city_coords.values()), k_nearest=6, vehicle_type=vtype)
    if algorithm == "dijkstra":
        res = dijkstra_shortest_path(node_map, adj, origin_city, dest_city, objective=objective)
    else:
        res = astar_shortest_path(node_map, adj, origin_city, dest_city, objective=objective)

    return {
        "algorithm": res.algorithm,
        "origin_city": origin_city,
        "dest_city": dest_city,
        "path_cities": res.path_ids,
        "total_distance_km": res.total_distance_km,
        "total_duration_min": res.total_duration_min,
        "edges_explored": res.edges_explored,
    }


@router.post("/multi-vehicle-plan")
def run_multi_vehicle_capacity_plan(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Allocate eligible parcels across available company vehicles with explicit unassigned reason reporting."""
    from app.models.branch import Branch
    from app.models.parcel import Parcel
    from app.models.vehicle import Vehicle
    from app.models.enums import ParcelStatus, VehicleStatus
    from app.services.routing.graph_solvers import (
        DispatchCandidateParcel,
        DispatchCandidateVehicle,
        plan_multi_vehicle_dispatch,
    )

    veh_q = db.query(Vehicle).filter(Vehicle.is_active.is_(True))
    p_q = db.query(Parcel).filter(
        Parcel.delivery_status.in_(
            [ParcelStatus.BOOKED, ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED, ParcelStatus.AT_ORIGIN_HUB]
        )
    )
    if scoped_org_id is not None:
        veh_q = veh_q.filter(Vehicle.organization_id == scoped_org_id)
        p_q = p_q.join(Branch, Parcel.origin_branch_id == Branch.id).filter(Branch.organization_id == scoped_org_id)
    if branch_id is not None:
        veh_q = veh_q.filter(Vehicle.branch_id == branch_id)
        p_q = p_q.filter(Parcel.origin_branch_id == branch_id)

    veh_rows = veh_q.all()
    parcel_rows = p_q.limit(250).all()

    candidates_v = [
        DispatchCandidateVehicle(
            vehicle_id=v.id,
            vehicle_number=v.vehicle_number,
            vehicle_type=v.vehicle_type,
            max_weight_kg=float(v.max_weight_kg or 0.0),
            status=v.status,
        )
        for v in veh_rows
    ]
    candidates_p = [
        DispatchCandidateParcel(
            parcel_id=p.id,
            tracking_number=p.tracking_number,
            weight_kg=float(p.weight_kg or 1.0),
            latitude=p.dest_latitude if p.dest_latitude is not None else p.origin_latitude,
            longitude=p.dest_longitude if p.dest_longitude is not None else p.origin_longitude,
            priority=p.priority or "NORMAL",
        )
        for p in parcel_rows
    ]

    assigned, unassigned = plan_multi_vehicle_dispatch(candidates_v, candidates_p)
    return {
        "total_eligible_parcels": len(candidates_p),
        "available_vehicles_count": sum(1 for v in candidates_v if v.status == VehicleStatus.AVAILABLE),
        "assigned_vehicles": [
            {
                "vehicle_id": a.vehicle_id,
                "vehicle_number": a.vehicle_number,
                "vehicle_type": a.vehicle_type,
                "assigned_parcel_count": len(a.assigned_parcel_ids),
                "assigned_parcel_ids": a.assigned_parcel_ids,
                "total_weight_kg": a.total_weight_kg,
                "max_weight_kg": a.max_weight_kg,
                "utilization_pct": a.utilization_pct,
            }
            for a in assigned
        ],
        "unassigned_parcels": [
            {
                "parcel_id": u.parcel_id,
                "tracking_number": u.tracking_number,
                "reason_code": u.reason_code,
                "explanation": u.explanation,
            }
            for u in unassigned
        ],
    }


@router.get("/{route_id}", response_model=DeliveryRouteResponse)
def get_route(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve full details, ordered stops, and polyline geometry for a single route."""
    return RouteService.get_route(db, current_user, route_id)


@router.post("/{route_id}/reoptimize", response_model=DeliveryRouteResponse)
def reoptimize_route(
    route_id: int,
    req: RouteReoptimizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Re-optimize pending stops on an active route or apply a manual permutation."""
    return RouteService.reoptimize_route(db, current_user, route_id, req)


@router.post("/{route_id}/driver-optimize", response_model=DeliveryRouteResponse)
def driver_optimize_assigned_route(
    route_id: int,
    req: RouteReoptimizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Allow an assigned delivery agent/driver to re-sequence their own pending stops."""
    return RouteService.driver_optimize_route(db, current_user, route_id, req)


@router.post("/{route_id}/dispatch", response_model=DeliveryRouteResponse)
def dispatch_route(
    route_id: int,
    req: RouteDispatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Atomically claim vehicle, link driver assignments, transition parcels, and dispatch route."""
    return RouteService.dispatch_route(db, current_user, route_id, req)


@router.post("/{route_id}/start", response_model=DeliveryRouteResponse)
def start_route(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Transition a DISPATCHED route into active IN_PROGRESS execution."""
    return RouteService.start_route(db, current_user, route_id)


@router.post("/{route_id}/stops/{stop_id}/update", response_model=DeliveryRouteResponse)
def update_route_stop(
    route_id: int,
    stop_id: int,
    req: RouteStopUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Update a route stop status with optional GPS coords and auto-complete route when done."""
    return RouteService.update_stop_status(db, current_user, route_id, stop_id, req)


@router.post("/{route_id}/stops/{stop_id}/pod", response_model=ProofOfDeliveryResponse)
def submit_proof_of_delivery(
    route_id: int,
    stop_id: int,
    req: ProofOfDeliveryCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Submit proof of delivery (recipient name, signature, photo, OTP) and complete stop."""
    return PodService.submit_pod(db, current_user, route_id, stop_id, req)


@router.get("/{route_id}/stops/{stop_id}/pod", response_model=ProofOfDeliveryResponse)
def get_proof_of_delivery(
    route_id: int,
    stop_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve proof of delivery details for a completed stop."""
    from app.models.proof_of_delivery import ProofOfDelivery
    pod = db.query(ProofOfDelivery).filter(ProofOfDelivery.route_stop_id == stop_id, ProofOfDelivery.route_id == route_id).first()
    if not pod:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proof of delivery not found for this stop")
    if current_user.role != UserRole.SUPER_ADMIN and pod.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return ProofOfDeliveryResponse.model_validate(pod)


@router.post("/{route_id}/cancel", response_model=DeliveryRouteResponse)
def cancel_route(
    route_id: int,
    req: RouteCancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Cancel a route plan or active dispatch, restoring vehicle availability and parcel state."""
    return RouteService.cancel_route(db, current_user, route_id, req)


@router.get("/{route_id}/allocation-recommendations", response_model=RouteAllocationRecommendationResponse)
def get_route_allocation_recommendations(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Retrieve explainable ranked driver and vehicle allocation recommendations with blocking reasons."""
    return RouteService.get_route_allocation_recommendations(db, current_user, route_id)


@router.post("/{route_id}/telemetry", response_model=DriverTelemetryResponse)
def ingest_driver_telemetry(
    route_id: int,
    req: DriverTelemetryInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Ingest driver GPS stream, check freshness, and recalculate dynamic remaining ETAs."""
    return RouteService.ingest_driver_telemetry(db, current_user, route_id, req)


@router.get("/{route_id}/trail", response_model=RouteTrailResponse)
def get_route_trail(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve historical recorded GPS breadcrumbs for route replay."""
    return RouteService.get_trail(db, current_user, route_id)


@router.get("/{route_id}/telemetry/latest", response_model=DriverLocationResponse)
def get_latest_route_telemetry(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve latest recorded GPS observation for a route."""
    return RouteService.get_latest_telemetry(db, current_user, route_id)


@router.post("/{route_id}/reroute", response_model=DeliveryRouteResponse)
def reroute_active_route(
    route_id: int,
    req: RouteRerouteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Recalculate remaining road path from current GPS position and persist RouteRevision."""
    return RouteService.reroute_active_route(db, current_user, route_id, req)


@router.get("/{route_id}/eta", response_model=RouteETAResponse)
def get_route_eta(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve deterministic ETA summary in UTC and Asia/Kolkata IST display format."""
    return RouteService.get_route_eta(db, current_user, route_id)


@router.get("/{route_id}/history", response_model=RouteHistoryDetailResponse)
def get_route_history(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve full route execution metrics, revisions, and telemetry point count."""
    return RouteService.get_route_history(db, current_user, route_id)


@router.post("/{route_id}/complete", response_model=DeliveryRouteResponse)
def complete_route(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Mark an IN_PROGRESS route as COMPLETED after all stops are handled."""
    return RouteService.complete_route(db, current_user, route_id)


@router.get("/{route_id}/alerts", response_model=List[RouteAlertResponse])
def get_route_alerts(
    route_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieve operational alerts (e.g. off-route, delay) for route."""
    return RouteService.get_alerts(db, current_user, route_id)


@router.get("/{route_id}/events")
async def stream_route_events(
    route_id: int,
    request: Request,
    token: Optional[str] = Query(None),
    auth_db: Session = Depends(get_db),
):
    """
    Server-Sent Events (SSE) streaming endpoint for real-time route lifecycle and telemetry events.
    Closes DB session immediately after verifying authorization.
    """
    from app.services.broadcaster import format_sse_frame
    from app.dependencies.auth_deps import get_current_user_from_token

    auth_header = request.headers.get("Authorization") or (f"Bearer {token}" if token else "")
    try:
        if not auth_header:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

        current_user = await get_current_user_from_token(auth_header, auth_db)
        route = RouteService._get_route_scoped(auth_db, current_user, route_id)
        initial_data = {
            "type": "INITIAL_STATE",
            "route_id": route.id,
            "route_code": route.route_code,
            "status": route.status.value,
            "driver_id": route.driver_id,
            "vehicle_id": route.vehicle_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        r_key = str(route.id)
    finally:
        auth_db.close()

    queue = route_event_broadcaster.subscribe(r_key)

    async def event_generator():
        yield format_sse_frame(initial_data)

        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event_data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield format_sse_frame(event_data)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            route_event_broadcaster.unsubscribe(r_key, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
