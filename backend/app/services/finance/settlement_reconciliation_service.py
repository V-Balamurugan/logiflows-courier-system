"""Company periodic settlement & financial reconciliation services."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import secrets
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ecosystem import Invoice
from app.models.enums import UserRole
from app.models.finance import (
    CashCollection,
    CashRemittance,
    CODCollection,
    CompanySettlement,
    CompanySettlementLine,
    Payment,
    ReconciliationRecord,
    Refund,
)
from app.models.user import User
from app.schemas.finance import (
    ReconciliationResolveRequest,
    ReconciliationRunRequest,
    SettlementActionRequest,
    SettlementPrepareRequest,
)
from app.services.audit_service import record_audit_log
from app.services.finance.ledger_service import LedgerService
from app.services.outbox_service import OutboxService


def _q2(val: object) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class SettlementReconciliationService:
    """Periodic multi-company payout settlements and variance reconciliation checks."""

    @staticmethod
    def prepare_settlement(
        db: Session,
        actor: User,
        org_id: int,
        data: SettlementPrepareRequest,
    ) -> CompanySettlement:
        now = datetime.now(timezone.utc)
        p_end = data.period_end or now
        p_start = data.period_start or (p_end - timedelta(days=30))

        payments = (
            db.query(Payment)
            .filter(
                Payment.organization_id == org_id,
                Payment.status.in_(["CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED"]),
                Payment.captured_at >= p_start,
                Payment.captured_at <= p_end,
            )
            .all()
        )
        refunds = (
            db.query(Refund)
            .filter(
                Refund.organization_id == org_id,
                Refund.status == "COMPLETED",
                Refund.completed_at >= p_start,
                Refund.completed_at <= p_end,
            )
            .all()
        )
        cod_rows = (
            db.query(CODCollection)
            .filter(
                CODCollection.organization_id == org_id,
                CODCollection.settlement_id.is_(None),
                CODCollection.collected_at >= p_start,
                CODCollection.collected_at <= p_end,
            )
            .all()
        )

        gross_rev = sum((_q2(p.captured_amount) for p in payments), Decimal("0.00"))
        cod_ship = sum((_q2(c.collected_shipping_amount) for c in cod_rows), Decimal("0.00"))
        gross_shipping = _q2(gross_rev + cod_ship)
        refund_ded = sum((_q2(r.approved_amount or r.requested_amount) for r in refunds), Decimal("0.00"))
        cod_merchant = sum((_q2(c.collected_merchant_cod_amount) for c in cod_rows), Decimal("0.00"))

        net_base = max(Decimal("0.00"), _q2(gross_shipping - refund_ded))
        commission = _q2(net_base * data.platform_commission_pct / Decimal("100.00"))
        gateway_fees = _q2(
            sum(
                (_q2(p.captured_amount) for p in payments if p.provider not in {"CASH", "CORPORATE_CREDIT"}),
                Decimal("0.00"),
            )
            * data.gateway_fee_pct
            / Decimal("100.00")
        )
        net_payout = _q2(gross_shipping - commission - gateway_fees - refund_ded)

        settlement = CompanySettlement(
            settlement_number=f"STL-{org_id}-{now.strftime('%Y%m%d')}-{secrets.randbelow(90000) + 10000}",
            organization_id=org_id,
            period_start=p_start,
            period_end=p_end,
            currency=settings.DEFAULT_CURRENCY,
            gross_shipping_revenue=gross_shipping,
            platform_commission=commission,
            payment_gateway_fees=gateway_fees,
            tax_withheld=Decimal("0.00"),
            refunds_deducted=refund_ded,
            cod_collected_amount=cod_merchant,
            cod_payable_to_merchants=cod_merchant,
            net_payout_amount=net_payout,
            status="PENDING_APPROVAL",
            prepared_by_id=actor.id,
            notes=data.notes,
            is_demo=any(p.is_demo for p in payments) or any(c.is_demo for c in cod_rows),
        )
        db.add(settlement)
        db.flush()

        for p in payments:
            comm = _q2(_q2(p.captured_amount) * data.platform_commission_pct / Decimal("100.00"))
            db.add(
                CompanySettlementLine(
                    settlement_id=settlement.id,
                    parcel_id=p.parcel_id,
                    payment_id=p.id,
                    line_type="PAYMENT_CAPTURE",
                    gross_amount=_q2(p.captured_amount),
                    commission_amount=comm,
                    tax_amount=Decimal("0.00"),
                    net_amount=_q2(_q2(p.captured_amount) - comm),
                    description=f"Shipping payment {p.payment_ref} ({p.provider})",
                )
            )
        for r in refunds:
            amt = _q2(r.approved_amount or r.requested_amount)
            db.add(
                CompanySettlementLine(
                    settlement_id=settlement.id,
                    parcel_id=r.parcel_id,
                    refund_id=r.id,
                    line_type="REFUND_DEDUCTION",
                    gross_amount=-amt,
                    commission_amount=Decimal("0.00"),
                    tax_amount=Decimal("0.00"),
                    net_amount=-amt,
                    description=f"Refund deduction {r.refund_ref}",
                )
            )
        for c in cod_rows:
            c.settlement_id = settlement.id
            db.add(
                CompanySettlementLine(
                    settlement_id=settlement.id,
                    parcel_id=c.parcel_id,
                    cod_collection_id=c.id,
                    line_type="MERCHANT_COD_LIABILITY",
                    gross_amount=_q2(c.collected_merchant_cod_amount),
                    commission_amount=Decimal("0.00"),
                    tax_amount=Decimal("0.00"),
                    net_amount=_q2(c.collected_merchant_cod_amount),
                    description=f"Merchant COD pass-through liability {c.cod_ref} (excluded from courier revenue)",
                )
            )

        OutboxService.enqueue(
            db,
            event_type="COMPANY_SETTLEMENT_CREATED",
            aggregate_type="COMPANY_SETTLEMENT",
            aggregate_id=str(settlement.id),
            organization_id=org_id,
            actor_user_id=actor.id,
            idempotency_key=f"settlement_created:{settlement.id}",
            payload={
                "settlement_number": settlement.settlement_number,
                "net_payout_amount": str(net_payout),
                "cod_payable_to_merchants": str(cod_merchant),
            },
            enqueue_notification_job=True,
        )
        record_audit_log(
            db,
            action="FINANCE_SETTLEMENT_PREPARED",
            resource_type="COMPANY_SETTLEMENT",
            resource_id=settlement.id,
            actor=actor,
            organization_id=org_id,
            details={"settlement_number": settlement.settlement_number, "net_payout": str(net_payout)},
        )
        db.commit()
        db.refresh(settlement)
        return settlement

    @staticmethod
    def act_on_settlement(
        db: Session,
        settlement_id: int,
        actor: User,
        data: SettlementActionRequest,
    ) -> CompanySettlement:
        stl = db.query(CompanySettlement).filter(CompanySettlement.id == settlement_id).first()
        if not stl:
            raise HTTPException(status_code=404, detail="Company settlement not found.")
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id and stl.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization settlement access denied.")

        action = data.action.upper()
        now = datetime.now(timezone.utc)
        if action == "APPROVE":
            if stl.status != "PENDING_APPROVAL":
                raise HTTPException(status_code=409, detail=f"Cannot approve settlement from state '{stl.status}'.")
            if settings.SETTLEMENT_MAKER_CHECKER_REQUIRED and stl.prepared_by_id == actor.id and actor.role != UserRole.SUPER_ADMIN:
                raise HTTPException(
                    status_code=409,
                    detail="Maker-checker policy: preparer cannot self-approve company settlement.",
                )
            stl.status = "APPROVED"
            stl.approved_by_id = actor.id
            stl.approved_at = now
        elif action == "MARK_PAID":
            if stl.status not in {"APPROVED", "PENDING_APPROVAL"}:
                raise HTTPException(status_code=409, detail=f"Cannot mark paid from state '{stl.status}'.")
            if stl.status == "PENDING_APPROVAL" and settings.SETTLEMENT_MAKER_CHECKER_REQUIRED:
                raise HTTPException(status_code=409, detail="Settlement must be explicitly APPROVED before payout.")
            stl.status = "PAID"
            stl.settled_at = now
            stl.payout_reference = data.payout_reference or f"UTR-{secrets.token_hex(6).upper()}"
            cod_rows = db.query(CODCollection).filter(CODCollection.settlement_id == stl.id).all()
            for c in cod_rows:
                c.status = "SETTLED_TO_MERCHANT"
            if _q2(stl.platform_commission) > Decimal("0.00"):
                LedgerService.post_journal_entry(
                    db,
                    organization_id=stl.organization_id,
                    reference_type="COMPANY_SETTLEMENT",
                    reference_id=stl.settlement_number,
                    description=f"Platform commission & payout settlement {stl.settlement_number}",
                    lines=[
                        ("2400", "DEBIT", _q2(stl.platform_commission), f"Settlement commission {stl.settlement_number}"),
                        ("4020", "CREDIT", _q2(stl.platform_commission), f"Platform fee revenue {stl.settlement_number}"),
                    ],
                    actor=actor,
                    idempotency_key=f"je_settlement:{stl.id}",
                    is_demo=stl.is_demo,
                )
            OutboxService.enqueue(
                db,
                event_type="COMPANY_SETTLEMENT_SETTLED",
                aggregate_type="COMPANY_SETTLEMENT",
                aggregate_id=str(stl.id),
                organization_id=stl.organization_id,
                actor_user_id=actor.id,
                idempotency_key=f"settlement_paid:{stl.id}",
                payload={"settlement_number": stl.settlement_number, "payout_reference": stl.payout_reference},
                enqueue_notification_job=True,
            )
        elif action == "DISPUTE":
            stl.status = "DISPUTED"
            stl.notes = f"{stl.notes or ''}\nDISPUTED: {data.notes or ''}".strip()

        record_audit_log(
            db,
            action=f"FINANCE_SETTLEMENT_{action}",
            resource_type="COMPANY_SETTLEMENT",
            resource_id=stl.id,
            actor=actor,
            organization_id=stl.organization_id,
            details={"settlement_number": stl.settlement_number, "status": stl.status},
        )
        db.commit()
        db.refresh(stl)
        return stl

    @staticmethod
    def run_reconciliation(
        db: Session,
        actor: User,
        org_id: int,
        data: ReconciliationRunRequest,
    ) -> ReconciliationRecord:
        now = datetime.now(timezone.utc)
        p_end = data.period_end or now
        p_start = data.period_start or (p_end - timedelta(days=30))
        rtype = data.reconciliation_type.upper()

        if rtype == "CASH_REMITTANCE":
            cash_q = db.query(CashCollection).filter(
                CashCollection.organization_id == org_id,
                CashCollection.collected_at >= p_start,
                CashCollection.collected_at <= p_end,
            )
            rem_q = db.query(CashRemittance).filter(
                CashRemittance.organization_id == org_id,
                CashRemittance.submitted_at >= p_start,
                CashRemittance.submitted_at <= p_end,
            )
            if data.branch_id:
                cash_q = cash_q.filter(CashCollection.branch_id == data.branch_id)
                rem_q = rem_q.filter(CashRemittance.branch_id == data.branch_id)
            expected = sum((_q2(c.collected_shipping_amount) for c in cash_q.all()), Decimal("0.00"))
            actual = (
                _q2(data.actual_amount)
                if data.actual_amount is not None
                else sum((_q2(r.verified_total if r.verified_total is not None else 0) for r in rem_q.all()), Decimal("0.00"))
            )
        elif rtype == "COD_SETTLEMENT":
            cod_q = db.query(CODCollection).filter(
                CODCollection.organization_id == org_id,
                CODCollection.collected_at >= p_start,
                CODCollection.collected_at <= p_end,
            )
            if data.branch_id:
                cod_q = cod_q.filter(CODCollection.branch_id == data.branch_id)
            rows = cod_q.all()
            expected = sum((_q2(c.expected_merchant_cod_amount) for c in rows), Decimal("0.00"))
            actual = (
                _q2(data.actual_amount)
                if data.actual_amount is not None
                else sum((_q2(c.collected_merchant_cod_amount) for c in rows), Decimal("0.00"))
            )
        elif rtype == "GATEWAY_BATCH":
            pay_rows = (
                db.query(Payment)
                .filter(
                    Payment.organization_id == org_id,
                    Payment.status.in_(["CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED"]),
                    Payment.captured_at >= p_start,
                    Payment.captured_at <= p_end,
                )
                .all()
            )
            expected = sum((_q2(p.expected_amount) for p in pay_rows), Decimal("0.00"))
            actual = (
                _q2(data.actual_amount)
                if data.actual_amount is not None
                else sum((_q2(p.captured_amount) for p in pay_rows), Decimal("0.00"))
            )
        else:  # INVOICE_LEDGER
            inv_rows = (
                db.query(Invoice)
                .filter(Invoice.organization_id == org_id, Invoice.issued_at >= p_start, Invoice.issued_at <= p_end)
                .all()
            )
            expected = sum((_q2(i.total_inr) for i in inv_rows), Decimal("0.00"))
            balances = {b["account_code"]: _q2(b["balance"]) for b in LedgerService.get_account_balances(db, org_id)}
            actual = (
                _q2(data.actual_amount)
                if data.actual_amount is not None
                else _q2(balances.get("4010", Decimal("0.00")) + balances.get("2100", Decimal("0.00")))
            )

        variance = _q2(actual - expected)
        has_disc = abs(variance) > Decimal("0.01")
        rec = ReconciliationRecord(
            reconciliation_ref=f"REC-{now.strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}",
            organization_id=org_id,
            branch_id=data.branch_id,
            reconciliation_type=rtype,
            period_start=p_start,
            period_end=p_end,
            currency=settings.DEFAULT_CURRENCY,
            expected_amount=expected,
            actual_amount=actual,
            variance_amount=variance,
            status="DISCREPANCY" if has_disc else "BALANCED",
            notes=data.notes,
            performed_by_id=actor.id,
        )
        db.add(rec)
        db.flush()

        if has_disc:
            OutboxService.enqueue(
                db,
                event_type="RECONCILIATION_DISCREPANCY",
                aggregate_type="RECONCILIATION",
                aggregate_id=str(rec.id),
                organization_id=org_id,
                branch_id=data.branch_id,
                actor_user_id=actor.id,
                idempotency_key=f"reconcile_disc:{rec.id}",
                payload={
                    "reconciliation_ref": rec.reconciliation_ref,
                    "reconciliation_type": rtype,
                    "expected": str(expected),
                    "actual": str(actual),
                    "variance": str(variance),
                },
                enqueue_notification_job=True,
            )

        record_audit_log(
            db,
            action="FINANCE_RECONCILIATION_RUN",
            resource_type="RECONCILIATION",
            resource_id=rec.id,
            actor=actor,
            organization_id=org_id,
            details={"type": rtype, "status": rec.status, "variance": str(variance)},
        )
        db.commit()
        db.refresh(rec)
        return rec

    @staticmethod
    def resolve_reconciliation(
        db: Session,
        rec_id: int,
        actor: User,
        data: ReconciliationResolveRequest,
    ) -> ReconciliationRecord:
        rec = db.query(ReconciliationRecord).filter(ReconciliationRecord.id == rec_id).first()
        if not rec:
            raise HTTPException(status_code=404, detail="Reconciliation record not found.")
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id and rec.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization reconciliation access denied.")
        rec.status = "RESOLVED"
        rec.resolved_notes = data.resolved_notes
        rec.resolved_by_id = actor.id
        rec.resolved_at = datetime.now(timezone.utc)
        record_audit_log(
            db,
            action="FINANCE_RECONCILIATION_RESOLVED",
            resource_type="RECONCILIATION",
            resource_id=rec.id,
            actor=actor,
            organization_id=rec.organization_id,
            details={"reconciliation_ref": rec.reconciliation_ref, "resolved_notes": data.resolved_notes},
        )
        db.commit()
        db.refresh(rec)
        return rec
