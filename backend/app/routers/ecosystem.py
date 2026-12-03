"""Centralized platform onboarding, partner agreements, inter-company transfers, billing, AI, notifications & integrations API."""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import (
    get_current_active_user,
    require_branch_manager_or_higher,
    require_org_admin,
    require_staff,
    require_super_admin,
    resolve_scoped_org_id,
)
from app.models.ecosystem import (
    AIModelRegistry,
    CompanyPricingRule,
    ExternalIntegration,
    IntegrationSyncLog,
    InterCompanyTransfer,
    Invoice,
    PartnerSettlement,
)
from app.models.enums import ServiceType, UserRole
from app.models.notification import NotificationRecord
from app.models.parcel import Parcel
from app.models.user import User
from app.services.billing_ai_integration_service import (
    AILogisticsService,
    BillingService,
    ExternalIntegrationService,
)
from app.services.ecosystem_service import EcosystemService

router = APIRouter(tags=["Centralized Multi-Company Ecosystem"])


class OnboardCompanyRequest(BaseModel):
    cin: str = Field(..., min_length=10, max_length=32)
    representative_name: str = Field(..., min_length=2, max_length=150)
    admin_email: str = Field(..., min_length=5, max_length=255)
    admin_full_name: str = Field(..., min_length=2, max_length=150)
    admin_password: str = Field(..., min_length=8, max_length=128)
    serviceable_districts: List[str] = Field(default_factory=list)
    supported_service_types: List[str] = Field(default_factory=lambda: ["STANDARD", "EXPRESS"])
    activate_immediately: bool = False


class OnboardingStatusUpdateRequest(BaseModel):
    onboarding_status: str
    representative_verified: Optional[bool] = None


class PartnerAgreementRequest(BaseModel):
    source_org_id: Optional[int] = None
    partner_org_id: int
    permitted_services: str = "STANDARD,EXPRESS"
    permitted_districts: str = "ALL"
    allow_hub_sharing: bool = True
    allow_vehicle_sharing: bool = False
    allow_last_mile_transfer: bool = True
    commission_pct: float = Field(15.0, ge=0.0, le=50.0)
    settlement_terms: str = "NET_15_DEMO"
    auto_activate: bool = False


class PartnerAgreementRespondRequest(BaseModel):
    action: str  # APPROVE | REJECT | SUSPEND
    reason: Optional[str] = None


class CompanyRecommendationRequest(BaseModel):
    sender_city: str = Field(..., min_length=2)
    receiver_city: str = Field(..., min_length=2)
    weight_kg: float = Field(2.0, gt=0.0)
    length_cm: float = Field(20.0, gt=0.0)
    width_cm: float = Field(15.0, gt=0.0)
    height_cm: float = Field(10.0, gt=0.0)
    service_type: ServiceType = ServiceType.EXPRESS
    preference: str = "FASTEST"
    include_demo: bool = True


class InitiateTransferRequest(BaseModel):
    parcel_id: int
    partner_org_id: int
    to_branch_id: int
    transfer_fee_inr: float = Field(120.0, ge=0.0)
    notes: Optional[str] = None


class TransferActionRequest(BaseModel):
    action: str  # ACCEPT | DISPATCH | RECEIVE_HANDOVER
    vehicle_id: Optional[int] = None
    driver_id: Optional[int] = None


class PricingRuleUpsertRequest(BaseModel):
    organization_id: Optional[int] = None
    service_type: str = "EXPRESS"
    base_charge_inr: float = Field(60.0, ge=0.0)
    per_kg_rate_inr: float = Field(35.0, ge=0.0)
    per_km_rate_inr: float = Field(1.5, ge=0.0)
    pickup_fee_inr: float = Field(15.0, ge=0.0)
    handling_fee_inr: float = Field(10.0, ge=0.0)
    return_fee_inr: float = Field(35.0, ge=0.0)
    tax_rate_pct: float = Field(18.0, ge=0.0, le=30.0)
    estimated_sla_days: int = Field(2, ge=1, le=30)


class SettlementActionRequest(BaseModel):
    action: str  # APPROVE | SETTLE


class IntegrationCreateRequest(BaseModel):
    organization_id: Optional[int] = None
    provider_name: str = Field(..., min_length=2, max_length=100)
    base_url: str = Field(..., min_length=8, max_length=500)
    sync_direction: str = "BIDIRECTIONAL"


class IntegrationSyncShipmentRequest(BaseModel):
    external_reference: str
    idempotency_key: str
    sender_name: str
    sender_phone: str
    sender_address: str
    sender_city: str
    sender_pincode: str
    receiver_name: str
    receiver_phone: str
    receiver_address: str
    receiver_city: str
    receiver_pincode: str
    weight_kg: float = Field(1.0, gt=0.0)


@router.get("/platform/overview", response_model=Dict[str, Any])
def get_platform_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Aggregate platform admin metrics separating directory listings from active operational organizations."""
    return EcosystemService.get_platform_overview(db)


@router.post("/platform/onboarding", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def onboard_company_from_directory(
    payload: OnboardCompanyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Onboard a directory-listed Tamil Nadu company into a verified operational partner."""
    return EcosystemService.onboard_directory_company(
        db=db,
        actor=current_user,
        cin=payload.cin,
        representative_name=payload.representative_name,
        admin_email=payload.admin_email,
        admin_full_name=payload.admin_full_name,
        admin_password=payload.admin_password,
        serviceable_districts=payload.serviceable_districts,
        supported_service_types=payload.supported_service_types,
        activate_immediately=payload.activate_immediately,
    )


@router.patch("/platform/onboarding/{org_id}/status", response_model=Dict[str, Any])
def update_company_onboarding_status(
    org_id: int,
    payload: OnboardingStatusUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Advance or suspend an organization onboarding lifecycle."""
    org = EcosystemService.update_onboarding_status(
        db=db,
        actor=current_user,
        org_id=org_id,
        new_status=payload.onboarding_status,
        representative_verified=payload.representative_verified,
    )
    return {
        "id": org.id,
        "name": org.name,
        "onboarding_status": org.onboarding_status,
        "representative_verified": org.representative_verified,
        "is_active": org.is_active,
    }


@router.get("/partners", response_model=Dict[str, Any])
def list_partners(
    org_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List tenant-authorized inter-company partnership agreements."""
    rows = EcosystemService.list_partner_agreements(db, current_user, org_id=org_id or scoped_org_id)
    return {"count": len(rows), "agreements": rows}


@router.post("/partners/agreements", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_partner_agreement(
    payload: PartnerAgreementRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Create a collaboration agreement request between two independent organizations."""
    src_id = payload.source_org_id or scoped_org_id or current_user.organization_id
    if not src_id:
        raise HTTPException(status_code=400, detail="Source organization ID required")
    ag = EcosystemService.create_partner_agreement(
        db=db,
        actor=current_user,
        source_org_id=src_id,
        partner_org_id=payload.partner_org_id,
        permitted_services=payload.permitted_services,
        permitted_districts=payload.permitted_districts,
        allow_hub_sharing=payload.allow_hub_sharing,
        allow_vehicle_sharing=payload.allow_vehicle_sharing,
        allow_last_mile_transfer=payload.allow_last_mile_transfer,
        commission_pct=payload.commission_pct,
        settlement_terms=payload.settlement_terms,
        auto_activate=payload.auto_activate,
    )
    return {"id": ag.id, "status": ag.status, "source_org_id": ag.source_org_id, "partner_org_id": ag.partner_org_id}


@router.post("/partners/agreements/{agreement_id}/respond", response_model=Dict[str, Any])
def respond_partner_agreement(
    agreement_id: int,
    payload: PartnerAgreementRespondRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Approve, reject, or suspend a partnership agreement."""
    ag = EcosystemService.respond_partner_agreement(db, current_user, agreement_id, payload.action, payload.reason)
    return {"id": ag.id, "status": ag.status}


@router.post("/bookings/recommendations", response_model=Dict[str, Any])
def get_multi_company_recommendations(
    payload: CompanyRecommendationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Recommend active courier partners serving sender -> receiver with transparent tariffs and coverage reasons."""
    return EcosystemService.recommend_courier_companies(
        db=db,
        sender_city=payload.sender_city,
        receiver_city=payload.receiver_city,
        weight_kg=payload.weight_kg,
        length_cm=payload.length_cm,
        width_cm=payload.width_cm,
        height_cm=payload.height_cm,
        service_type=payload.service_type,
        preference=payload.preference,
        include_demo=payload.include_demo,
    )


@router.get("/transfers", response_model=Dict[str, Any])
def list_inter_company_transfers(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List authorized inter-company transfers visible to the calling organization."""
    q = db.query(InterCompanyTransfer)
    if current_user.role != UserRole.SUPER_ADMIN:
        org_id = current_user.organization_id
        q = q.filter(or_(InterCompanyTransfer.source_org_id == org_id, InterCompanyTransfer.partner_org_id == org_id))
    elif scoped_org_id is not None:
        q = q.filter(
            or_(InterCompanyTransfer.source_org_id == scoped_org_id, InterCompanyTransfer.partner_org_id == scoped_org_id)
        )
    rows = q.order_by(InterCompanyTransfer.created_at.desc()).all()
    items = []
    for r in rows:
        p = db.query(Parcel).filter(Parcel.id == r.parcel_id).first()
        items.append(
            {
                "id": r.id,
                "transfer_code": r.transfer_code,
                "parcel_id": r.parcel_id,
                "tracking_number": p.tracking_number if p else None,
                "source_org_id": r.source_org_id,
                "partner_org_id": r.partner_org_id,
                "to_branch_id": r.to_branch_id,
                "status": r.status,
                "transfer_fee_inr": r.transfer_fee_inr,
                "handover_qr_verified": r.handover_qr_verified,
                "is_demo": r.is_demo,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
    return {"count": len(items), "transfers": items}


@router.post("/transfers", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def initiate_inter_company_transfer(
    payload: InitiateTransferRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Initiate an inter-company parcel transfer backed by an ACTIVE PartnerAgreement."""
    tr = EcosystemService.initiate_inter_company_transfer(
        db=db,
        actor=current_user,
        parcel_id=payload.parcel_id,
        partner_org_id=payload.partner_org_id,
        to_branch_id=payload.to_branch_id,
        transfer_fee_inr=payload.transfer_fee_inr,
        notes=payload.notes,
    )
    return {
        "id": tr.id,
        "transfer_code": tr.transfer_code,
        "status": tr.status,
        "parcel_id": tr.parcel_id,
        "partner_org_id": tr.partner_org_id,
    }


@router.post("/transfers/{transfer_id}/action", response_model=Dict[str, Any])
def advance_inter_company_transfer(
    transfer_id: int,
    payload: TransferActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Accept, dispatch, or complete QR handover of an inter-company transfer."""
    return EcosystemService.accept_and_handover_transfer(
        db=db,
        actor=current_user,
        transfer_id=transfer_id,
        action=payload.action,
        vehicle_id=payload.vehicle_id,
        driver_id=payload.driver_id,
    )


@router.post("/billing/pricing-rules", response_model=Dict[str, Any])
def upsert_company_pricing_rule(
    payload: PricingRuleUpsertRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Configure company-specific tariff rules in INR."""
    org_id = payload.organization_id or scoped_org_id or current_user.organization_id
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization ID required")
    r = BillingService.upsert_pricing_rule(
        db,
        current_user,
        org_id,
        payload.service_type,
        payload.base_charge_inr,
        payload.per_kg_rate_inr,
        payload.per_km_rate_inr,
        payload.pickup_fee_inr,
        payload.handling_fee_inr,
        payload.return_fee_inr,
        payload.tax_rate_pct,
        payload.estimated_sla_days,
    )
    return {"id": r.id, "organization_id": r.organization_id, "service_type": r.service_type, "base_charge_inr": r.base_charge_inr}


@router.get("/billing/invoices", response_model=Dict[str, Any])
def list_invoices(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List invoices scoped to current customer or organization."""
    q = db.query(Invoice)
    if current_user.role == UserRole.CUSTOMER:
        q = q.filter(Invoice.customer_id == current_user.id)
    elif current_user.role != UserRole.SUPER_ADMIN:
        q = q.filter(Invoice.organization_id == current_user.organization_id)
    elif scoped_org_id is not None:
        q = q.filter(Invoice.organization_id == scoped_org_id)
    rows = q.order_by(Invoice.issued_at.desc()).limit(100).all()
    return {
        "count": len(rows),
        "invoices": [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "parcel_id": inv.parcel_id,
                "organization_id": inv.organization_id,
                "subtotal_inr": inv.subtotal_inr,
                "tax_inr": inv.tax_inr,
                "total_inr": inv.total_inr,
                "status": inv.status,
                "issued_at": inv.issued_at.isoformat() if inv.issued_at else None,
            }
            for inv in rows
        ],
    }


@router.post("/billing/invoices/{parcel_id}", response_model=Dict[str, Any])
def generate_parcel_invoice(
    parcel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Idempotently generate a GST invoice for a parcel."""
    inv = BillingService.generate_invoice_for_parcel(db, current_user, parcel_id)
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "total_inr": inv.total_inr,
        "status": inv.status,
    }


@router.get("/billing/settlements", response_model=Dict[str, Any])
def list_partner_settlements(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List tenant-isolated partner settlement ledger rows."""
    q = db.query(PartnerSettlement)
    if current_user.role != UserRole.SUPER_ADMIN:
        oid = current_user.organization_id
        q = q.filter(or_(PartnerSettlement.source_org_id == oid, PartnerSettlement.partner_org_id == oid))
    elif scoped_org_id is not None:
        q = q.filter(or_(PartnerSettlement.source_org_id == scoped_org_id, PartnerSettlement.partner_org_id == scoped_org_id))
    rows = q.order_by(PartnerSettlement.created_at.desc()).limit(100).all()
    return {
        "count": len(rows),
        "settlements": [
            {
                "id": s.id,
                "settlement_ref": s.settlement_ref,
                "transfer_id": s.transfer_id,
                "source_org_id": s.source_org_id,
                "partner_org_id": s.partner_org_id,
                "gross_amount_inr": s.gross_amount_inr,
                "commission_inr": s.commission_inr,
                "net_payable_inr": s.net_payable_inr,
                "status": s.status,
                "is_demo": s.is_demo,
            }
            for s in rows
        ],
    }


@router.post("/billing/settlements/{settlement_id}/action", response_model=Dict[str, Any])
def respond_partner_settlement(
    settlement_id: int,
    payload: SettlementActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Approve or settle a partner settlement ledger item (duplicate-protected)."""
    s = BillingService.approve_or_settle(db, current_user, settlement_id, payload.action)
    return {"id": s.id, "settlement_ref": s.settlement_ref, "status": s.status}


@router.get("/ai/models", response_model=Dict[str, Any])
def list_ai_models(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """List registered AI/predictive model versions with provenance & MAE metrics."""
    rows = db.query(AIModelRegistry).order_by(AIModelRegistry.trained_at.desc()).all()
    return {
        "count": len(rows),
        "models": [
            {
                "id": m.id,
                "model_key": m.model_key,
                "version": m.version,
                "algorithm_name": m.algorithm_name,
                "training_records_count": m.training_records_count,
                "mae_metric": m.mae_metric,
                "is_synthetic_data": m.is_synthetic_data,
                "is_active": m.is_active,
                "trained_at": m.trained_at.isoformat() if m.trained_at else None,
            }
            for m in rows
        ],
    }


@router.post("/ai/models/train", response_model=Dict[str, Any])
def train_ai_eta_model(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Train and version ETA predictive model strictly from available operational DB records."""
    return AILogisticsService.train_eta_model(db, current_user)


@router.post("/ai/models/{model_id}/activate", response_model=Dict[str, Any])
def activate_ai_model(
    model_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Activate or roll back an AI model registry version."""
    m = AILogisticsService.activate_version(db, current_user, model_id)
    return {"id": m.id, "version": m.version, "is_active": m.is_active}


@router.get("/ai/shipments/{tracking_or_id}/insights", response_model=Dict[str, Any])
def get_shipment_ai_insights(
    tracking_or_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Compute ETA and delay risk insights for a shipment."""
    return AILogisticsService.analyze_shipment_risk(db, tracking_or_id)


@router.get("/ai/utilization", response_model=Dict[str, Any])
def get_ai_utilization(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Live vehicle fleet utilization and delivery success rate analytics."""
    org_id = scoped_org_id or current_user.organization_id
    return AILogisticsService.get_utilization_summary(db, org_id)


@router.get("/notifications", response_model=Dict[str, Any])
def list_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List operational notifications scoped to organization."""
    org_id = scoped_org_id or current_user.organization_id
    q = db.query(NotificationRecord)
    if org_id:
        q = q.filter(NotificationRecord.organization_id == org_id)
    rows = q.order_by(NotificationRecord.created_at.desc()).limit(50).all()
    return {
        "count": len(rows),
        "notifications": [
            {
                "id": n.id,
                "channel": n.channel.value,
                "template_id": n.template_id,
                "message_body": n.message_body,
                "status": n.status.value,
                "provider": n.provider.value,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in rows
        ],
    }


@router.get("/integrations", response_model=Dict[str, Any])
def list_external_integrations(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List registered external courier software integrations for the company."""
    org_id = scoped_org_id or current_user.organization_id
    q = db.query(ExternalIntegration)
    if current_user.role != UserRole.SUPER_ADMIN:
        q = q.filter(ExternalIntegration.organization_id == org_id)
    elif org_id:
        q = q.filter(ExternalIntegration.organization_id == org_id)
    rows = q.order_by(ExternalIntegration.created_at.desc()).all()
    return {
        "count": len(rows),
        "integrations": [
            {
                "id": i.id,
                "organization_id": i.organization_id,
                "provider_name": i.provider_name,
                "base_url": i.base_url,
                "sync_direction": i.sync_direction,
                "is_active": i.is_active,
                "last_synced_at": i.last_synced_at.isoformat() if i.last_synced_at else None,
            }
            for i in rows
        ],
    }


@router.post("/integrations", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def create_external_integration(
    payload: IntegrationCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Register an authorized external courier platform REST adapter."""
    org_id = payload.organization_id or scoped_org_id or current_user.organization_id
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization ID required")
    return ExternalIntegrationService.register_integration(
        db, current_user, org_id, payload.provider_name, payload.base_url, payload.sync_direction
    )


@router.post("/integrations/{integration_id}/sync-shipment", response_model=Dict[str, Any])
def sync_external_shipment(
    integration_id: int,
    payload: IntegrationSyncShipmentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Idempotently ingest a shipment from an authorized partner courier software system."""
    return ExternalIntegrationService.sync_external_shipment(
        db,
        current_user,
        integration_id,
        payload.external_reference,
        payload.idempotency_key,
        payload.sender_name,
        payload.sender_phone,
        payload.sender_address,
        payload.sender_city,
        payload.sender_pincode,
        payload.receiver_name,
        payload.receiver_phone,
        payload.receiver_address,
        payload.receiver_city,
        payload.receiver_pincode,
        payload.weight_kg,
    )
