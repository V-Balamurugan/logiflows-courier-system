"""SQL-aggregated Financial Analytics service with read-only TTL summary caching."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ecosystem import Invoice
from app.models.finance import (
    CashCollection,
    CODCollection,
    CompanySettlement,
    Expense,
    Payment,
    ReconciliationRecord,
    Refund,
)
from app.schemas.finance import FinanceOverviewResponse
from app.services.cache_service import cache_service


def _q2(val: object) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class FinanceAnalyticsService:
    """Provides SQL-aggregated financial dashboards cached only for read-only reporting summaries."""

    @staticmethod
    def get_overview(db: Session, organization_id: Optional[int] = None, bypass_cache: bool = False) -> FinanceOverviewResponse:
        cache_key = f"finance:overview:org:{organization_id if organization_id is not None else 'all'}"
        if not bypass_cache:
            cached = cache_service.get(cache_key)
            if cached:
                return FinanceOverviewResponse(**cached)

        def _org_filter(query, model):
            if organization_id is not None:
                return query.filter(model.organization_id == organization_id)
            return query

        total_inv = _org_filter(db.query(func.coalesce(func.sum(Invoice.total_inr), 0)), Invoice).scalar()
        captured_pay = _org_filter(
            db.query(func.coalesce(func.sum(Payment.captured_amount), 0)).filter(
                Payment.status.in_(["CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED"])
            ),
            Payment,
        ).scalar()
        pending_pay = _org_filter(
            db.query(func.coalesce(func.sum(Payment.expected_amount), 0)).filter(
                Payment.status.in_(["CREATED", "PENDING", "AUTHORIZED"])
            ),
            Payment,
        ).scalar()
        refunded_amt = _org_filter(
            db.query(func.coalesce(func.sum(Refund.approved_amount), 0)).filter(Refund.status == "COMPLETED"),
            Refund,
        ).scalar()
        cod_total = _org_filter(
            db.query(func.coalesce(func.sum(CODCollection.collected_merchant_cod_amount), 0)),
            CODCollection,
        ).scalar()
        cod_pending = _org_filter(
            db.query(func.coalesce(func.sum(CODCollection.collected_merchant_cod_amount), 0)).filter(
                CODCollection.status == "COLLECTED"
            ),
            CODCollection,
        ).scalar()
        cash_shipping = _org_filter(
            db.query(func.coalesce(func.sum(CashCollection.collected_shipping_amount), 0)),
            CashCollection,
        ).scalar()
        expenses_amt = _org_filter(
            db.query(func.coalesce(func.sum(Expense.total_amount), 0)).filter(Expense.status.in_(["APPROVED", "POSTED"])),
            Expense,
        ).scalar()

        pending_refunds = _org_filter(
            db.query(func.count(Refund.id)).filter(Refund.status.in_(["REQUESTED", "UNDER_REVIEW", "APPROVED"])),
            Refund,
        ).scalar()
        pending_settlements = _org_filter(
            db.query(func.count(CompanySettlement.id)).filter(
                CompanySettlement.status.in_(["DRAFT", "PENDING_APPROVAL", "APPROVED"])
            ),
            CompanySettlement,
        ).scalar()
        open_disc = _org_filter(
            db.query(func.count(ReconciliationRecord.id)).filter(ReconciliationRecord.status == "DISCREPANCY"),
            ReconciliationRecord,
        ).scalar()

        captured_d = _q2(captured_pay)
        refunded_d = _q2(refunded_amt)
        exp_d = _q2(expenses_amt)
        net_margin = _q2(captured_d - refunded_d - exp_d)

        resp = FinanceOverviewResponse(
            organization_id=organization_id,
            currency=settings.DEFAULT_CURRENCY,
            total_invoiced_inr=_q2(total_inv),
            captured_payments_inr=captured_d,
            pending_payments_inr=_q2(pending_pay),
            refunded_inr=refunded_d,
            cod_collected_liability_inr=_q2(cod_total),
            cod_pending_remittance_inr=_q2(cod_pending),
            shipping_cash_collected_inr=_q2(cash_shipping),
            approved_expenses_inr=exp_d,
            net_shipping_margin_inr=net_margin,
            pending_refunds_count=int(pending_refunds or 0),
            pending_settlements_count=int(pending_settlements or 0),
            open_reconciliation_discrepancies=int(open_disc or 0),
            generated_at=datetime.now(timezone.utc),
            metadata={"cached": False, "aggregator": "sql"},
        )
        cache_service.set(cache_key, resp.model_dump(mode="json"), ttl_seconds=30)
        return resp
