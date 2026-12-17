"""End-to-end courier lifecycle workflow API: agent next-action, two-party handovers, sorting, manifest loading, and exceptions."""
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import get_db
from app.dependencies.auth_deps import require_branch_manager_or_higher as require_manager, require_staff, resolve_scoped_org_id
from app.models.lifecycle import CustodyHandover
from app.models.user import User
from app.services.gpfd.dispatch_service import DispatchService
from app.services.lifecycle_service import LifecycleService

router = APIRouter(prefix="/lifecycle", tags=["Automated Courier Lifecycle"])


class LocationActionRequest(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None


class VerifyQrRequest(BaseModel):
    qr_payload: str = Field(..., min_length=3)
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class ConfirmPickupRequest(BaseModel):
    qr_payload: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    notes: Optional[str] = None
    confirmed_acknowledgment: bool = True
    pickup_otp_code: Optional[str] = Field(None, min_length=6, max_length=6)
    verified_weight_kg: Optional[float] = Field(None, gt=0.0, le=5000.0)
    condition_notes: Optional[str] = Field(None, max_length=500)


class AuthorizeDirectDeliveryRequest(BaseModel):
    authorize: bool = True
    reason: Optional[str] = Field(None, max_length=255)


class StartTransportationRequest(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    alternative_id: Optional[str] = None
    confirmed_acknowledgment: bool = True
    provider: str = "auto"


class OptimizePickupsRequest(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    objective: str = "FASTEST"


class ReportExceptionRequest(BaseModel):
    exception_type: str = Field(..., min_length=3, max_length=64)
    description: str = Field(..., min_length=3, max_length=2000)
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class InitiateHandoverRequest(BaseModel):
    tracking_number: str
    handover_type: str = "PICKUP_TO_ORIGIN_BRANCH"
    branch_id: Optional[int] = None
    manifest_id: Optional[int] = None
    qr_payload: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    notes: Optional[str] = None


class ConfirmHandoverRequest(BaseModel):
    qr_payload: str = Field(..., min_length=3)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    notes: Optional[str] = None


class SortParcelRequest(BaseModel):
    qr_payload: Optional[str] = None


class VerifyItemLoadRequest(BaseModel):
    qr_payload: str = Field(..., min_length=3)


class DeclineAssignmentRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=255)


class ResolveExceptionRequest(BaseModel):
    resolution_notes: str = Field(..., min_length=3, max_length=2000)
    status: str = "RESOLVED"


@router.get("/workflow-mode", response_model=Dict[str, Any])
def get_workflow_mode():
    """Return active manual/automation workflow mode and subsystem feature flags."""
    return {
        "logistics_workflow_mode": (settings.LOGISTICS_WORKFLOW_MODE or "manual").lower(),
        "is_manual_mode": settings.is_manual_mode,
        "auto_pickup_assignment_enabled": bool(settings.AUTO_PICKUP_ASSIGNMENT_ENABLED),
        "auto_last_mile_assignment_enabled": bool(settings.AUTO_LAST_MILE_ASSIGNMENT_ENABLED),
        "auto_vehicle_allocation_enabled": bool(settings.AUTO_VEHICLE_ALLOCATION_ENABLED),
        "auto_branch_selection_enabled": bool(settings.AUTO_BRANCH_SELECTION_ENABLED),
        "route_optimization_enabled": bool(settings.ROUTE_OPTIMIZATION_ENABLED),
        "live_tracking_enabled": bool(settings.LIVE_TRACKING_ENABLED),
        "qr_verification_enabled": bool(settings.QR_VERIFICATION_ENABLED),
        "notifications_enabled": bool(settings.NOTIFICATIONS_ENABLED),
    }


@router.post("/assignments/{assignment_id}/accept", response_model=Dict[str, Any])
def accept_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Delivery agent explicitly accepts an assigned pickup or last-mile task."""
    return LifecycleService.accept_assignment(db, current_user, assignment_id)


@router.post("/assignments/{assignment_id}/decline", response_model=Dict[str, Any])
def decline_assignment(
    assignment_id: int,
    payload: DeclineAssignmentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Delivery agent declines before collection; returns parcel to manual queue without auto-reassignment."""
    return LifecycleService.decline_assignment(db, current_user, assignment_id, payload.reason)


@router.get("/operations-center", response_model=Dict[str, Any])
def get_operations_center(
    company_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Centralized manual operations center queues across all 12 lifecycle stages."""
    return LifecycleService.get_operations_center(
        db,
        current_user,
        company_id=company_id if company_id is not None else scoped_org_id,
        branch_id=branch_id,
        district=district,
        city=city,
        search=search,
    )


@router.get("/agents/me/tasks", response_model=Dict[str, Any])
def get_my_workflow_tasks(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Unified stage-aware next-action task list for the signed-in courier/driver."""
    return LifecycleService.get_agent_workflow_tasks(db, current_user)


@router.get("/parcels/{tracking_number}/next-action", response_model=Dict[str, Any])
def get_parcel_next_action(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Authoritative stage-aware next-action resolver for a specific parcel."""
    return LifecycleService.get_parcel_next_action(db, current_user, tracking_number)


@router.post("/parcels/{tracking_number}/start-pickup-navigation", response_model=Dict[str, Any])
def start_pickup_navigation(
    tracking_number: str,
    payload: LocationActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Begin pickup navigation from agent current GPS to sender pickup location."""
    return LifecycleService.start_pickup_navigation(
        db,
        current_user,
        tracking_number,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )


@router.post("/parcels/{tracking_number}/confirm-pickup-arrival", response_model=Dict[str, Any])
def confirm_pickup_arrival(
    tracking_number: str,
    payload: LocationActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Record sender doorstep arrival timestamp & GPS proximity without confirming parcel collection."""
    return LifecycleService.confirm_pickup_arrival(
        db,
        current_user,
        tracking_number,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_m=payload.accuracy_m,
    )


@router.post("/parcels/{tracking_number}/verify-pickup-qr", response_model=Dict[str, Any])
def verify_pickup_qr(
    tracking_number: str,
    payload: VerifyQrRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Verify parcel QR authenticity, assignment ownership, custody, and replay protection prior to pickup confirmation."""
    return LifecycleService.verify_pickup_qr(
        db,
        current_user,
        tracking_number,
        qr_payload=payload.qr_payload,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )


@router.post("/parcels/{tracking_number}/confirm-pickup", response_model=Dict[str, Any])
def confirm_pickup_from_sender(
    tracking_number: str,
    payload: ConfirmPickupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Confirm physical parcel pickup via QR scan, record custody, and resolve the next authorized destination."""
    return LifecycleService.confirm_pickup_from_sender(
        db,
        current_user,
        tracking_number,
        qr_payload=payload.qr_payload,
        latitude=payload.latitude,
        longitude=payload.longitude,
        notes=payload.notes,
        confirmed_acknowledgment=payload.confirmed_acknowledgment,
        pickup_otp_code=payload.pickup_otp_code,
        verified_weight_kg=payload.verified_weight_kg,
        condition_notes=payload.condition_notes,
    )


@router.post("/parcels/{tracking_number}/authorize-direct-delivery", response_model=Dict[str, Any])
def authorize_direct_delivery(
    tracking_number: str,
    payload: AuthorizeDirectDeliveryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """Manager/Admin policy gate to authorize or revoke direct Sender->Receiver delivery when permitted."""
    return LifecycleService.authorize_direct_delivery(
        db,
        current_user,
        tracking_number,
        authorize=payload.authorize,
        reason=payload.reason,
    )


@router.post("/parcels/{tracking_number}/start-transportation", response_model=Dict[str, Any])
def start_transportation(
    tracking_number: str,
    payload: StartTransportationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Explicitly begin parcel transportation toward the assigned Origin Branch or Receiver Location."""
    return LifecycleService.start_transportation(
        db,
        current_user,
        tracking_number,
        latitude=payload.latitude,
        longitude=payload.longitude,
        alternative_id=payload.alternative_id,
        confirmed_acknowledgment=payload.confirmed_acknowledgment,
        provider=payload.provider,
    )


@router.post("/parcels/{tracking_number}/confirm-branch-arrival", response_model=Dict[str, Any])
def confirm_branch_arrival(
    tracking_number: str,
    payload: LocationActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Record delivery agent arrival at Origin Branch without skipping two-party branch receipt verification."""
    return LifecycleService.confirm_branch_arrival(
        db,
        current_user,
        tracking_number,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )


@router.post("/parcels/{tracking_number}/confirm-receiver-arrival", response_model=Dict[str, Any])
def confirm_receiver_arrival(
    tracking_number: str,
    payload: LocationActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Record delivery agent arrival at receiver location before secure QR/OTP/signature confirmation."""
    return LifecycleService.confirm_receiver_arrival(
        db,
        current_user,
        tracking_number,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )


@router.post("/parcels/{tracking_number}/verify-delivery-qr", response_model=Dict[str, Any])
def verify_delivery_qr(
    tracking_number: str,
    payload: VerifyQrRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Verify parcel QR and active delivery custody before initiating receiver OTP confirmation."""
    return LifecycleService.verify_delivery_qr(
        db,
        current_user,
        tracking_number,
        qr_payload=payload.qr_payload,
    )


@router.post("/agents/me/optimize-pickups", response_model=Dict[str, Any])
def optimize_my_pickups(
    payload: OptimizePickupsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Optimize multi-parcel pickup stop sequence and subsequent Origin Branch drop-off."""
    return LifecycleService.optimize_my_pickups(
        db,
        current_user,
        latitude=payload.latitude,
        longitude=payload.longitude,
        objective=payload.objective,
    )


@router.post("/parcels/{tracking_number}/report-exception", response_model=Dict[str, Any])
def report_parcel_exception(
    tracking_number: str,
    payload: ReportExceptionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Report operational delivery/routing/GPS exception while preserving verified custody & state."""
    return LifecycleService.report_parcel_exception(
        db,
        current_user,
        tracking_number,
        exception_type=payload.exception_type,
        description=payload.description,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )


@router.post("/handovers/initiate", response_model=Dict[str, Any])
def initiate_two_party_handover(
    payload: InitiateHandoverRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Initiate a two-party physical parcel handover request (awaiting recipient QR acknowledgment)."""
    ho = LifecycleService.initiate_handover(
        db,
        current_user,
        tracking_number=payload.tracking_number,
        handover_type=payload.handover_type,
        branch_id=payload.branch_id,
        manifest_id=payload.manifest_id,
        qr_payload=payload.qr_payload,
        latitude=payload.latitude,
        longitude=payload.longitude,
        notes=payload.notes,
    )
    return {
        "handover_id": ho.id,
        "handover_code": ho.handover_code,
        "handover_type": ho.handover_type,
        "status": ho.status,
        "branch_id": ho.branch_id,
        "initiated_by_id": ho.initiated_by_id,
    }


@router.post("/handovers/{handover_id}/confirm", response_model=Dict[str, Any])
def confirm_two_party_handover(
    handover_id: int,
    payload: ConfirmHandoverRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Confirm physical parcel receipt via QR scan (enforces initiated_by_id != current_user.id)."""
    return LifecycleService.confirm_handover(
        db,
        current_user,
        handover_id=handover_id,
        qr_payload=payload.qr_payload,
        latitude=payload.latitude,
        longitude=payload.longitude,
        notes=payload.notes,
    )


@router.get("/handovers/pending", response_model=Dict[str, Any])
def list_pending_handovers(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """List pending two-party physical handovers visible to current branch/agent."""
    q = db.query(CustodyHandover).filter(CustodyHandover.status == "INITIATED")
    if current_user.role.value != "SUPER_ADMIN":
        q = q.filter(CustodyHandover.organization_id == current_user.organization_id)
        if current_user.role.value == "BRANCH_MANAGER" and current_user.branch_id:
            q = q.filter(
                (CustodyHandover.branch_id.is_(None))
                | (CustodyHandover.branch_id == current_user.branch_id)
            )
    if branch_id is not None:
        q = q.filter(CustodyHandover.branch_id == branch_id)

    rows = q.order_by(CustodyHandover.initiated_at.desc()).limit(50).all()
    return {
        "count": len(rows),
        "handovers": [
            {
                "id": h.id,
                "handover_code": h.handover_code,
                "handover_type": h.handover_type,
                "status": h.status,
                "parcel_id": h.parcel_id,
                "tracking_number": h.parcel.tracking_number if h.parcel else None,
                "branch_id": h.branch_id,
                "branch_name": h.branch.branch_name if h.branch else None,
                "initiated_by_id": h.initiated_by_id,
                "initiated_by_name": h.initiated_by.full_name if h.initiated_by else None,
                "can_confirm": h.initiated_by_id != current_user.id,
                "initiated_at": h.initiated_at.isoformat() if h.initiated_at else None,
            }
            for h in rows
        ],
    }


@router.get("/sorting-queue", response_model=Dict[str, Any])
def get_sorting_queue(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """Destination-grouped origin branch sorting & consolidation queue."""
    return LifecycleService.get_sorting_queue(db, current_user, branch_id=branch_id)


@router.post("/parcels/{tracking_number}/sort", response_model=Dict[str, Any])
def sort_parcel_to_destination(
    tracking_number: str,
    payload: SortParcelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """Confirm parcel sorting by QR scan -> transitions AT_ORIGIN_BRANCH -> SORTED."""
    return LifecycleService.sort_parcel_to_destination(
        db, current_user, tracking_number, qr_payload=payload.qr_payload
    )


@router.post("/linehaul/auto-allocate", response_model=Dict[str, Any])
def auto_allocate_linehaul_manifests(
    origin_branch_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """Automatically group unassigned parcels by destination and pack onto available linehaul vehicles."""
    return LifecycleService.auto_allocate_manifests(db, current_user, origin_branch_id)


@router.post("/linehaul/manifests/{manifest_id}/verify-item-load", response_model=Dict[str, Any])
def verify_manifest_item_load(
    manifest_id: int,
    payload: VerifyItemLoadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Itemized per-parcel QR loading verification (manifest header QR cannot bypass per-parcel scan)."""
    return LifecycleService.verify_manifest_item_load(db, current_user, manifest_id, payload.qr_payload)


@router.post("/parcels/{tracking_number}/trigger-last-mile-dispatch", response_model=Dict[str, Any])
def trigger_last_mile_dispatch(
    tracking_number: str,
    force_enable: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """Trigger Destination-Branch-anchored GPFD Last-Mile auto-dispatch for an arrived parcel."""
    from app.models.parcel import Parcel

    parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    req = DispatchService.enqueue_last_mile_dispatch_for_parcel(db, parcel, force_enable=force_enable, commit=True)
    if not req:
        raise HTTPException(status_code=409, detail="Parcel is not eligible for Last-Mile GPFD dispatch")
    return {
        "dispatch_request_id": req.id,
        "tracking_number": parcel.tracking_number,
        "assignment_type": req.assignment_type,
        "dispatch_status": req.dispatch_status,
        "search_anchor_branch_id": req.origin_branch_id,
    }


@router.get("/exceptions", response_model=Dict[str, Any])
def list_operational_exceptions(
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """List operational exceptions (15-min timeouts, OTP locks, linehaul discrepancies)."""
    return LifecycleService.list_exceptions(db, current_user, status_filter=status)


@router.post("/exceptions/{exception_id}/resolve", response_model=Dict[str, Any])
def resolve_operational_exception(
    exception_id: int,
    payload: ResolveExceptionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    """Resolve an open operational exception cleanly with resolution notes."""
    return LifecycleService.resolve_exception(
        db,
        current_user,
        exception_id=exception_id,
        resolution_notes=payload.resolution_notes,
        target_status=payload.status,
    )
