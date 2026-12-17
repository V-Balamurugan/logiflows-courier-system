from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.user import (
    EmployeeCreate,
    EmployeeUpdate,
    UserResponse,
    EmployeeWorkloadResponse,
    EmployeeInviteResponse,
    AcceptInviteRequest,
    EmployeeDashboardResponse
)
from app.models.user import User
from app.models.enums import UserRole
from app.services.employee_service import EmployeeService
from app.dependencies.auth_deps import (
    require_branch_manager_or_higher,
    require_org_admin,
    get_current_user,
    resolve_scoped_org_id,
)

router = APIRouter(prefix="/employees", tags=["Employees"])


@router.get("", response_model=List[UserResponse])
def list_employees(
    branch_id: Optional[int] = Query(None),
    role: Optional[UserRole] = Query(None),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    designation: Optional[str] = Query(None),
    availability_status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Lists employees within the current user's operational company and branch scope."""
    return EmployeeService.list_employees(
        db,
        current_user,
        branch_id=branch_id,
        role=role,
        is_active=is_active,
        search=search,
        designation=designation,
        availability_status=availability_status,
        scoped_org_id=scoped_org_id,
    )


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_employee(
    data: EmployeeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Creates a new employee (enforcing privilege ceiling and organization scope)."""
    return EmployeeService.create_employee(db, current_user, data, scoped_org_id=scoped_org_id)


@router.post("/accept-invite")
def accept_invite(
    req: AcceptInviteRequest,
    db: Session = Depends(get_db)
):
    """Public endpoint: securely sets employee password using a one-time invitation token."""
    return EmployeeService.accept_employee_invite(db, req)


@router.get("/{employee_id}", response_model=UserResponse)
def get_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher)
):
    """Retrieves specific employee profile."""
    return EmployeeService.get_employee(db, current_user, employee_id)


@router.put("/{employee_id}", response_model=UserResponse)
@router.patch("/{employee_id}", response_model=UserResponse)
def update_employee(
    employee_id: int,
    data: EmployeeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher)
):
    """Updates employee profile or role (enforcing privilege ceiling)."""
    return EmployeeService.update_employee(db, current_user, employee_id, data)


@router.post("/{employee_id}/deactivate", response_model=UserResponse)
def deactivate_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Deactivates an employee and immediately revokes active JWT sessions."""
    return EmployeeService.set_employee_active(db, current_user, employee_id, False)


@router.post("/{employee_id}/activate", response_model=UserResponse)
def activate_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Reactivates a suspended employee account."""
    return EmployeeService.set_employee_active(db, current_user, employee_id, True)


@router.delete("/{employee_id}", response_model=Dict[str, Any])
def delete_employee(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Deletes an unused employee account or returns 409 Conflict to preserve operational history."""
    return EmployeeService.delete_employee(db, current_user, employee_id)


@router.post("/{employee_id}/invite", response_model=EmployeeInviteResponse)
def create_employee_invite(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher)
):
    """Generates a one-time secure cryptographic invite link for an employee."""
    return EmployeeService.create_employee_invite(db, current_user, employee_id)


@router.get("/{employee_id}/workload", response_model=EmployeeWorkloadResponse)
def get_employee_workload(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher)
):
    """Retrieves delivery assignments and workload counters for an employee (tenant-scoped)."""
    return EmployeeService.get_employee_workload(db, current_user, employee_id)


@router.get("/{employee_id}/dashboard", response_model=EmployeeDashboardResponse)
def get_employee_dashboard(
    employee_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher)
):
    """Retrieves operational delivery dashboard metrics for an employee."""
    return EmployeeService.get_employee_dashboard(db, current_user, employee_id)
