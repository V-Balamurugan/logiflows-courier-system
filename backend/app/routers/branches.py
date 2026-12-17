from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.branch import (
    AssignHubRequest,
    BranchCreate,
    BranchDashboardResponse,
    BranchDetailResponse,
    BranchResponse,
    BranchUpdate,
    HubSuggestionItem,
)
from app.models.dispatch_network import ServiceArea
from app.models.user import User
from app.services.branch_service import BranchService, serialize_branch, serialize_branches_batch
from app.services.service_area_service import ServiceAreaService
from app.dependencies.auth_deps import require_branch_manager_or_higher, require_org_admin, get_current_user, resolve_scoped_org_id

router = APIRouter(prefix="/branches", tags=["Branches"])


@router.get("", response_model=List[BranchResponse])
def list_branches(
    search: Optional[str] = Query(None, description="Search by name, code or city"),
    city: Optional[str] = Query(None, description="Filter by city"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    is_hub: Optional[bool] = Query(None, description="Filter to regional hubs only or local branches only"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Lists branches and hubs accessible to the current company operational context."""
    rows = BranchService.list_branches(
        db,
        current_user,
        search=search,
        city=city,
        is_active=is_active,
        is_hub=is_hub,
        scoped_org_id=scoped_org_id,
        skip=skip,
        limit=limit,
    )
    return serialize_branches_batch(db, rows)


@router.get("/hubs", response_model=List[BranchResponse])
def list_branch_hubs(
    search: Optional[str] = Query(None, description="Search hubs by name, code, or city"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Lists sorting and regional distribution hubs for the current company context."""
    rows = BranchService.list_branches(
        db,
        current_user,
        search=search,
        is_hub=True,
        scoped_org_id=scoped_org_id,
        skip=skip,
        limit=limit,
    )
    return serialize_branches_batch(db, rows)


@router.post("", response_model=BranchResponse, status_code=status.HTTP_201_CREATED)
def create_branch(
    data: BranchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Creates a new branch or hub under the authorized organization."""
    branch = BranchService.create_branch(db, current_user, data, scoped_org_id=scoped_org_id)
    return serialize_branch(db, branch)


class NearestBranchRequest(BaseModel):
    organization_id: Optional[int] = None
    sender_lat: float = Field(..., ge=-90.0, le=90.0)
    sender_lng: float = Field(..., ge=-180.0, le=180.0)
    pincode: Optional[str] = None
    district: Optional[str] = None
    agent_lat: Optional[float] = Field(None, ge=-90.0, le=90.0)
    agent_lng: Optional[float] = Field(None, ge=-180.0, le=180.0)
    weight_kg: float = Field(1.0, gt=0.0)
    enforce_operating_hours: bool = False


class ServiceAreaToggleRequest(BaseModel):
    is_serviceable: bool
    unavailable_reason: Optional[str] = None


@router.get("/service-areas", response_model=Dict[str, Any])
def list_service_areas(
    organization_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Ensure and list 38 Tamil Nadu district service areas for an organization."""
    org_id = organization_id or scoped_org_id or current_user.organization_id
    if not org_id:
        from app.models.organization import Organization
        first_org = db.query(Organization).filter(Organization.is_active == True).order_by(Organization.id.asc()).first()
        if not first_org:
            raise HTTPException(status_code=404, detail="No active courier organization found")
        org_id = first_org.id

    rows = ServiceAreaService.ensure_38_district_service_areas(db, org_id)
    if district:
        rows = [r for r in rows if district.strip().lower() in r.district.lower()]
    return {
        "organization_id": org_id,
        "count": len(rows),
        "service_areas": [
            {
                "id": r.id,
                "organization_id": r.organization_id,
                "district": r.district,
                "city": r.city,
                "pincode": r.pincode,
                "primary_hub_id": r.primary_hub_id,
                "fallback_hub_id": r.fallback_hub_id,
                "is_serviceable": r.is_serviceable,
                "unavailable_reason": r.unavailable_reason,
                "service_radius_km": r.service_radius_km,
            }
            for r in rows
        ],
    }


@router.patch("/service-areas/{service_area_id}", response_model=Dict[str, Any])
def update_service_area_status(
    service_area_id: int,
    payload: ServiceAreaToggleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Enable or disable a district service area cleanly with fallback reason."""
    row = db.query(ServiceArea).filter(ServiceArea.id == service_area_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Service area not found")
    if current_user.organization_id and current_user.organization_id != row.organization_id:
        raise HTTPException(status_code=403, detail="Unauthorized across organizations")
    row.is_serviceable = payload.is_serviceable
    row.unavailable_reason = payload.unavailable_reason if not payload.is_serviceable else None
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "district": row.district,
        "is_serviceable": row.is_serviceable,
        "unavailable_reason": row.unavailable_reason,
    }


@router.post("/nearest", response_model=Dict[str, Any])
def find_nearest_serviceable_branch(
    payload: NearestBranchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Select the best feasible origin branch minimizing Agent -> Sender -> Branch road time."""
    org_id = payload.organization_id or scoped_org_id or current_user.organization_id
    if not org_id:
        from app.models.organization import Organization
        first_org = db.query(Organization).filter(Organization.is_active == True).order_by(Organization.id.asc()).first()
        if not first_org:
            raise HTTPException(status_code=404, detail="No active organization found")
        org_id = first_org.id

    res = ServiceAreaService.select_nearest_branch(
        db=db,
        organization_id=org_id,
        sender_lat=payload.sender_lat,
        sender_lng=payload.sender_lng,
        pincode=payload.pincode,
        district=payload.district,
        agent_lat=payload.agent_lat,
        agent_lng=payload.agent_lng,
        weight_kg=payload.weight_kg,
        enforce_operating_hours=payload.enforce_operating_hours,
    )
    return {
        "selected_branch": serialize_branch(db, res["selected_branch"]),
        "selected_branch_id": res["selected_branch_id"],
        "selected_branch_name": res["selected_branch_name"],
        "resolved_district": res["resolved_district"],
        "service_area_status": res["service_area_status"],
        "selection_reason": res["selection_reason"],
        "candidates": res["candidates"],
    }


@router.get("/nearest", response_model=Dict[str, Any])
def find_nearest_serviceable_branch_query(
    sender_lat: float = Query(..., ge=-90.0, le=90.0),
    sender_lng: float = Query(..., ge=-180.0, le=180.0),
    organization_id: Optional[int] = Query(None),
    pincode: Optional[str] = Query(None),
    district: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """GET variant of nearest serviceable branch lookup."""
    req = NearestBranchRequest(
        organization_id=organization_id,
        sender_lat=sender_lat,
        sender_lng=sender_lng,
        pincode=pincode,
        district=district,
    )
    return find_nearest_serviceable_branch(req, db=db, current_user=current_user, scoped_org_id=scoped_org_id)


@router.get("/{branch_id}", response_model=BranchResponse)
def get_branch(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieves specific branch or hub details by ID with tenant isolation."""
    branch = BranchService.get_branch_by_id(db, branch_id, current_user=current_user)
    return serialize_branch(db, branch)


@router.get("/{branch_id}/details", response_model=BranchDetailResponse)
def get_branch_details(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns Overview, Employees, Vehicles, Shipments, Connected Hub, and Active Transfers for a branch or hub."""
    return BranchService.get_branch_details(db, branch_id, current_user=current_user)


@router.put("/{branch_id}", response_model=BranchResponse)
@router.patch("/{branch_id}", response_model=BranchResponse)
def update_branch(
    branch_id: int,
    data: BranchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Updates branch or hub metadata and operating status within user's organization."""
    branch = BranchService.update_branch(db, branch_id, data, current_user=current_user)
    return serialize_branch(db, branch)


@router.patch("/{branch_id}/operations", response_model=BranchResponse)
def update_branch_operations(
    branch_id: int,
    data: BranchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Allows an assigned Branch Manager to update permitted local branch contact/operational fields."""
    branch = BranchService.update_branch(db, branch_id, data, current_user=current_user)
    return serialize_branch(db, branch)


@router.post("/{branch_id}/activate", response_model=BranchResponse)
def activate_branch(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Reactivates a deactivated branch or sorting hub."""
    branch = BranchService.activate_branch(db, branch_id, current_user=current_user)
    return serialize_branch(db, branch)


@router.post("/{branch_id}/deactivate")
def deactivate_branch(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Deactivates a branch or hub only when zero active shipments, assignments, manifests, or routes exist."""
    BranchService.delete_branch(db, branch_id, current_user=current_user)
    return {"message": "Branch deactivated successfully"}


@router.post("/{branch_id}/assign-hub", response_model=BranchResponse)
def assign_branch_to_hub(
    branch_id: int,
    req: AssignHubRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Assigns or detaches a local branch to an intra-company regional sorting hub."""
    branch = BranchService.assign_branch_to_hub(db, branch_id, req.parent_hub_id, current_user=current_user)
    return serialize_branch(db, branch)


@router.get("/{branch_id}/suggest-hub", response_model=List[HubSuggestionItem])
def suggest_optimal_hubs(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Recommends intra-company regional hubs ranked by road distance and configured handling capacity."""
    return BranchService.suggest_hubs_for_branch(db, branch_id, current_user=current_user)


@router.get("/{branch_id}/dashboard", response_model=BranchDashboardResponse)
def get_branch_dashboard(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns operational dashboard metrics for a branch."""
    return BranchService.get_branch_dashboard(db, branch_id, current_user=current_user)


@router.delete("/{branch_id}")
def delete_branch(
    branch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Soft deletes/deactivates a branch within user's organization."""
    BranchService.delete_branch(db, branch_id, current_user=current_user)
    return {"message": "Branch deactivated successfully"}
