from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.vehicle import (
    AssignDriverRequest,
    VehicleCreate,
    VehicleMaintenanceRequest,
    VehicleResponse,
    VehicleUpdate,
)
from app.models.user import User
from app.models.enums import VehicleStatus
from app.services.vehicle_service import VehicleService, serialize_vehicle
from app.dependencies.auth_deps import require_branch_manager_or_higher, require_staff, resolve_scoped_org_id

router = APIRouter(prefix="/vehicles", tags=["Vehicles"])


@router.get("", response_model=List[VehicleResponse])
def list_vehicles(
    branch_id: Optional[int] = Query(None),
    status: Optional[VehicleStatus] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Lists vehicles in the fleet scoped to the active company context."""
    rows = VehicleService.list_vehicles(
        db,
        current_user,
        branch_id=branch_id,
        status=status,
        scoped_org_id=scoped_org_id,
    )
    return [serialize_vehicle(db, v) for v in rows]


@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
def create_vehicle(
    data: VehicleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Registers a new fleet vehicle."""
    v = VehicleService.create_vehicle(db, current_user, data, scoped_org_id=scoped_org_id)
    return serialize_vehicle(db, v)


@router.get("/{vehicle_id}", response_model=VehicleResponse)
def get_vehicle(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Retrieves specific vehicle record with tenant isolation."""
    v = VehicleService.get_vehicle(db, vehicle_id, current_user=current_user)
    return serialize_vehicle(db, v)


@router.put("/{vehicle_id}", response_model=VehicleResponse)
def update_vehicle(
    vehicle_id: int,
    data: VehicleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Updates vehicle status or maintenance state within tenant scope."""
    v = VehicleService.update_vehicle(db, vehicle_id, data, current_user=current_user)
    return serialize_vehicle(db, v)


@router.post("/{vehicle_id}/assign-driver", response_model=VehicleResponse)
def assign_driver_to_vehicle(
    vehicle_id: int,
    req: AssignDriverRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Assigns or unassigns an authorized intra-company driver, rejecting conflicts and unavailable assets."""
    v = VehicleService.assign_driver(db, vehicle_id, req.employee_id, current_user=current_user)
    return serialize_vehicle(db, v)


@router.patch("/{vehicle_id}/maintenance", response_model=VehicleResponse)
def set_vehicle_maintenance(
    vehicle_id: int,
    req: VehicleMaintenanceRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Places a vehicle into or removes it from maintenance (blocked if actively dispatched)."""
    v = VehicleService.set_maintenance_status(
        db, vehicle_id, req.is_in_maintenance, notes=req.notes, current_user=current_user
    )
    return serialize_vehicle(db, v)
