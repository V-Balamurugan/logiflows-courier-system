"""Centralized multi-company paginated resource, cascading filter, users/access, and audit API endpoints."""
from __future__ import annotations

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import (
    get_current_active_user,
    require_branch_manager_or_higher,
    require_org_admin,
    require_staff,
    require_super_admin,
)
from app.models.enums import UserRole
from app.models.user import User
from app.services.centralized_service import CentralizedService

router = APIRouter(tags=["Centralized Platform & Governance"])


class CentralCompanyCreateRequest(BaseModel):
    cin: str = Field(..., min_length=10, max_length=32)
    company_name: str = Field(..., min_length=2, max_length=300)
    service_category: str = "Courier"
    registered_address: str = Field(..., min_length=5, max_length=500)
    pincode: str = Field(..., min_length=6, max_length=10)
    city: str = Field(..., min_length=2, max_length=100)
    district: str = Field(..., min_length=2, max_length=100)
    contact_email: str = Field(..., min_length=5, max_length=255)
    contact_phone: Optional[str] = None
    latitude: float = 13.0827
    longitude: float = 80.2707
    activate_org: bool = True


class CentralCompanyUpdateRequest(BaseModel):
    company_name: Optional[str] = None
    service_category: Optional[str] = None
    registered_address: Optional[str] = None
    pincode: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    verification_status: Optional[str] = None
    serviceable_districts: Optional[str] = None
    is_active: Optional[bool] = None


class UserInviteRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=255)
    role: UserRole = UserRole.DELIVERY_AGENT
    organization_id: Optional[int] = None
    branch_id: Optional[int] = None
    designation: Optional[str] = None
    phone: Optional[str] = None
    licensed_vehicle_types: Optional[str] = None


class UserAccessUpdateRequest(BaseModel):
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    organization_id: Optional[int] = None
    branch_id: Optional[int] = None


@router.get("/centralized/filter-options", response_model=Dict[str, Any])
def get_centralized_filter_options(
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Return role-scoped dependent Companies, all 38 TN Districts, Cities, Branches & Hubs."""
    return CentralizedService.get_filter_options(db, current_user, company_id=company_id, district=district, city=city)


@router.get("/centralized/companies", response_model=Dict[str, Any])
def list_centralized_companies(
    q: Optional[str] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    service_category: Optional[str] = Query(None),
    verification_status: Optional[str] = Query(None),
    onboarding_status: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    sort_by: str = Query("company_name"),
    sort_order: str = Query("asc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return CentralizedService.list_companies(
        db,
        current_user,
        q=q,
        district=district,
        city=city,
        service_category=service_category,
        verification_status=verification_status,
        onboarding_status=onboarding_status,
        is_active=is_active,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post("/centralized/companies", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_central_company(
    payload: CentralCompanyCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    return CentralizedService.create_central_company(
        db=db,
        actor=current_user,
        cin=payload.cin,
        company_name=payload.company_name,
        service_category=payload.service_category,
        registered_address=payload.registered_address,
        pincode=payload.pincode,
        city=payload.city,
        district=payload.district,
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
        latitude=payload.latitude,
        longitude=payload.longitude,
        activate_org=payload.activate_org,
    )


@router.patch("/centralized/companies/{company_id}", response_model=Dict[str, Any])
def update_central_company(
    company_id: int,
    payload: CentralCompanyUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    return CentralizedService.update_central_company(
        db, current_user, company_id, payload.model_dump(exclude_unset=True)
    )


@router.delete("/centralized/companies/{company_id}", response_model=Dict[str, Any])
def delete_central_company(
    company_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    return CentralizedService.delete_central_company(db, current_user, company_id)


@router.get("/centralized/organizations", response_model=Dict[str, Any])
def list_centralized_organizations(
    search: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    return CentralizedService.list_organizations_paginated(
        db, current_user, search=search, is_active=is_active, page=page, page_size=page_size
    )


@router.get("/centralized/customers", response_model=Dict[str, Any])
def list_centralized_customers(
    company_id: Optional[int] = Query(None),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return CentralizedService.list_customers_paginated(
        db,
        current_user,
        company_id=company_id,
        is_active=is_active,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/centralized/branches", response_model=Dict[str, Any])
def list_centralized_branches(
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    hub_id: Optional[int] = Query(None),
    operating_status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    sort_by: str = Query("branch_name"),
    sort_order: str = Query("asc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return CentralizedService.list_branches_paginated(
        db,
        current_user,
        is_hub=False,
        company_id=company_id,
        district=district,
        city=city,
        hub_id=hub_id,
        operating_status=operating_status,
        search=search,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/centralized/hubs", response_model=Dict[str, Any])
def list_centralized_hubs(
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    hub_type: Optional[str] = Query(None),
    operating_status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    sort_by: str = Query("branch_name"),
    sort_order: str = Query("asc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return CentralizedService.list_branches_paginated(
        db,
        current_user,
        is_hub=True,
        company_id=company_id,
        district=district,
        city=city,
        hub_type=hub_type,
        operating_status=operating_status,
        search=search,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/centralized/employees", response_model=Dict[str, Any])
def list_centralized_employees(
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    branch_id: Optional[int] = Query(None),
    hub_id: Optional[int] = Query(None),
    role: Optional[str] = Query(None),
    designation: Optional[str] = Query(None),
    availability: Optional[str] = Query(None),
    account_status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    sort_by: str = Query("full_name"),
    sort_order: str = Query("asc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return CentralizedService.list_employees_paginated(
        db,
        current_user,
        company_id=company_id,
        district=district,
        city=city,
        branch_id=branch_id,
        hub_id=hub_id,
        role=role,
        designation=designation,
        availability=availability,
        account_status=account_status,
        search=search,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/centralized/vehicles", response_model=Dict[str, Any])
def list_centralized_vehicles(
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    branch_id: Optional[int] = Query(None),
    hub_id: Optional[int] = Query(None),
    vehicle_type: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    sort_by: str = Query("vehicle_number"),
    sort_order: str = Query("asc"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return CentralizedService.list_vehicles_paginated(
        db,
        current_user,
        company_id=company_id,
        district=district,
        city=city,
        branch_id=branch_id,
        hub_id=hub_id,
        vehicle_type=vehicle_type,
        status_filter=status_filter,
        search=search,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/centralized/shipments", response_model=Dict[str, Any])
def list_centralized_shipments(
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    branch_id: Optional[int] = Query(None),
    status_filter: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return CentralizedService.list_shipments_paginated(
        db,
        current_user,
        company_id=company_id,
        district=district,
        city=city,
        branch_id=branch_id,
        status_filter=status_filter,
        priority=priority,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/users", response_model=Dict[str, Any])
def list_users_access(
    company_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    role: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    email_verified: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    return CentralizedService.list_users_access(
        db,
        current_user,
        company_id=company_id,
        branch_id=branch_id,
        role=role,
        is_active=is_active,
        email_verified=email_verified,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.post("/users/invite", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def invite_user_account(
    payload: UserInviteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return CentralizedService.invite_user_account(
        db=db,
        actor=current_user,
        email=payload.email,
        full_name=payload.full_name,
        role=payload.role,
        organization_id=payload.organization_id,
        branch_id=payload.branch_id,
        designation=payload.designation,
        phone=payload.phone,
        licensed_vehicle_types=payload.licensed_vehicle_types,
    )


@router.patch("/users/{user_id}/access", response_model=Dict[str, Any])
def update_user_access(
    user_id: int,
    payload: UserAccessUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    return CentralizedService.update_user_access(
        db=db,
        actor=current_user,
        target_user_id=user_id,
        role=payload.role,
        is_active=payload.is_active,
        organization_id=payload.organization_id,
        branch_id=payload.branch_id,
    )


@router.post("/users/{user_id}/revoke-sessions", response_model=Dict[str, Any])
def revoke_user_sessions(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    return CentralizedService.revoke_user_sessions(db, current_user, user_id)


@router.post("/users/{user_id}/reset-password", response_model=Dict[str, Any])
def initiate_user_password_reset(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return CentralizedService.initiate_password_reset(db, current_user, user_id)


@router.get("/audit-logs", response_model=Dict[str, Any])
def list_audit_logs(
    company_id: Optional[int] = Query(None),
    action: Optional[str] = Query(None),
    resource_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    return CentralizedService.list_audit_logs(
        db,
        current_user,
        company_id=company_id,
        action=action,
        resource_type=resource_type,
        search=search,
        page=page,
        page_size=page_size,
    )
