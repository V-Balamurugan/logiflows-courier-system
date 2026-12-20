import csv
from datetime import date
import io
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.analytics import DashboardStatsResponse
from app.models.user import User
from app.models.parcel import Parcel
from app.models.enums import ParcelStatus, UserRole
from app.services.analytics.bi_analytics_service import BIAnalyticsService
from app.services.analytics.export_service import ExportService
from app.services.analytics.recommendation_service import RecommendationService
from app.services.analytics_service import AnalyticsService
from app.dependencies.auth_deps import (
    get_current_active_user,
    get_current_user,
    require_staff,
    resolve_scoped_org_id,
)

router = APIRouter(prefix="/analytics", tags=["Analytics & Reports"])


@router.get("/dashboard", response_model=DashboardStatsResponse)
def get_dashboard_metrics(
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Returns role-specific KPI summary cards, company resource counts, and branch analytics."""
    return AnalyticsService.get_dashboard_stats(
        db,
        current_user,
        scoped_org_id=scoped_org_id,
        branch_id=branch_id,
    )


@router.get("/export/csv")
def export_parcels_csv(
    status: Optional[ParcelStatus] = Query(None),
    branch_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """Generates and downloads a CSV export of parcel records (tenant-scoped)."""
    query = db.query(Parcel)

    if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id:
        org_branch_ids = [b.id for b in current_user.organization.branches] if current_user.organization else []
        query = query.filter(
            (Parcel.origin_branch_id.in_(org_branch_ids)) |
            (Parcel.dest_branch_id.in_(org_branch_ids))
        )
    elif current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
        query = query.filter(
            (Parcel.origin_branch_id == current_user.branch_id) |
            (Parcel.dest_branch_id == current_user.branch_id)
        )

    if status:
        query = query.filter(Parcel.delivery_status == status)
    if branch_id:
        query = query.filter((Parcel.origin_branch_id == branch_id) | (Parcel.dest_branch_id == branch_id))

    parcels = query.order_by(Parcel.created_at.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Tracking Number",
        "Booking Date",
        "Status",
        "Service Type",
        "Sender Name",
        "Sender City",
        "Receiver Name",
        "Receiver City",
        "Weight (kg)",
        "Total Charge (INR)",
        "Payment Status"
    ])

    for p in parcels:
        row = [
            p.tracking_number,
            p.booking_date.strftime("%Y-%m-%d %H:%M"),
            p.delivery_status.value,
            p.service_type.value,
            p.sender_name,
            p.sender_city,
            p.receiver_name,
            p.receiver_city,
            p.weight_kg,
            p.total_charge,
            p.payment_status.value
        ]
        # Neutralize CSV formula injection (=, +, -, @, \t, \r) by prepending single quote
        sanitized_row = [
            f"'{cell}" if isinstance(cell, str) and cell and cell[0] in ("=", "+", "-", "@", "\t", "\r") else cell
            for cell in row
        ]
        writer.writerow(sanitized_row)

    output.seek(0)
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=logiflows_parcels_export.csv"
        }
    )


# ---------------------------------------------------------------------------
# Phase 19: Intelligent Business Analytics, Decision Support & Secure Exports
# ---------------------------------------------------------------------------


class ThresholdPolicyUpdateRequest(BaseModel):
    organization_id: Optional[int] = None
    district_code: Optional[str] = "VIRUDHUNAGAR"
    pickup_wait_threshold_min: Optional[int] = Field(None, ge=5, le=1440)
    branch_dwell_threshold_min: Optional[int] = Field(None, ge=15, le=4320)
    delay_risk_threshold: Optional[float] = Field(None, ge=0.05, le=0.99)
    vehicle_utilization_low_pct: Optional[float] = Field(None, ge=1.0, le=95.0)
    gps_stale_seconds: Optional[int] = Field(None, ge=30, le=7200)
    worker_failure_rate_pct: Optional[float] = Field(None, ge=0.5, le=100.0)
    cod_reconciliation_hours: Optional[int] = Field(None, ge=1, le=720)
    cooldown_minutes: Optional[int] = Field(None, ge=1, le=1440)


class RecommendationActionRequest(BaseModel):
    action: str = Field(..., pattern="^(ACKNOWLEDGE|RESOLVE|DISMISS)$")
    notes: Optional[str] = Field(None, max_length=1000)


class AnalyticsExportRequest(BaseModel):
    report_type: str = Field(
        "OVERVIEW",
        pattern="^(OVERVIEW|SHIPMENTS|BRANCHES|COMPANIES|AGENTS|DISPATCH|FLEET_ROUTES|FINANCE)$",
    )
    export_format: str = Field("CSV", pattern="^(CSV|PDF|EXCEL|XLSX)$")
    company_id: Optional[int] = None
    branch_id: Optional[int] = None
    district: Optional[str] = None
    locality: Optional[str] = None
    parcel_status: Optional[str] = None
    service_type: Optional[str] = None
    preset: Optional[str] = "last_30d"
    start_date: Optional[date] = None
    end_date: Optional[date] = None


def _common_filters(
    company_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    locality: Optional[str] = Query(None),
    parcel_status: Optional[str] = Query(None),
    service_type: Optional[str] = Query(None),
    preset: Optional[str] = Query("last_30d"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    bypass_cache: bool = Query(False),
) -> Dict[str, Any]:
    return {
        "company_id": company_id,
        "branch_id": branch_id,
        "district": district,
        "locality": locality,
        "parcel_status": parcel_status,
        "service_type": service_type,
        "preset": preset,
        "start_date": start_date,
        "end_date": end_date,
        "bypass_cache": bypass_cache,
    }


@router.get("/kpis", response_model=Dict[str, Any])
def list_kpi_registry(current_user: User = Depends(get_current_active_user)):
    """Authoritative metric definitions, formulas, units, denominators & caveats."""
    return BIAnalyticsService.get_kpi_definitions_catalog()


@router.get("/overview", response_model=Dict[str, Any])
def get_bi_overview(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_overview(db, current_user, **filters)


@router.get("/shipments", response_model=Dict[str, Any])
def get_bi_shipments(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_shipment_and_sla_analytics(db, current_user, **filters)


@router.get("/branches", response_model=Dict[str, Any])
def get_bi_branches(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_branch_analytics(db, current_user, **filters)


@router.get("/companies", response_model=Dict[str, Any])
def get_bi_companies(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_company_analytics(db, current_user, **filters)


@router.get("/agents", response_model=Dict[str, Any])
def get_bi_agents(
    employee_id: Optional[int] = Query(None),
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_agent_analytics(db, current_user, employee_id=employee_id, **filters)


@router.get("/dispatch", response_model=Dict[str, Any])
def get_bi_dispatch(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_dispatch_analytics(db, current_user, **filters)


@router.get("/fleet", response_model=Dict[str, Any])
def get_bi_fleet(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_fleet_and_route_analytics(db, current_user, **filters)


@router.get("/routes", response_model=Dict[str, Any])
def get_bi_routes(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_fleet_and_route_analytics(db, current_user, **filters)


@router.get("/geospatial", response_model=Dict[str, Any])
def get_bi_geospatial(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return BIAnalyticsService.get_geospatial_analytics(db, current_user, **filters)


@router.get("/finance", response_model=Dict[str, Any])
def get_bi_finance(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    filters.pop("bypass_cache", None)
    return BIAnalyticsService.get_financial_analytics(db, current_user, **filters)


@router.get("/ml", response_model=Dict[str, Any])
def get_bi_ml(
    filters: Dict[str, Any] = Depends(_common_filters),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    filters.pop("bypass_cache", None)
    return BIAnalyticsService.get_ml_analytics(db, current_user, **filters)


@router.get("/thresholds", response_model=Dict[str, Any])
def get_analytics_thresholds(
    company_id: Optional[int] = Query(None),
    district_code: Optional[str] = Query("VIRUDHUNAGAR"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    eff_org = company_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
    pol = RecommendationService.get_effective_thresholds(db, eff_org, district_code)
    return {
        "organization_id": pol.organization_id,
        "district_code": pol.district_code,
        "pickup_wait_threshold_min": pol.pickup_wait_threshold_min,
        "branch_dwell_threshold_min": pol.branch_dwell_threshold_min,
        "delay_risk_threshold": pol.delay_risk_threshold,
        "vehicle_utilization_low_pct": pol.vehicle_utilization_low_pct,
        "gps_stale_seconds": pol.gps_stale_seconds,
        "worker_failure_rate_pct": pol.worker_failure_rate_pct,
        "cod_reconciliation_hours": pol.cod_reconciliation_hours,
        "cooldown_minutes": pol.cooldown_minutes,
    }


@router.put("/thresholds", response_model=Dict[str, Any])
def update_analytics_thresholds(
    payload: ThresholdPolicyUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    updates = payload.model_dump(exclude={"organization_id", "district_code"}, exclude_none=True)
    pol = RecommendationService.update_threshold_policy(
        db,
        current_user,
        organization_id=payload.organization_id,
        district_code=payload.district_code,
        updates=updates,
    )
    return {
        "id": pol.id,
        "organization_id": pol.organization_id,
        "district_code": pol.district_code,
        "pickup_wait_threshold_min": pol.pickup_wait_threshold_min,
        "branch_dwell_threshold_min": pol.branch_dwell_threshold_min,
        "delay_risk_threshold": pol.delay_risk_threshold,
        "vehicle_utilization_low_pct": pol.vehicle_utilization_low_pct,
        "gps_stale_seconds": pol.gps_stale_seconds,
        "worker_failure_rate_pct": pol.worker_failure_rate_pct,
        "cod_reconciliation_hours": pol.cod_reconciliation_hours,
        "cooldown_minutes": pol.cooldown_minutes,
    }


@router.get("/recommendations", response_model=Dict[str, Any])
def get_operational_recommendations(
    company_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    refresh: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return RecommendationService.evaluate_and_list(
        db,
        current_user,
        company_id=company_id,
        branch_id=branch_id,
        status_filter=status_filter,
        refresh=refresh,
    )


@router.post("/recommendations/{rec_id}/action", response_model=Dict[str, Any])
def action_operational_recommendation(
    rec_id: int,
    payload: RecommendationActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    return RecommendationService.transition_recommendation(
        db, current_user, rec_id=rec_id, action=payload.action, notes=payload.notes
    )


@router.post("/exports", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_analytics_export(
    payload: AnalyticsExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    filters = payload.model_dump(exclude={"report_type", "export_format"})
    return ExportService.create_export_job(
        db,
        current_user,
        report_type=payload.report_type,
        export_format=payload.export_format,
        filters=filters,
    )


@router.get("/exports", response_model=Dict[str, Any])
def list_analytics_exports(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return {"exports": ExportService.list_exports(db, current_user)}


@router.get("/exports/{export_id}")
def download_analytics_export(
    export_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    raw, content_type, file_name = ExportService.download_export(db, current_user, export_id)
    return Response(
        content=raw,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "no-store",
        },
    )

