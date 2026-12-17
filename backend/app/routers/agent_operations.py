"""Unified Role-Based Agent Operations & Control Center API Router."""
from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import (
    require_branch_manager_or_higher,
    require_staff,
    resolve_scoped_org_id,
)
from app.integrations.firebase_realtime import _write_rtdb
from app.models.enums import RouteStopStatus, UserRole
from app.models.lifecycle import OperationalException
from app.models.linehaul import LinehaulManifest
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.route import DeliveryRouteResponse, RouteReoptimizeRequest
from app.services.agent_operations_service import AgentOperationsService
from app.services.audit_service import record_audit_log
from app.services.broadcaster import milestone_broadcaster, route_event_broadcaster
from app.services.notification_service import NotificationService
from app.services.route_service import RouteService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent-ops", tags=["Agent Operations & Control Center"])


class DutyAndIssuesRequest(BaseModel):
    availability_state: Optional[str] = Field(
        None,
        description="AVAILABLE | BUSY | ON_TRIP | ON_BREAK | UNAVAILABLE | OFFLINE",
    )
    is_online: Optional[bool] = None
    shift_active: Optional[bool] = None
    unavailable_reason: Optional[str] = Field(None, max_length=255)
    vehicle_issue_notes: Optional[str] = Field(None, max_length=500)
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)


class SupervisorOverrideRequest(BaseModel):
    action: str = Field(..., description="ASSIGN | REASSIGN | REASSIGN_VEHICLE | CANCEL | RESCHEDULE")
    parcel_id: int
    employee_id: Optional[int] = None
    vehicle_id: Optional[int] = None
    reason: str = Field(..., min_length=5, max_length=500)
    reschedule_at: Optional[datetime] = None
    organization_id: Optional[int] = None


class TripBreakdownRequest(BaseModel):
    description: str = Field(..., min_length=5, max_length=500)
    severity: str = Field("CRITICAL", pattern="^(MEDIUM|HIGH|CRITICAL)$")
    latitude: Optional[float] = Field(None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(None, ge=-180.0, le=180.0)


def _safe_rtdb_sync(path: str, payload: Dict[str, Any]) -> None:
    try:
        _write_rtdb("update", path, payload)
    except Exception as exc:
        logger.warning("Non-fatal Firebase RTDB sync skipped at %s: %s", path, type(exc).__name__)


@router.get("/workspace")
def get_agent_workspace(
    search: Optional[str] = Query(None, max_length=120),
    status_bucket: Optional[str] = Query(None, max_length=48),
    assignment_type: Optional[str] = Query(None, max_length=32),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
) -> Dict[str, Any]:
    """Mobile-friendly delivery agent / transport driver workspace payload."""
    return AgentOperationsService.get_delivery_agent_workspace(
        db,
        current_user,
        search=search,
        status_bucket=status_bucket,
        assignment_type=assignment_type,
    )


@router.get("/overview")
def get_supervisor_overview(
    organization_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None, max_length=100),
    role_filter: Optional[str] = Query(None, max_length=48),
    availability_filter: Optional[str] = Query(None, max_length=32),
    status_filter: Optional[str] = Query(None, max_length=48),
    vehicle_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None, max_length=120),
    sort_by: str = Query("workload", max_length=32),
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    x_organization_id: Optional[int] = Header(default=None, alias="X-Organization-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
) -> Dict[str, Any]:
    """Supervisor operations overview (Branch Manager, Org Admin, Super Admin)."""
    scoped_org = resolve_scoped_org_id(
        current_user,
        x_organization_id=organization_id if organization_id is not None else x_organization_id,
    )
    return AgentOperationsService.get_supervisor_operations_overview(
        db,
        current_user,
        scoped_org_id=scoped_org,
        branch_id=branch_id,
        district=district,
        role_filter=role_filter,
        availability_filter=availability_filter,
        status_filter=status_filter,
        vehicle_id=vehicle_id,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/agents/{agent_id}/detail")
def get_agent_operational_detail(
    agent_id: int,
    organization_id: Optional[int] = Query(None),
    x_organization_id: Optional[int] = Header(default=None, alias="X-Organization-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
) -> Dict[str, Any]:
    """Detailed drawer payload for a single agent: active custody, assignments & history."""
    scoped_org = resolve_scoped_org_id(
        current_user,
        x_organization_id=organization_id if organization_id is not None else x_organization_id,
    )
    return AgentOperationsService.get_agent_detail(
        db,
        current_user,
        agent_id,
        scoped_org_id=scoped_org,
    )


@router.post("/me/duty-and-issues")
def update_my_duty_and_issues(
    req: DutyAndIssuesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
) -> Dict[str, Any]:
    """Update agent shift/online status or report vehicle issue while preserving active custody."""
    result = AgentOperationsService.update_agent_duty_and_issues(
        db,
        current_user,
        availability_state=req.availability_state,
        is_online=req.is_online,
        shift_active=req.shift_active,
        unavailable_reason=req.unavailable_reason,
        vehicle_issue_notes=req.vehicle_issue_notes,
        latitude=req.latitude,
        longitude=req.longitude,
    )
    org_id = current_user.organization_id or 0
    evt_payload = {
        "event_type": "AGENT_DUTY_UPDATED",
        "agent_id": current_user.id,
        "availability_state": result.get("availability_state"),
        "is_online": result.get("is_online"),
        "shift_active": result.get("shift_active"),
        "active_custody_count": result.get("active_custody_count", 0),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if org_id:
        route_event_broadcaster.broadcast_fleet(org_id, "AGENT_DUTY_UPDATED", evt_payload)
    route_event_broadcaster.broadcast_user(current_user.id, "AGENT_DUTY_UPDATED", evt_payload)
    _safe_rtdb_sync(f"/agent_presence/{org_id}/{current_user.id}", evt_payload)
    return result


@router.post("/overrides")
def execute_supervisor_override(
    req: SupervisorOverrideRequest,
    x_organization_id: Optional[int] = Header(default=None, alias="X-Organization-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
) -> Dict[str, Any]:
    """Execute audited supervisor assignment/reassignment/vehicle-swap/cancel/reschedule override."""
    scoped_org = resolve_scoped_org_id(
        current_user,
        x_organization_id=req.organization_id if req.organization_id is not None else x_organization_id,
    )
    result = AgentOperationsService.supervisor_override_assignment(
        db,
        current_user,
        action=req.action,
        parcel_id=req.parcel_id,
        employee_id=req.employee_id,
        vehicle_id=req.vehicle_id,
        reason=req.reason,
        reschedule_at=req.reschedule_at,
        scoped_org_id=scoped_org,
    )
    parcel = db.query(Parcel).filter(Parcel.id == req.parcel_id).first()
    if parcel:
        org_id = parcel.current_owner_organization_id or parcel.booking_organization_id or (current_user.organization_id or 0)
        evt = {
            "event_type": f"SUPERVISOR_{req.action.upper()}",
            "parcel_id": parcel.id,
            "tracking_number": parcel.tracking_number,
            "assignment_id": result.get("assignment_id"),
            "employee_id": req.employee_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        milestone_broadcaster.broadcast(parcel.tracking_number, evt)
        if org_id:
            route_event_broadcaster.broadcast_fleet(org_id, evt["event_type"], evt)
        if req.employee_id:
            route_event_broadcaster.broadcast_user(req.employee_id, evt["event_type"], evt)
        _safe_rtdb_sync(f"/parcel_updates/{parcel.tracking_number}", evt)
    return result


@router.get("/live-map")
def get_live_operations_map(
    organization_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    x_organization_id: Optional[int] = Header(default=None, alias="X-Organization-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
) -> Dict[str, Any]:
    """Role-scoped live map entities: hubs, vehicles/agents with GPS freshness, pickups & deliveries."""
    scoped_org = resolve_scoped_org_id(
        current_user,
        x_organization_id=organization_id if organization_id is not None else x_organization_id,
    )
    return AgentOperationsService.get_live_operational_map(
        db,
        current_user,
        scoped_org_id=scoped_org,
        branch_id=branch_id,
    )


@router.post("/trips/{manifest_id}/breakdown")
def report_linehaul_trip_breakdown(
    manifest_id: int,
    req: TripBreakdownRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
) -> Dict[str, Any]:
    """Allow assigned transport driver or authorized supervisor to report a linehaul breakdown exception."""
    manifest = db.query(LinehaulManifest).filter(LinehaulManifest.id == manifest_id).first()
    if not manifest:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip manifest not found")

    if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != manifest.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip manifest not found")

    if current_user.role == UserRole.DELIVERY_AGENT and manifest.driver_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned transport driver or branch/org supervisor may report trip breakdown",
        )

    now = datetime.now(timezone.utc)
    exc = OperationalException(
        organization_id=manifest.organization_id,
        branch_id=manifest.origin_branch_id,
        manifest_id=manifest.id,
        exception_type="LINEHAUL_VEHICLE_BREAKDOWN",
        severity=req.severity,
        status="OPEN",
        title=f"Linehaul Breakdown Reported on {manifest.manifest_number}",
        description=req.description.strip(),
        assigned_to_id=manifest.driver_id,
    )
    db.add(exc)
    manifest.notes = f"{manifest.notes} | BREAKDOWN: {req.description.strip()}" if manifest.notes else f"BREAKDOWN: {req.description.strip()}"

    record_audit_log(
        db,
        action="LINEHAUL_BREAKDOWN_REPORTED",
        resource_type="LINEHAUL_MANIFEST",
        resource_id=str(manifest.id),
        details=f"Severity={req.severity}; description={req.description.strip()}",
        actor=current_user,
        organization_id=manifest.organization_id,
    )

    supervisors = (
        db.query(User)
        .filter(
            User.organization_id == manifest.organization_id,
            User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
            User.is_active.is_(True),
        )
        .all()
    )
    for sup in supervisors[:10]:
        NotificationService.send_in_app_notification(
            db,
            target_user=sup,
            organization_id=manifest.organization_id,
            branch_id=manifest.dest_branch_id,
            category="LINEHAUL_EXCEPTION",
            severity=req.severity,
            title=f"Trip Breakdown: {manifest.manifest_number}",
            message=f"Breakdown reported by {current_user.full_name}: {req.description.strip()}",
            dedup_key=f"trip_breakdown_{manifest.id}_{int(now.timestamp())}_{sup.id}",
        )

    db.commit()
    db.refresh(exc)

    evt = {
        "event_type": "LINEHAUL_BREAKDOWN_REPORTED",
        "manifest_id": manifest.id,
        "manifest_number": manifest.manifest_number,
        "exception_id": exc.id,
        "severity": req.severity,
        "timestamp": now.isoformat(),
    }
    route_event_broadcaster.broadcast_fleet(manifest.organization_id, "LINEHAUL_BREAKDOWN_REPORTED", evt)
    _safe_rtdb_sync(f"/linehaul_alerts/{manifest.organization_id}/{manifest.id}", evt)
    return {
        "exception_id": exc.id,
        "manifest_id": manifest.id,
        "manifest_number": manifest.manifest_number,
        "status": exc.status,
        "severity": exc.severity,
    }


@router.post("/routes/{route_id}/recalculate", response_model=DeliveryRouteResponse)
def recalculate_assigned_route(
    route_id: int,
    req: RouteReoptimizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Safely recalculate route order preserving completed stops and enforcing vehicle capacity limits."""
    route = db.query(DeliveryRoute).filter(DeliveryRoute.id == route_id).first()
    if not route:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")

    if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != route.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")

    if route.vehicle_id:
        veh = db.query(Vehicle).filter(Vehicle.id == route.vehicle_id).first()
        if veh and veh.max_weight_kg:
            pending_weight = 0.0
            for stop in route.stops:
                if stop.status in {RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED} and stop.parcel:
                    pending_weight += float(stop.parcel.pickup_verified_weight_kg or stop.parcel.weight_kg or 0.0)
            if pending_weight > float(veh.max_weight_kg):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Assigned vehicle weight capacity exceeded ({pending_weight:.1f} kg > {veh.max_weight_kg:.1f} kg max)",
                )

    if current_user.role == UserRole.DELIVERY_AGENT:
        return RouteService.driver_optimize_route(db, current_user, route_id, req)
    return RouteService.reoptimize_route(db, current_user, route_id, req)
