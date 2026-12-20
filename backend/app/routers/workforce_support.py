"""FastAPI router for Support Tickets, Customer Feedback, SLA Policies & Breaches,
Workforce Shifts & Leaves, Vehicle Maintenance & Breakdowns, Offline Sync, and Control Tower.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import get_current_user, resolve_scoped_org_id
from app.models.user import User
from app.services.workforce_support_service import (
    ControlTowerService,
    FleetMaintenanceService,
    OfflineSyncService,
    SLAManagementService,
    SupportAndFeedbackService,
    WorkforceService,
)

router = APIRouter(tags=["Workforce, Fleet, SLA & Support"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class TicketCreateRequest(BaseModel):
    category: str = Field("GENERAL", max_length=48)
    priority: str = Field("MEDIUM", pattern="^(LOW|MEDIUM|HIGH|URGENT)$")
    subject: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=5, max_length=2000)
    tracking_number: Optional[str] = None
    organization_id: Optional[int] = None


class TicketMessageRequest(BaseModel):
    message_body: str = Field(..., min_length=1, max_length=2000)
    is_internal_note: bool = False
    attachment_url: Optional[str] = None


class TicketStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(OPEN|IN_PROGRESS|ESCALATED|RESOLVED|CLOSED|REOPENED)$")
    assigned_to_id: Optional[int] = None
    resolution_summary: Optional[str] = None


class FeedbackCreateRequest(BaseModel):
    tracking_number: str
    delivery_rating: int = Field(..., ge=1, le=5)
    service_rating: int = Field(..., ge=1, le=5)
    comments: Optional[str] = Field(None, max_length=1000)


class FeedbackModerateRequest(BaseModel):
    moderation_status: str = Field(..., pattern="^(PUBLISHED|FLAGGED|HIDDEN)$")
    moderation_notes: Optional[str] = Field(None, max_length=500)


class SLAPolicyUpsertRequest(BaseModel):
    organization_id: Optional[int] = None
    service_type: str = Field("STANDARD", pattern="^(STANDARD|EXPRESS|SAME_DAY|OVERNIGHT)$")
    pickup_hours: int = Field(6, ge=1, le=72)
    origin_processing_hours: int = Field(4, ge=1, le=72)
    sorting_hours: int = Field(4, ge=1, le=72)
    linehaul_hours: int = Field(18, ge=1, le=120)
    dest_processing_hours: int = Field(4, ge=1, le=72)
    delivery_hours: int = Field(8, ge=1, le=72)
    return_hours: int = Field(48, ge=1, le=240)
    support_response_hours: int = Field(4, ge=1, le=72)


class SLAResolveRequest(BaseModel):
    resolution_notes: str = Field(..., min_length=3, max_length=1000)


class ShiftCreateRequest(BaseModel):
    employee_id: int
    shift_date: date
    shift_name: str = Field("DAY_SHIFT", max_length=64)
    start_time: str = Field("08:00:00", max_length=16)
    end_time: str = Field("20:00:00", max_length=16)


class LeaveRequestCreate(BaseModel):
    leave_type: str = Field("CASUAL", pattern="^(CASUAL|SICK|EMERGENCY|ANNUAL)$")
    start_date: date
    end_date: date
    reason: str = Field(..., min_length=3, max_length=1000)
    employee_id: Optional[int] = None


class LeaveReviewRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVE|REJECT)$")
    review_notes: Optional[str] = Field(None, max_length=500)


class MaintenanceCreateRequest(BaseModel):
    vehicle_id: int
    maintenance_type: str = Field("ROUTINE_SERVICE", max_length=48)
    scheduled_date: date
    status: str = Field("SCHEDULED", pattern="^(SCHEDULED|IN_PROGRESS|COMPLETED|CANCELLED)$")
    odometer_km: Optional[float] = Field(None, ge=0)
    cost_inr: Decimal = Field(Decimal("0.00"), ge=0)
    vendor_name: Optional[str] = None
    notes: Optional[str] = None


class MaintenanceStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(SCHEDULED|IN_PROGRESS|COMPLETED|CANCELLED)$")
    notes: Optional[str] = None


class BreakdownReportCreate(BaseModel):
    vehicle_id: int
    description: str = Field(..., min_length=5, max_length=1000)
    severity: str = Field("HIGH", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    location_text: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    manifest_id: Optional[int] = None


class ReplacementVehicleRequest(BaseModel):
    replacement_vehicle_id: int


class OfflineSyncBatchRequest(BaseModel):
    events: List[Dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Support & Feedback
# ---------------------------------------------------------------------------


@router.post("/support/tickets", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_support_ticket(
    payload: TicketCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SupportAndFeedbackService.create_ticket(db, current_user, **payload.model_dump())


@router.get("/support/tickets", response_model=List[Dict[str, Any]])
def list_support_tickets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return SupportAndFeedbackService.list_tickets(db, current_user, scoped_org_id=scoped_org_id)


@router.get("/support/tickets/{ticket_code}", response_model=Dict[str, Any])
def get_support_ticket(
    ticket_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SupportAndFeedbackService.get_ticket(db, current_user, ticket_code)


@router.post("/support/tickets/{ticket_code}/messages", response_model=Dict[str, Any])
def add_support_ticket_message(
    ticket_code: str,
    payload: TicketMessageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SupportAndFeedbackService.add_message(db, current_user, ticket_code, **payload.model_dump())


@router.post("/support/tickets/{ticket_code}/status", response_model=Dict[str, Any])
def update_support_ticket_status(
    ticket_code: str,
    payload: TicketStatusRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SupportAndFeedbackService.update_status(
        db,
        current_user,
        ticket_code,
        status_value=payload.status,
        assigned_to_id=payload.assigned_to_id,
        resolution_summary=payload.resolution_summary,
    )


@router.post("/feedback", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def submit_customer_feedback(
    payload: FeedbackCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SupportAndFeedbackService.submit_feedback(db, current_user, **payload.model_dump())


@router.get("/feedback", response_model=List[Dict[str, Any]])
def list_customer_feedback(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return SupportAndFeedbackService.list_feedback(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/feedback/{feedback_id}/moderate", response_model=Dict[str, Any])
def moderate_customer_feedback(
    feedback_id: int,
    payload: FeedbackModerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SupportAndFeedbackService.moderate_feedback(db, current_user, feedback_id, **payload.model_dump())


# ---------------------------------------------------------------------------
# SLA Policies & Monitoring
# ---------------------------------------------------------------------------


@router.get("/sla/policies", response_model=List[Dict[str, Any]])
def list_sla_policies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return SLAManagementService.list_policies(db, current_user, scoped_org_id=scoped_org_id)


@router.put("/sla/policies", response_model=Dict[str, Any])
def upsert_sla_policy(
    payload: SLAPolicyUpsertRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SLAManagementService.upsert_policy(db, current_user, **payload.model_dump())


@router.post("/sla/evaluate", response_model=Dict[str, Any])
def evaluate_sla_breaches(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return SLAManagementService.evaluate_breaches(db, current_user, scoped_org_id=scoped_org_id)


@router.get("/sla/violations", response_model=List[Dict[str, Any]])
def list_sla_violations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return SLAManagementService.list_violations(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/sla/violations/{violation_id}/resolve", response_model=Dict[str, Any])
def resolve_sla_violation(
    violation_id: int,
    payload: SLAResolveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return SLAManagementService.resolve_violation(db, current_user, violation_id, payload.resolution_notes)


@router.get("/sla/performance", response_model=Dict[str, Any])
def get_sla_performance(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return SLAManagementService.get_performance_metrics(db, current_user, scoped_org_id=scoped_org_id)


# ---------------------------------------------------------------------------
# Workforce Shifts & Leaves
# ---------------------------------------------------------------------------


@router.get("/workforce/shifts", response_model=List[Dict[str, Any]])
def list_workforce_shifts(
    employee_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return WorkforceService.list_shifts(db, current_user, employee_id=employee_id, scoped_org_id=scoped_org_id)


@router.post("/workforce/shifts", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_workforce_shift(
    payload: ShiftCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WorkforceService.create_shift(db, current_user, **payload.model_dump())


@router.get("/workforce/leaves", response_model=List[Dict[str, Any]])
def list_workforce_leaves(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return WorkforceService.list_leaves(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/workforce/leaves", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def request_workforce_leave(
    payload: LeaveRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WorkforceService.request_leave(db, current_user, **payload.model_dump())


@router.post("/workforce/leaves/{leave_id}/review", response_model=Dict[str, Any])
def review_workforce_leave(
    leave_id: int,
    payload: LeaveReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WorkforceService.review_leave(db, current_user, leave_id, **payload.model_dump())


# ---------------------------------------------------------------------------
# Fleet Maintenance & Breakdowns
# ---------------------------------------------------------------------------


@router.get("/fleet/maintenance", response_model=List[Dict[str, Any]])
def list_vehicle_maintenance(
    vehicle_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return FleetMaintenanceService.list_maintenance(db, current_user, vehicle_id=vehicle_id, scoped_org_id=scoped_org_id)


@router.post("/fleet/maintenance", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def schedule_vehicle_maintenance(
    payload: MaintenanceCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    data = payload.model_dump()
    st_val = data.pop("status")
    return FleetMaintenanceService.schedule_maintenance(db, current_user, status_value=st_val, **data)


@router.post("/fleet/maintenance/{record_id}/status", response_model=Dict[str, Any])
def update_vehicle_maintenance_status(
    record_id: int,
    payload: MaintenanceStatusRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return FleetMaintenanceService.update_maintenance_status(db, current_user, record_id, payload.status, payload.notes)


@router.get("/fleet/breakdowns", response_model=List[Dict[str, Any]])
def list_vehicle_breakdowns(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return FleetMaintenanceService.list_breakdowns(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/fleet/breakdowns", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def report_vehicle_breakdown(
    payload: BreakdownReportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return FleetMaintenanceService.report_breakdown(db, current_user, **payload.model_dump())


@router.post("/fleet/breakdowns/{breakdown_id}/replace-vehicle", response_model=Dict[str, Any])
def assign_breakdown_replacement_vehicle(
    breakdown_id: int,
    payload: ReplacementVehicleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return FleetMaintenanceService.assign_replacement_vehicle(db, current_user, breakdown_id, payload.replacement_vehicle_id)


# ---------------------------------------------------------------------------
# Offline Agent Sync & Control Tower
# ---------------------------------------------------------------------------


@router.post("/agent-ops/offline-sync", response_model=Dict[str, Any])
def sync_offline_agent_events(
    payload: OfflineSyncBatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return OfflineSyncService.sync_batch(db, current_user, payload.events)


@router.get("/agent-ops/offline-sync/history", response_model=List[Dict[str, Any]])
def list_offline_sync_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return OfflineSyncService.list_history(db, current_user)


@router.get("/control-tower/summary", response_model=Dict[str, Any])
def get_control_tower_summary(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return ControlTowerService.get_summary(db, current_user, branch_id=branch_id, scoped_org_id=scoped_org_id)
