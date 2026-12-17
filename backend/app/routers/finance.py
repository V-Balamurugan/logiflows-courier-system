"""Phase 18 Financial Management API router: tariffs, quotations, payments, webhooks, COD, invoices, refunds, ledger & settlements."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import (
    get_current_active_user,
    require_branch_manager_or_higher,
    require_org_admin,
    require_staff,
    require_verified_customer_or_staff,
    resolve_scoped_org_id,
)
from app.models.ecosystem import Invoice
from app.models.enums import UserRole
from app.models.finance import (
    CashCollection,
    CashRemittance,
    CODCollection,
    CompanySettlement,
    CreditNote,
    Expense,
    JournalEntry,
    Payment,
    PaymentProviderHealth,
    Quotation,
    ReconciliationRecord,
    Refund,
    TaxConfiguration,
)
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.finance import (
    CashCollectionRequest,
    CashRemittanceAcknowledgeRequest,
    CashRemittanceCreateRequest,
    CODCollectionRequest,
    ExpenseActionRequest,
    ExpenseCreateRequest,
    FinanceOverviewResponse,
    PaymentCreateOrderRequest,
    PaymentResponse,
    PaymentVerifyRequest,
    QuotationRequest,
    QuotationResponse,
    ReconciliationResolveRequest,
    ReconciliationRunRequest,
    RefundActionRequest,
    RefundRequestCreate,
    RefundResponse,
    SettlementActionRequest,
    SettlementPrepareRequest,
    TariffCreateRequest,
    TariffPolicyResponse,
    TaxConfigurationCreate,
    TaxConfigurationResponse,
)
from app.services.finance.cash_cod_service import CashAndCODService
from app.services.finance.expense_profitability_service import ExpenseAndProfitabilityService
from app.services.finance.finance_analytics_service import FinanceAnalyticsService
from app.services.finance.invoice_service import InvoiceService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.payment_gateway_service import PaymentGatewayService
from app.services.finance.pricing_engine import IntelligentPricingEngine
from app.services.finance.refund_service import RefundService
from app.services.finance.settlement_reconciliation_service import SettlementReconciliationService
from app.services.finance.tariff_service import TariffService

router = APIRouter(tags=["Phase 18 Billing & Financial Management"])


def _resolve_org_or_400(current_user: User, organization_id: Optional[int]) -> int:
    scoped = resolve_scoped_org_id(current_user, organization_id)
    if scoped is not None:
        return scoped
    if current_user.organization_id:
        return current_user.organization_id
    raise HTTPException(status_code=400, detail="organization_id is required for platform administrator operations.")


def _assert_invoice_access(inv: Invoice, current_user: User) -> None:
    if current_user.role == UserRole.SUPER_ADMIN:
        return
    if current_user.role == UserRole.CUSTOMER:
        if inv.customer_id != current_user.id:
            raise HTTPException(status_code=403, detail="Access denied to another customer's invoice.")
        return
    if current_user.organization_id and inv.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="Cross-organization invoice access denied.")


# ---------------------------------------------------------------------------
# 1. Tax Configuration & Company Tariffs
# ---------------------------------------------------------------------------


@router.get("/tax-configurations", response_model=List[TaxConfigurationResponse])
def list_tax_configurations(
    organization_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    scoped_org = resolve_scoped_org_id(current_user, organization_id)
    q = db.query(TaxConfiguration)
    if scoped_org is not None:
        q = q.filter(TaxConfiguration.organization_id == scoped_org)
    return q.order_by(TaxConfiguration.id.desc()).limit(100).all()


@router.post("/tax-configurations", response_model=TaxConfigurationResponse, status_code=status.HTTP_201_CREATED)
def upsert_tax_configuration(
    data: TaxConfigurationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    org_id = _resolve_org_or_400(current_user, data.organization_id)
    org = db.query(Organization).filter(Organization.id == org_id).first()
    return TariffService.upsert_tax_configuration(
        db, current_user, data, org_id=org_id, is_demo=bool(org and org.is_demo)
    )


@router.get("/tariffs", response_model=List[TariffPolicyResponse])
def list_tariffs(
    organization_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    scoped = resolve_scoped_org_id(current_user, organization_id) if current_user.role != UserRole.CUSTOMER else organization_id
    return TariffService.list_tariffs(db, org_id=scoped)


@router.post("/tariffs", response_model=TariffPolicyResponse, status_code=status.HTTP_201_CREATED)
def create_or_version_tariff(
    data: TariffCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    org_id = _resolve_org_or_400(current_user, data.organization_id)
    org = db.query(Organization).filter(Organization.id == org_id).first()
    policy, version = TariffService.create_or_version_tariff(
        db, current_user, data, org_id=org_id, is_demo=bool(org and org.is_demo)
    )
    return {
        "id": policy.id,
        "organization_id": policy.organization_id,
        "code": policy.code,
        "name": policy.name,
        "service_type": policy.service_type,
        "currency": policy.currency,
        "is_active": policy.is_active,
        "is_demo": policy.is_demo,
        "created_at": policy.created_at,
        "active_version": version,
    }


# ---------------------------------------------------------------------------
# 2. Persistent Dynamic Quotations
# ---------------------------------------------------------------------------


@router.post("/quotations/calculate", response_model=QuotationResponse, status_code=status.HTTP_201_CREATED)
def calculate_and_persist_quotation(
    data: QuotationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    org_id = data.organization_id
    if current_user.role not in {UserRole.CUSTOMER, UserRole.SUPER_ADMIN} and current_user.organization_id:
        org_id = resolve_scoped_org_id(current_user, data.organization_id)
    if org_id is None:
        first_org = db.query(Organization).filter(Organization.is_active == True).order_by(Organization.id.asc()).first()
        if not first_org:
            raise HTTPException(status_code=400, detail="No active courier organization available for quotation.")
        org_id = first_org.id
    return IntelligentPricingEngine.calculate_and_persist_quotation(db, current_user, data, org_id=org_id)


@router.get("/quotations", response_model=List[QuotationResponse])
def list_quotations(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    q = db.query(Quotation)
    if current_user.role == UserRole.CUSTOMER:
        q = q.filter(Quotation.customer_id == current_user.id)
    elif current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id:
        q = q.filter(Quotation.organization_id == current_user.organization_id)
    return q.order_by(Quotation.id.desc()).limit(limit).all()


@router.get("/quotations/{quotation_id}", response_model=QuotationResponse)
def get_quotation(
    quotation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    qt = db.query(Quotation).filter(Quotation.id == quotation_id).first()
    if not qt:
        raise HTTPException(status_code=404, detail="Quotation not found.")
    if current_user.role == UserRole.CUSTOMER and qt.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied to another customer's quotation.")
    if current_user.role not in {UserRole.CUSTOMER, UserRole.SUPER_ADMIN} and current_user.organization_id:
        if qt.organization_id != current_user.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization quotation access denied.")
    return qt


# ---------------------------------------------------------------------------
# 3. Payment Orders, Verification & Replay-Protected Webhooks
# ---------------------------------------------------------------------------


@router.post("/payments/orders", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def create_payment_order(
    data: PaymentCreateOrderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
):
    return PaymentGatewayService.create_payment_order(db, current_user, data)


@router.post("/payments/{payment_id}/verify", response_model=PaymentResponse)
def verify_payment(
    payment_id: int,
    data: PaymentVerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
):
    return PaymentGatewayService.verify_and_capture_payment(db, payment_id, current_user, data)


@router.get("/payments", response_model=List[PaymentResponse])
def list_payments(
    organization_id: Optional[int] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    q = db.query(Payment)
    if current_user.role == UserRole.CUSTOMER:
        q = q.filter(Payment.customer_id == current_user.id)
    else:
        scoped = resolve_scoped_org_id(current_user, organization_id)
        if scoped is not None:
            q = q.filter(Payment.organization_id == scoped)
    if status_filter:
        q = q.filter(Payment.status == status_filter.upper())
    return q.order_by(Payment.id.desc()).limit(limit).all()


@router.get("/payments/providers/health")
def get_payment_providers_health(
    db: Session = Depends(get_db),
    _: User = Depends(require_staff),
):
    rows = db.query(PaymentProviderHealth).all()
    return [
        {
            "provider": r.provider,
            "consecutive_failures": r.consecutive_failures,
            "circuit_open_until": r.circuit_open_until,
            "last_error": r.last_error,
            "last_success_at": r.last_success_at,
            "last_failure_at": r.last_failure_at,
        }
        for r in rows
    ]


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    pay = db.query(Payment).filter(Payment.id == payment_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payment record not found.")
    if current_user.role == UserRole.CUSTOMER and pay.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    if current_user.role not in {UserRole.CUSTOMER, UserRole.SUPER_ADMIN} and current_user.organization_id:
        if pay.organization_id != current_user.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization payment access denied.")
    return pay


@router.post("/payment-webhooks/{provider}")
async def handle_payment_webhook(
    provider: str,
    request: Request,
    x_razorpay_signature: Optional[str] = Header(default=None),
    x_logiflows_signature: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    sig = x_razorpay_signature or x_logiflows_signature
    evt, payment = PaymentGatewayService.process_webhook(db, provider, raw_body, sig)
    return {
        "event_id": evt.external_event_id,
        "provider": evt.provider,
        "processing_status": evt.processing_status,
        "payment_status": payment.status if payment else None,
    }


# ---------------------------------------------------------------------------
# 4. Cash Collections, Merchant COD & Two-Party Remittances
# ---------------------------------------------------------------------------


@router.post("/cod/cash-collections", status_code=status.HTTP_201_CREATED)
def record_cash_collection(
    data: CashCollectionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    rec = CashAndCODService.record_cash_collection(db, current_user, data)
    return {
        "id": rec.id,
        "collection_ref": rec.collection_ref,
        "parcel_id": rec.parcel_id,
        "receipt_number": rec.receipt_number,
        "collected_shipping_amount": str(rec.collected_shipping_amount),
        "status": rec.status,
        "collected_at": rec.collected_at,
    }


@router.post("/cod/collections", status_code=status.HTTP_201_CREATED)
def record_cod_collection(
    data: CODCollectionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    rec = CashAndCODService.record_cod_collection(db, current_user, data)
    return {
        "id": rec.id,
        "cod_ref": rec.cod_ref,
        "parcel_id": rec.parcel_id,
        "receipt_number": rec.receipt_number,
        "collected_merchant_cod_amount": str(rec.collected_merchant_cod_amount),
        "collected_shipping_amount": str(rec.collected_shipping_amount),
        "payment_mode": rec.payment_mode,
        "status": rec.status,
        "collected_at": rec.collected_at,
    }


@router.post("/cod/remittances", status_code=status.HTTP_201_CREATED)
def submit_cash_remittance(
    data: CashRemittanceCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    remit = CashAndCODService.submit_remittance(db, current_user, data)
    return {
        "id": remit.id,
        "remittance_ref": remit.remittance_ref,
        "branch_id": remit.branch_id,
        "declared_shipping_cash": str(remit.declared_shipping_cash),
        "declared_cod_cash": str(remit.declared_cod_cash),
        "declared_total": str(remit.declared_total),
        "status": remit.status,
    }


@router.post("/cod/remittances/{remittance_id}/acknowledge")
def acknowledge_cash_remittance(
    remittance_id: int,
    data: CashRemittanceAcknowledgeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    remit, rec = CashAndCODService.acknowledge_remittance(db, current_user, remittance_id, data)
    return {
        "id": remit.id,
        "remittance_ref": remit.remittance_ref,
        "status": remit.status,
        "verified_total": str(remit.verified_total),
        "variance_amount": str(remit.variance_amount),
        "reconciliation_ref": rec.reconciliation_ref if rec else None,
    }


@router.get("/cod/summary")
def get_cod_and_cash_summary(
    organization_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    scoped = resolve_scoped_org_id(current_user, organization_id)
    cod_q = db.query(CODCollection)
    cash_q = db.query(CashCollection)
    rem_q = db.query(CashRemittance)
    if scoped is not None:
        cod_q = cod_q.filter(CODCollection.organization_id == scoped)
        cash_q = cash_q.filter(CashCollection.organization_id == scoped)
        rem_q = rem_q.filter(CashRemittance.organization_id == scoped)
    if current_user.role == UserRole.DELIVERY_AGENT:
        cod_q = cod_q.filter(CODCollection.collected_by_id == current_user.id)
        cash_q = cash_q.filter(CashCollection.collected_by_id == current_user.id)
        rem_q = rem_q.filter(CashRemittance.agent_id == current_user.id)

    cod_rows = cod_q.order_by(CODCollection.id.desc()).limit(50).all()
    cash_rows = cash_q.order_by(CashCollection.id.desc()).limit(50).all()
    rem_rows = rem_q.order_by(CashRemittance.id.desc()).limit(50).all()
    return {
        "cod_collections": [
            {
                "id": c.id,
                "cod_ref": c.cod_ref,
                "parcel_id": c.parcel_id,
                "receipt_number": c.receipt_number,
                "collected_merchant_cod_amount": str(c.collected_merchant_cod_amount),
                "collected_shipping_amount": str(c.collected_shipping_amount),
                "payment_mode": c.payment_mode,
                "status": c.status,
                "remittance_id": c.remittance_id,
                "collected_at": c.collected_at,
            }
            for c in cod_rows
        ],
        "cash_collections": [
            {
                "id": c.id,
                "collection_ref": c.collection_ref,
                "parcel_id": c.parcel_id,
                "receipt_number": c.receipt_number,
                "collection_stage": c.collection_stage,
                "collected_shipping_amount": str(c.collected_shipping_amount),
                "status": c.status,
                "remittance_id": c.remittance_id,
                "collected_at": c.collected_at,
            }
            for c in cash_rows
        ],
        "remittances": [
            {
                "id": r.id,
                "remittance_ref": r.remittance_ref,
                "branch_id": r.branch_id,
                "agent_id": r.agent_id,
                "declared_total": str(r.declared_total),
                "verified_total": str(r.verified_total) if r.verified_total is not None else None,
                "variance_amount": str(r.variance_amount),
                "status": r.status,
                "submitted_at": r.submitted_at,
            }
            for r in rem_rows
        ],
    }


# ---------------------------------------------------------------------------
# 5. GST Invoices, Line Items, Credit Notes & PDF Export
# ---------------------------------------------------------------------------


@router.get("/invoices")
def list_finance_invoices(
    organization_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    q = db.query(Invoice)
    if current_user.role == UserRole.CUSTOMER:
        q = q.filter(Invoice.customer_id == current_user.id)
    else:
        scoped = resolve_scoped_org_id(current_user, organization_id)
        if scoped is not None:
            q = q.filter(Invoice.organization_id == scoped)
    rows = q.order_by(Invoice.id.desc()).limit(limit).all()
    return [
        {
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "invoice_type": inv.invoice_type,
            "accounting_period": inv.accounting_period,
            "organization_id": inv.organization_id,
            "parcel_id": inv.parcel_id,
            "currency": inv.currency,
            "subtotal_inr": inv.subtotal_inr,
            "cgst_amount": str(inv.cgst_amount),
            "sgst_amount": str(inv.sgst_amount),
            "igst_amount": str(inv.igst_amount),
            "tax_inr": inv.tax_inr,
            "total_inr": inv.total_inr,
            "cod_amount": str(inv.cod_amount),
            "payment_method": inv.payment_method,
            "payment_reference": inv.payment_reference,
            "status": inv.status,
            "issued_at": inv.issued_at,
            "paid_at": inv.paid_at,
        }
        for inv in rows
    ]


@router.post("/invoices/parcel/{parcel_id}", status_code=status.HTTP_201_CREATED)
def ensure_invoice_for_parcel_endpoint(
    parcel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found.")
    if current_user.role == UserRole.CUSTOMER and parcel.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    if current_user.role not in {UserRole.CUSTOMER, UserRole.SUPER_ADMIN} and current_user.organization_id:
        if parcel.booking_organization_id != current_user.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization invoice access denied.")

    inv = InvoiceService.ensure_invoice_for_parcel(
        db,
        parcel=parcel,
        paid=(parcel.payment_status.value == "PAID"),
    )
    db.commit()
    db.refresh(inv)
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "invoice_type": inv.invoice_type,
        "total_inr": inv.total_inr,
        "status": inv.status,
    }


@router.get("/invoices/{invoice_id}")
def get_invoice_detail(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    _assert_invoice_access(inv, current_user)
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "invoice_type": inv.invoice_type,
        "accounting_period": inv.accounting_period,
        "legal_entity_name": inv.legal_entity_name,
        "seller_gstin": inv.seller_gstin,
        "place_of_supply": inv.place_of_supply,
        "parcel_id": inv.parcel_id,
        "subtotal_inr": inv.subtotal_inr,
        "cgst_amount": str(inv.cgst_amount),
        "sgst_amount": str(inv.sgst_amount),
        "igst_amount": str(inv.igst_amount),
        "tax_inr": inv.tax_inr,
        "total_inr": inv.total_inr,
        "cod_amount": str(inv.cod_amount),
        "status": inv.status,
        "issued_at": inv.issued_at,
        "paid_at": inv.paid_at,
        "line_items": [
            {
                "item_code": li.item_code,
                "description": li.description,
                "hsn_sac_code": li.hsn_sac_code,
                "taxable_amount": str(li.taxable_amount),
                "cgst_amount": str(li.cgst_amount),
                "sgst_amount": str(li.sgst_amount),
                "igst_amount": str(li.igst_amount),
                "total_amount": str(li.total_amount),
            }
            for li in inv.line_items
        ],
        "credit_notes": [
            {
                "id": cn.id,
                "credit_note_number": cn.credit_note_number,
                "total_amount": str(cn.total_amount),
                "reason": cn.reason,
                "status": cn.status,
                "issued_at": cn.issued_at,
            }
            for cn in inv.credit_notes
        ],
    }


@router.get("/invoices/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    _assert_invoice_access(inv, current_user)
    parcel = db.query(Parcel).filter(Parcel.id == inv.parcel_id).first()
    pdf_bytes = InvoiceService.generate_invoice_pdf_bytes(db, inv, parcel)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{inv.invoice_number}.pdf"'},
    )


# ---------------------------------------------------------------------------
# 6. Refunds & Maker-Checker Workflow
# ---------------------------------------------------------------------------


@router.post("/refunds", response_model=RefundResponse, status_code=status.HTTP_201_CREATED)
def request_refund(
    data: RefundRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return RefundService.request_refund(db, current_user, data)


@router.post("/refunds/{refund_id}/action", response_model=RefundResponse)
def act_on_refund(
    refund_id: int,
    data: RefundActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return RefundService.process_refund_action(db, refund_id, current_user, data)


@router.get("/refunds", response_model=List[RefundResponse])
def list_refunds(
    organization_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    q = db.query(Refund)
    if current_user.role == UserRole.CUSTOMER:
        q = q.join(Parcel, Parcel.id == Refund.parcel_id).filter(Parcel.customer_id == current_user.id)
    else:
        scoped = resolve_scoped_org_id(current_user, organization_id)
        if scoped is not None:
            q = q.filter(Refund.organization_id == scoped)
    return q.order_by(Refund.id.desc()).limit(limit).all()


# ---------------------------------------------------------------------------
# 7. Expenses & Estimated Transport Cost Analytics
# ---------------------------------------------------------------------------


@router.post("/expenses", status_code=status.HTTP_201_CREATED)
def record_expense(
    data: ExpenseCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    org_id = _resolve_org_or_400(current_user, data.organization_id)
    exp = ExpenseAndProfitabilityService.record_expense(db, current_user, org_id, data)
    return {
        "id": exp.id,
        "expense_ref": exp.expense_ref,
        "category": exp.category,
        "total_amount": str(exp.total_amount),
        "status": exp.status,
        "incurred_at": exp.incurred_at,
    }


@router.post("/expenses/{expense_id}/action")
def act_on_expense(
    expense_id: int,
    data: ExpenseActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    exp = ExpenseAndProfitabilityService.act_on_expense(db, expense_id, current_user, data)
    return {"id": exp.id, "expense_ref": exp.expense_ref, "status": exp.status}


@router.get("/expenses")
def list_expenses(
    organization_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    scoped = resolve_scoped_org_id(current_user, organization_id)
    q = db.query(Expense)
    if scoped is not None:
        q = q.filter(Expense.organization_id == scoped)
    rows = q.order_by(Expense.id.desc()).limit(limit).all()
    return [
        {
            "id": e.id,
            "expense_ref": e.expense_ref,
            "category": e.category,
            "amount": str(e.amount),
            "tax_amount": str(e.tax_amount),
            "total_amount": str(e.total_amount),
            "description": e.description,
            "receipt_reference": e.receipt_reference,
            "status": e.status,
            "incurred_at": e.incurred_at,
        }
        for e in rows
    ]


@router.get("/finance/transport-cost-estimate")
def estimate_transport_cost(
    distance_km: Decimal = Query(..., gt=0, le=5000),
    vehicle_id: Optional[int] = None,
    manifest_id: Optional[int] = None,
    parcel_count: Optional[int] = Query(None, ge=1, le=500),
    organization_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    org_id = _resolve_org_or_400(current_user, organization_id)
    return ExpenseAndProfitabilityService.estimate_transport_cost(
        db,
        organization_id=org_id,
        distance_km=distance_km,
        vehicle_id=vehicle_id,
        manifest_id=manifest_id,
        parcel_count=parcel_count,
    )


# ---------------------------------------------------------------------------
# 8. Financial Overview, Ledger, Settlements & Reconciliation
# ---------------------------------------------------------------------------


@router.get("/finance/overview", response_model=FinanceOverviewResponse)
def get_finance_overview(
    organization_id: Optional[int] = None,
    bypass_cache: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    scoped = resolve_scoped_org_id(current_user, organization_id)
    return FinanceAnalyticsService.get_overview(db, organization_id=scoped, bypass_cache=bypass_cache)


@router.get("/finance/ledger/accounts")
def get_ledger_accounts(
    organization_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    scoped = resolve_scoped_org_id(current_user, organization_id)
    return LedgerService.get_account_balances(db, organization_id=scoped)


@router.get("/finance/ledger/entries")
def list_ledger_entries(
    organization_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    scoped = resolve_scoped_org_id(current_user, organization_id)
    q = db.query(JournalEntry)
    if scoped is not None:
        q = q.filter(JournalEntry.organization_id == scoped)
    entries = q.order_by(JournalEntry.id.desc()).limit(limit).all()
    return [
        {
            "id": e.id,
            "entry_number": e.entry_number,
            "reference_type": e.reference_type,
            "reference_id": e.reference_id,
            "parcel_id": e.parcel_id,
            "description": e.description,
            "entry_status": e.entry_status,
            "posted_at": e.posted_at,
            "lines": [
                {
                    "account_code": l.account.account_code if l.account else None,
                    "account_name": l.account.account_name if l.account else None,
                    "line_type": l.line_type,
                    "amount": str(l.amount),
                    "memo": l.memo,
                }
                for l in e.lines
            ],
        }
        for e in entries
    ]


@router.post("/finance/ledger/entries/{entry_id}/reverse")
def reverse_ledger_entry(
    entry_id: int,
    reason: str = Query(..., min_length=3, max_length=300),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    orig = db.query(JournalEntry).filter(JournalEntry.id == entry_id).first()
    if not orig:
        raise HTTPException(status_code=404, detail="Journal entry not found.")
    if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id and orig.organization_id != current_user.organization_id:
        raise HTTPException(status_code=403, detail="Cross-organization ledger reversal denied.")
    rev = LedgerService.reverse_journal_entry(db, entry_id=entry_id, reason=reason, actor=current_user)
    return {"id": rev.id, "entry_number": rev.entry_number, "reversed_entry_id": rev.reversed_entry_id}


@router.post("/settlements/prepare", status_code=status.HTTP_201_CREATED)
def prepare_company_settlement(
    data: SettlementPrepareRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    org_id = _resolve_org_or_400(current_user, data.organization_id)
    stl = SettlementReconciliationService.prepare_settlement(db, current_user, org_id, data)
    return {
        "id": stl.id,
        "settlement_number": stl.settlement_number,
        "organization_id": stl.organization_id,
        "gross_shipping_revenue": str(stl.gross_shipping_revenue),
        "platform_commission": str(stl.platform_commission),
        "payment_gateway_fees": str(stl.payment_gateway_fees),
        "refunds_deducted": str(stl.refunds_deducted),
        "cod_payable_to_merchants": str(stl.cod_payable_to_merchants),
        "net_payout_amount": str(stl.net_payout_amount),
        "status": stl.status,
    }


@router.post("/settlements/{settlement_id}/action")
def act_on_settlement(
    settlement_id: int,
    data: SettlementActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    stl = SettlementReconciliationService.act_on_settlement(db, settlement_id, current_user, data)
    return {
        "id": stl.id,
        "settlement_number": stl.settlement_number,
        "status": stl.status,
        "payout_reference": stl.payout_reference,
        "settled_at": stl.settled_at,
    }


@router.get("/settlements")
def list_company_settlements(
    organization_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    scoped = resolve_scoped_org_id(current_user, organization_id)
    q = db.query(CompanySettlement)
    if scoped is not None:
        q = q.filter(CompanySettlement.organization_id == scoped)
    rows = q.order_by(CompanySettlement.id.desc()).limit(limit).all()
    return [
        {
            "id": s.id,
            "settlement_number": s.settlement_number,
            "organization_id": s.organization_id,
            "gross_shipping_revenue": str(s.gross_shipping_revenue),
            "platform_commission": str(s.platform_commission),
            "payment_gateway_fees": str(s.payment_gateway_fees),
            "refunds_deducted": str(s.refunds_deducted),
            "cod_payable_to_merchants": str(s.cod_payable_to_merchants),
            "net_payout_amount": str(s.net_payout_amount),
            "status": s.status,
            "payout_reference": s.payout_reference,
            "created_at": s.created_at,
        }
        for s in rows
    ]


@router.post("/reconciliation/run", status_code=status.HTTP_201_CREATED)
def run_reconciliation(
    data: ReconciliationRunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    org_id = _resolve_org_or_400(current_user, data.organization_id)
    rec = SettlementReconciliationService.run_reconciliation(db, current_user, org_id, data)
    return {
        "id": rec.id,
        "reconciliation_ref": rec.reconciliation_ref,
        "reconciliation_type": rec.reconciliation_type,
        "expected_amount": str(rec.expected_amount),
        "actual_amount": str(rec.actual_amount),
        "variance_amount": str(rec.variance_amount),
        "status": rec.status,
    }


@router.post("/reconciliation/{rec_id}/resolve")
def resolve_reconciliation(
    rec_id: int,
    data: ReconciliationResolveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    rec = SettlementReconciliationService.resolve_reconciliation(db, rec_id, current_user, data)
    return {"id": rec.id, "reconciliation_ref": rec.reconciliation_ref, "status": rec.status}


@router.get("/reconciliation")
def list_reconciliations(
    organization_id: Optional[int] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    scoped = resolve_scoped_org_id(current_user, organization_id)
    q = db.query(ReconciliationRecord)
    if scoped is not None:
        q = q.filter(ReconciliationRecord.organization_id == scoped)
    rows = q.order_by(ReconciliationRecord.id.desc()).limit(limit).all()
    return [
        {
            "id": r.id,
            "reconciliation_ref": r.reconciliation_ref,
            "reconciliation_type": r.reconciliation_type,
            "expected_amount": str(r.expected_amount),
            "actual_amount": str(r.actual_amount),
            "variance_amount": str(r.variance_amount),
            "status": r.status,
            "notes": r.notes,
            "created_at": r.created_at,
        }
        for r in rows
    ]
