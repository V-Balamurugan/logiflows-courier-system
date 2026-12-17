from typing import List, Optional
from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.assignment import (
    AssignmentCreate,
    AssignmentStatusUpdate,
    AssignmentResponse,
    AssignmentCancelRequest,
    DispatchSuggestionsResponse
)
from app.models.user import User
from app.models.enums import AssignmentStatus
from app.services.assignment_service import AssignmentService
from app.services.idempotency_service import IdempotencyService
from app.dependencies.auth_deps import require_branch_manager_or_higher, require_staff, resolve_scoped_org_id

router = APIRouter(prefix="/assignments", tags=["Delivery Assignments"])


def _serialize_assignment(assignment) -> AssignmentResponse:
    return AssignmentResponse(
        id=assignment.id,
        parcel_id=assignment.parcel_id,
        employee_id=assignment.employee_id,
        vehicle_id=assignment.vehicle_id,
        assignment_type=assignment.assignment_type,
        assignment_source=assignment.assignment_source or "MANUAL_ASSIGNMENT",
        status=assignment.status,
        notes=assignment.notes,
        assigned_at=assignment.assigned_at,
        completed_at=assignment.completed_at,
        created_at=assignment.created_at,
        employee_name=assignment.employee.full_name if assignment.employee else None,
        tracking_number=assignment.parcel.tracking_number if assignment.parcel else None,
        parcel_status=assignment.parcel.delivery_status.value if (assignment.parcel and assignment.parcel.delivery_status) else None,
        vehicle_number=assignment.vehicle.vehicle_number if assignment.vehicle else None,
    )


@router.post("", response_model=AssignmentResponse, status_code=status.HTTP_201_CREATED)
def create_assignment(
    data: AssignmentCreate,
    response: Response,
    idempotency_key_header: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Assigns a parcel to a delivery agent and optional vehicle (idempotency-protected)."""
    req_dump = data.model_dump(mode="json")
    if idempotency_key_header:
        cached = IdempotencyService.check_existing(
            db,
            actor_user_id=current_user.id,
            scope="POST:/assignments",
            idempotency_key=idempotency_key_header,
            payload=req_dump,
        )
        if cached is not None:
            response.status_code = status.HTTP_200_OK
            return cached
    assignment = AssignmentService.create_assignment(db, current_user, data, scoped_org_id=scoped_org_id)
    res = AssignmentService.serialize_assignment(db, assignment)
    if idempotency_key_header:
        IdempotencyService.store_result(
            db,
            actor_user_id=current_user.id,
            scope="POST:/assignments",
            idempotency_key=idempotency_key_header,
            payload=req_dump,
            response_body=res,
            response_status=201,
        )
    return res


@router.get("/eligible-agents")
def list_eligible_agents(
    parcel_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    branch_id: Optional[int] = Query(None),
    role: Optional[str] = Query(None),
    availability: Optional[str] = Query(None),
    vehicle_type: Optional[str] = Query(None),
    max_distance_km: Optional[float] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Search and filter eligible agents with real company, branch, employee ID, vehicle, and proximity data."""
    return AssignmentService.list_eligible_agents(
        db,
        current_user,
        parcel_id=parcel_id,
        company_id=company_id,
        district=district,
        city=city,
        branch_id=branch_id,
        role=role,
        availability=availability,
        vehicle_type=vehicle_type,
        max_distance_km=max_distance_km,
        search=search,
        scoped_org_id=scoped_org_id,
    )


@router.get("", response_model=List[AssignmentResponse])
def list_assignments(
    employee_id: Optional[int] = Query(None),
    status: Optional[AssignmentStatus] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Lists assignments for staff or delivery personnel."""
    return AssignmentService.list_assignments(
        db, current_user, employee_id=employee_id, status=status, scoped_org_id=scoped_org_id
    )


@router.get("/suggestions/{parcel_id}", response_model=DispatchSuggestionsResponse)
def get_dispatch_suggestions(
    parcel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """
    Returns explainable dispatch recommendations for a parcel, showing candidate agents'
    workload utilization and vehicles' payload capacity compatibility.
    """
    return AssignmentService.get_dispatch_suggestions(db, current_user, parcel_id, scoped_org_id=scoped_org_id)


@router.get("/{assignment_id}", response_model=AssignmentResponse)
def get_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """Retrieves assignment details with tenant isolation."""
    assignment = AssignmentService.get_assignment(db, current_user, assignment_id)
    return AssignmentService.serialize_assignment(db, assignment)


@router.put("/{assignment_id}/status", response_model=AssignmentResponse)
def update_assignment_status(
    assignment_id: int,
    req: AssignmentStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """Updates assignment status (e.g. IN_PROGRESS, COMPLETED)."""
    assignment = AssignmentService.update_assignment_status(db, current_user, assignment_id, req)
    return AssignmentService.serialize_assignment(db, assignment)


@router.post("/{assignment_id}/cancel", response_model=AssignmentResponse)
def cancel_assignment(
    assignment_id: int,
    req: AssignmentCancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher)
):
    """Cancels an active delivery assignment, restores resources, and logs state transition."""
    assignment = AssignmentService.cancel_assignment(db, current_user, assignment_id, req.reason)
    return AssignmentService.serialize_assignment(db, assignment)
