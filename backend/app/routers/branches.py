from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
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
from app.models.user import User
from app.services.branch_service import BranchService, serialize_branch
from app.dependencies.auth_deps import require_org_admin, get_current_user, resolve_scoped_org_id

router = APIRouter(prefix="/branches", tags=["Branches"])


@router.get("", response_model=List[BranchResponse])
def list_branches(
    search: Optional[str] = Query(None, description="Search by name, code or city"),
    city: Optional[str] = Query(None, description="Filter by city"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    is_hub: Optional[bool] = Query(None, description="Filter to regional hubs only or local branches only"),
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
    )
    return [serialize_branch(db, b) for b in rows]


@router.get("/hubs", response_model=List[BranchResponse])
def list_branch_hubs(
    search: Optional[str] = Query(None, description="Search hubs by name, code, or city"),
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
    )
    return [serialize_branch(db, h) for h in rows]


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
def update_branch(
    branch_id: int,
    data: BranchUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Updates branch or hub metadata and operating status within user's organization."""
    branch = BranchService.update_branch(db, branch_id, data, current_user=current_user)
    return serialize_branch(db, branch)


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
