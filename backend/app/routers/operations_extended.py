"""FastAPI router for Phase 20 extended operations:
Warehouse Inventory & Reconciliation, NDR & Rescheduling, Reverse Logistics Returns,
Lost/Damaged Incidents & Claims, and Weight Discrepancies.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.dependencies.auth_deps import get_current_user, resolve_scoped_org_id
from app.database.session import get_db
from app.models.user import User
from app.services.operations_extended_service import (
    IncidentManagementService,
    NDRAndRescheduleService,
    ReverseLogisticsService,
    WarehouseService,
    WeightDiscrepancyService,
)

router = APIRouter(tags=["Extended Operations"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class WarehouseLocationCreate(BaseModel):
    branch_id: int
    zone_code: str = Field(..., min_length=2, max_length=32)
    rack_code: str = Field(..., min_length=1, max_length=32)
    bin_code: str = Field(..., min_length=1, max_length=32)
    capacity_parcels: int = Field(50, ge=1, le=5000)
    notes: Optional[str] = Field(None, max_length=255)


class InventoryReconcileRequest(BaseModel):
    branch_id: int
    scanned_tracking_numbers: List[str] = Field(default_factory=list)
    notes: Optional[str] = Field(None, max_length=1000)


class NDRActionRequest(BaseModel):
    action: str = Field(..., pattern="^(SCHEDULE_REATTEMPT|CORRECT_ADDRESS|REASSIGN_AGENT|HOLD_PARCEL|INITIATE_RTO)$")
    notes: Optional[str] = Field(None, max_length=1000)
    corrected_address: Optional[str] = Field(None, max_length=500)
    reassign_agent_id: Optional[int] = None
    requested_date: Optional[date] = None
    time_window: str = Field("AFTERNOON_12_16", max_length=32)


class RescheduleCreateRequest(BaseModel):
    tracking_number: str
    request_type: str = Field("DELIVERY", pattern="^(PICKUP|DELIVERY)$")
    requested_date: date
    time_window: str = Field("MORNING_09_12", pattern="^(MORNING_09_12|AFTERNOON_12_16|EVENING_16_20)$")
    reason: str = Field(..., min_length=3, max_length=500)
    updated_address: Optional[str] = Field(None, max_length=500)


class RescheduleReviewRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVE|REJECT)$")
    review_notes: Optional[str] = Field(None, max_length=500)


class ReturnCreateRequest(BaseModel):
    tracking_number: str
    return_type: str = Field("CUSTOMER_RETURN", pattern="^(CUSTOMER_RETURN|RTO_FAILED_DELIVERY|OPERATIONAL_EXCEPTION)$")
    reason_code: str = Field(..., min_length=2, max_length=64)
    reason_notes: Optional[str] = Field(None, max_length=1000)


class ReturnActionRequest(BaseModel):
    action: str = Field(
        ...,
        pattern="^(APPROVE|REJECT|ASSIGN_PICKUP|MARK_IN_TRANSIT|RECEIVE_ORIGIN|COMPLETE_HANDOVER)$",
    )
    assigned_agent_id: Optional[int] = None
    notes: Optional[str] = Field(None, max_length=1000)
    issue_refund: bool = False


class IncidentCreateRequest(BaseModel):
    tracking_number: str
    category: str = Field(..., min_length=3, max_length=48)
    severity: str = Field("HIGH", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    description: str = Field(..., min_length=5, max_length=2000)
    evidence_urls: List[str] = Field(default_factory=list)


class IncidentInvestigateRequest(BaseModel):
    investigator_id: Optional[int] = None
    status: str = Field("UNDER_INVESTIGATION", pattern="^(REPORTED|UNDER_INVESTIGATION|ACTION_REQUIRED|RESOLVED|CLOSED)$")
    investigation_notes: Optional[str] = Field(None, max_length=2000)
    liability_party: Optional[str] = Field(None, max_length=64)
    approve_liability: bool = False
    resolution_summary: Optional[str] = Field(None, max_length=2000)


class IncidentClaimCreateRequest(BaseModel):
    claimed_amount_inr: Decimal = Field(..., gt=0, le=500000)
    justification: str = Field(..., min_length=5, max_length=1500)


class ClaimAdjudicateRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVE|REJECT)$")
    approved_amount_inr: Decimal = Field(Decimal("0.00"), ge=0, le=500000)
    review_notes: Optional[str] = Field(None, max_length=1000)


class WeightDiscrepancyCreateRequest(BaseModel):
    tracking_number: str
    measured_weight_kg: float = Field(..., gt=0, le=500)
    evidence_notes: Optional[str] = Field(None, max_length=1000)


class WeightDisputeRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)


class WeightReviewRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVE|WAIVE|SETTLE)$")


# ---------------------------------------------------------------------------
# Warehouse Endpoints
# ---------------------------------------------------------------------------


@router.get("/warehouse/locations", response_model=List[Dict[str, Any]])
def list_warehouse_locations(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return WarehouseService.list_locations(db, current_user, branch_id=branch_id, scoped_org_id=scoped_org_id)


@router.post("/warehouse/locations", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_warehouse_location(
    payload: WarehouseLocationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WarehouseService.create_location(db, current_user, **payload.model_dump())


@router.get("/warehouse/dashboard", response_model=Dict[str, Any])
def get_warehouse_dashboard(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return WarehouseService.get_dashboard(db, current_user, branch_id=branch_id, scoped_org_id=scoped_org_id)


@router.post("/warehouse/reconcile", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def reconcile_warehouse_inventory(
    payload: InventoryReconcileRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WarehouseService.reconcile_inventory(
        db,
        current_user,
        branch_id=payload.branch_id,
        scanned_tracking_numbers=payload.scanned_tracking_numbers,
        notes=payload.notes,
    )


@router.get("/warehouse/reconciliations", response_model=List[Dict[str, Any]])
def list_warehouse_reconciliations(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return WarehouseService.list_reconciliations(db, current_user, branch_id=branch_id, scoped_org_id=scoped_org_id)


# ---------------------------------------------------------------------------
# NDR & Rescheduling Endpoints
# ---------------------------------------------------------------------------


@router.get("/ndr/queue", response_model=Dict[str, Any])
def get_ndr_queue(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return NDRAndRescheduleService.get_ndr_queue(db, current_user, branch_id=branch_id, scoped_org_id=scoped_org_id)


@router.post("/ndr/parcels/{tracking_or_id}/action", response_model=Dict[str, Any])
def execute_ndr_action(
    tracking_or_id: str,
    payload: NDRActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NDRAndRescheduleService.handle_ndr_action(db, current_user, tracking_or_id, **payload.model_dump())


@router.post("/reschedule", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_reschedule(
    payload: RescheduleCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NDRAndRescheduleService.create_reschedule_request(
        db,
        current_user,
        tracking_or_id=payload.tracking_number,
        request_type=payload.request_type,
        requested_date=payload.requested_date,
        time_window=payload.time_window,
        reason=payload.reason,
        updated_address=payload.updated_address,
    )


@router.get("/reschedule", response_model=List[Dict[str, Any]])
def list_reschedules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return NDRAndRescheduleService.list_reschedule_requests(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/reschedule/{req_id}/review", response_model=Dict[str, Any])
def review_reschedule(
    req_id: int,
    payload: RescheduleReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return NDRAndRescheduleService.review_reschedule_request(
        db, current_user, req_id, decision=payload.decision, review_notes=payload.review_notes
    )


# ---------------------------------------------------------------------------
# Returns & Reverse Logistics Endpoints
# ---------------------------------------------------------------------------


@router.post("/returns", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_return(
    payload: ReturnCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ReverseLogisticsService.create_return_request(
        db,
        current_user,
        tracking_or_id=payload.tracking_number,
        return_type=payload.return_type,
        reason_code=payload.reason_code,
        reason_notes=payload.reason_notes,
    )


@router.get("/returns", response_model=List[Dict[str, Any]])
def list_returns(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return ReverseLogisticsService.list_returns(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/returns/{return_code}/action", response_model=Dict[str, Any])
def action_return(
    return_code: str,
    payload: ReturnActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return ReverseLogisticsService.action_return(
        db,
        current_user,
        return_code,
        action=payload.action,
        assigned_agent_id=payload.assigned_agent_id,
        notes=payload.notes,
        issue_refund=payload.issue_refund,
    )


# ---------------------------------------------------------------------------
# Incidents & Compensation Claims Endpoints
# ---------------------------------------------------------------------------


@router.post("/incidents", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def report_incident(
    payload: IncidentCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return IncidentManagementService.report_incident(
        db,
        current_user,
        tracking_or_id=payload.tracking_number,
        category=payload.category,
        severity=payload.severity,
        description=payload.description,
        evidence_urls=payload.evidence_urls,
    )


@router.get("/incidents", response_model=List[Dict[str, Any]])
def list_incidents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return IncidentManagementService.list_incidents(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/incidents/{incident_code}/investigate", response_model=Dict[str, Any])
def investigate_incident(
    incident_code: str,
    payload: IncidentInvestigateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return IncidentManagementService.investigate_incident(
        db,
        current_user,
        incident_code,
        investigator_id=payload.investigator_id,
        status_value=payload.status,
        investigation_notes=payload.investigation_notes,
        liability_party=payload.liability_party,
        approve_liability=payload.approve_liability,
        resolution_summary=payload.resolution_summary,
    )


@router.post("/incidents/{incident_code}/claims", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def submit_incident_claim(
    incident_code: str,
    payload: IncidentClaimCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return IncidentManagementService.submit_claim(
        db,
        current_user,
        incident_code,
        claimed_amount_inr=payload.claimed_amount_inr,
        justification=payload.justification,
    )


@router.post("/incidents/claims/{claim_code}/adjudicate", response_model=Dict[str, Any])
def adjudicate_incident_claim(
    claim_code: str,
    payload: ClaimAdjudicateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return IncidentManagementService.adjudicate_claim(
        db,
        current_user,
        claim_code,
        decision=payload.decision,
        approved_amount_inr=payload.approved_amount_inr,
        review_notes=payload.review_notes,
    )


# ---------------------------------------------------------------------------
# Weight Discrepancy Endpoints
# ---------------------------------------------------------------------------


@router.post("/weight-discrepancies", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def record_weight_discrepancy(
    payload: WeightDiscrepancyCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WeightDiscrepancyService.record_discrepancy(
        db,
        current_user,
        tracking_or_id=payload.tracking_number,
        measured_weight_kg=payload.measured_weight_kg,
        evidence_notes=payload.evidence_notes,
    )


@router.get("/weight-discrepancies", response_model=List[Dict[str, Any]])
def list_weight_discrepancies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    return WeightDiscrepancyService.list_discrepancies(db, current_user, scoped_org_id=scoped_org_id)


@router.post("/weight-discrepancies/{disc_id}/dispute", response_model=Dict[str, Any])
def dispute_weight_discrepancy(
    disc_id: int,
    payload: WeightDisputeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WeightDiscrepancyService.dispute_discrepancy(db, current_user, disc_id, payload.reason)


@router.post("/weight-discrepancies/{disc_id}/review", response_model=Dict[str, Any])
def review_weight_discrepancy(
    disc_id: int,
    payload: WeightReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return WeightDiscrepancyService.review_discrepancy(db, current_user, disc_id, payload.decision)
