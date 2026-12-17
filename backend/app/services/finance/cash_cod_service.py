"""Cash-at-Pickup, Cash-on-Delivery (merchant liability separated), and Two-Party Branch Remittance service."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import secrets
from typing import List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.branch import Branch
from app.models.enums import PaymentStatus, UserRole
from app.models.finance import (
    CashCollection,
    CashRemittance,
    CODCollection,
    ReconciliationRecord,
)
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.finance import (
    CashCollectionRequest,
    CashRemittanceAcknowledgeRequest,
    CashRemittanceCreateRequest,
    CODCollectionRequest,
)
from app.services.audit_service import record_audit_log
from app.services.outbox_service import OutboxService


def _q2(val: object) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class CashAndCODService:
    """Separates shipping fee cash collection from merchant COD liability and tracks branch remittances."""

    @staticmethod
    def _assert_staff_parcel_scope(parcel: Parcel, actor: User) -> None:
        if actor.role == UserRole.CUSTOMER:
            raise HTTPException(status_code=403, detail="Customers cannot record agent cash collections.")
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id:
            if parcel.current_owner_organization_id not in (actor.organization_id, None) and parcel.booking_organization_id != actor.organization_id:
                raise HTTPException(status_code=403, detail="Cross-organization cash collection is forbidden.")

    @staticmethod
    def record_cash_collection(db: Session, actor: User, data: CashCollectionRequest) -> CashCollection:
        parcel = db.query(Parcel).filter(Parcel.id == data.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found.")
        CashAndCODService._assert_staff_parcel_scope(parcel, actor)

        existing = db.query(CashCollection).filter(CashCollection.parcel_id == parcel.id).first()
        if existing:
            return existing
        if parcel.payment_status == PaymentStatus.PAID:
            raise HTTPException(status_code=409, detail="Shipping fee for this parcel has already been paid.")

        expected_shipping = _q2(parcel.total_charge)
        collected_shipping = _q2(data.collected_shipping_amount)
        if abs(collected_shipping - expected_shipping) > Decimal("0.50"):
            raise HTTPException(
                status_code=400,
                detail=f"Collected shipping cash ({collected_shipping}) does not match expected fee ({expected_shipping}).",
            )

        receipt_no = f"CASH-RCPT-{secrets.randbelow(900000) + 100000}"
        col_ref = f"CC-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}"
        now = datetime.now(timezone.utc)
        rec = CashCollection(
            collection_ref=col_ref,
            parcel_id=parcel.id,
            organization_id=parcel.booking_organization_id or actor.organization_id or 1,
            branch_id=parcel.current_branch_id or parcel.origin_branch_id,
            collected_by_id=actor.id,
            collection_stage=data.collection_stage,
            currency=settings.DEFAULT_CURRENCY,
            expected_shipping_amount=expected_shipping,
            collected_shipping_amount=collected_shipping,
            receipt_number=receipt_no,
            status="COLLECTED",
            notes=data.notes,
            is_demo=bool(parcel.is_demo),
            collected_at=now,
        )
        db.add(rec)
        db.flush()

        parcel.payment_status = PaymentStatus.PAID
        parcel.payment_method = f"CASH_ON_{data.collection_stage}"
        parcel.transaction_reference = receipt_no
        parcel.paid_at = now
        if parcel.dispatch_held_for_payment:
            parcel.dispatch_held_for_payment = False

        from app.services.finance.invoice_service import InvoiceService
        from app.services.finance.ledger_service import LedgerService

        LedgerService.post_cash_shipping_collection(db, collection=rec, parcel=parcel, actor=actor)
        InvoiceService.ensure_invoice_for_parcel(
            db, parcel=parcel, payment_method=parcel.payment_method, payment_reference=receipt_no, paid=True
        )
        OutboxService.enqueue(
            db,
            event_type="CASH_COLLECTED",
            aggregate_type="CASH_COLLECTION",
            aggregate_id=str(rec.id),
            organization_id=rec.organization_id,
            branch_id=rec.branch_id,
            tracking_number=parcel.tracking_number,
            actor_user_id=actor.id,
            idempotency_key=f"cash_collected:{rec.id}",
            payload={"receipt_number": receipt_no, "amount": str(collected_shipping), "stage": data.collection_stage},
            enqueue_notification_job=True,
        )
        record_audit_log(
            db,
            action="FINANCE_CASH_COLLECTED",
            resource_type="CASH_COLLECTION",
            resource_id=rec.id,
            actor=actor,
            organization_id=rec.organization_id,
            details={"parcel_id": parcel.id, "receipt_number": receipt_no, "amount": str(collected_shipping)},
        )
        db.commit()
        db.refresh(rec)
        return rec

    @staticmethod
    def record_cod_collection(db: Session, actor: User, data: CODCollectionRequest) -> CODCollection:
        parcel = db.query(Parcel).filter(Parcel.id == data.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found.")
        CashAndCODService._assert_staff_parcel_scope(parcel, actor)

        existing = db.query(CODCollection).filter(CODCollection.parcel_id == parcel.id).first()
        if existing:
            return existing
        if not parcel.is_cod or _q2(parcel.cod_amount) <= Decimal("0.00"):
            raise HTTPException(status_code=400, detail="Parcel is not configured for Merchant Cash-on-Delivery.")

        exp_cod = _q2(parcel.cod_amount)
        got_cod = _q2(data.collected_merchant_cod_amount)
        if abs(got_cod - exp_cod) > Decimal("0.50"):
            raise HTTPException(
                status_code=400,
                detail=f"Collected COD ({got_cod}) does not match parcel COD amount ({exp_cod}).",
            )

        exp_ship = Decimal("0.00") if parcel.payment_status == PaymentStatus.PAID else _q2(parcel.total_charge)
        got_ship = _q2(data.collected_shipping_amount)
        if exp_ship > Decimal("0.00") and abs(got_ship - exp_ship) > Decimal("0.50"):
            raise HTTPException(
                status_code=400,
                detail=f"Unpaid shipping charge ({exp_ship}) must also be collected at COD handover.",
            )

        receipt_no = f"COD-RCPT-{secrets.randbelow(900000) + 100000}"
        cod_ref = f"COD-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}"
        now = datetime.now(timezone.utc)
        rec = CODCollection(
            cod_ref=cod_ref,
            parcel_id=parcel.id,
            organization_id=parcel.booking_organization_id or actor.organization_id or 1,
            branch_id=parcel.dest_branch_id or parcel.current_branch_id,
            collected_by_id=actor.id,
            currency=settings.DEFAULT_CURRENCY,
            expected_merchant_cod_amount=exp_cod,
            collected_merchant_cod_amount=got_cod,
            expected_shipping_amount=exp_ship,
            collected_shipping_amount=got_ship,
            payment_mode=data.payment_mode,
            receipt_number=receipt_no,
            status="COLLECTED",
            notes=data.notes,
            is_demo=bool(parcel.is_demo),
            collected_at=now,
        )
        db.add(rec)
        db.flush()

        if exp_ship > Decimal("0.00"):
            parcel.payment_status = PaymentStatus.PAID
            parcel.payment_method = f"COD_{data.payment_mode}"
            parcel.transaction_reference = receipt_no
            parcel.paid_at = now

        from app.services.finance.invoice_service import InvoiceService
        from app.services.finance.ledger_service import LedgerService

        LedgerService.post_cod_collection(db, cod_rec=rec, parcel=parcel, actor=actor)
        InvoiceService.ensure_invoice_for_parcel(
            db, parcel=parcel, payment_method=parcel.payment_method or "COD", payment_reference=receipt_no, paid=True
        )
        OutboxService.enqueue(
            db,
            event_type="COD_COLLECTED",
            aggregate_type="COD_COLLECTION",
            aggregate_id=str(rec.id),
            organization_id=rec.organization_id,
            branch_id=rec.branch_id,
            tracking_number=parcel.tracking_number,
            actor_user_id=actor.id,
            idempotency_key=f"cod_collected:{rec.id}",
            payload={
                "cod_ref": cod_ref,
                "receipt_number": receipt_no,
                "merchant_cod_amount": str(got_cod),
                "shipping_collected": str(got_ship),
            },
            enqueue_notification_job=True,
        )
        record_audit_log(
            db,
            action="FINANCE_COD_COLLECTED",
            resource_type="COD_COLLECTION",
            resource_id=rec.id,
            actor=actor,
            organization_id=rec.organization_id,
            details={"parcel_id": parcel.id, "merchant_cod_amount": str(got_cod), "shipping": str(got_ship)},
        )
        db.commit()
        db.refresh(rec)
        return rec

    @staticmethod
    def submit_remittance(db: Session, agent: User, data: CashRemittanceCreateRequest) -> CashRemittance:
        branch = db.query(Branch).filter(Branch.id == data.branch_id).first()
        if not branch:
            raise HTTPException(status_code=404, detail="Target branch not found.")
        if agent.role != UserRole.SUPER_ADMIN and agent.organization_id and branch.organization_id != agent.organization_id:
            raise HTTPException(status_code=403, detail="Cannot remit cash to another company's branch.")

        cash_rows: List[CashCollection] = []
        if data.cash_collection_ids:
            cash_rows = (
                db.query(CashCollection)
                .filter(
                    CashCollection.id.in_(data.cash_collection_ids),
                    CashCollection.collected_by_id == agent.id,
                    CashCollection.remittance_id.is_(None),
                )
                .all()
            )
            if len(cash_rows) != len(set(data.cash_collection_ids)):
                raise HTTPException(status_code=400, detail="One or more cash collections are invalid or already remitted.")

        cod_rows: List[CODCollection] = []
        if data.cod_collection_ids:
            cod_rows = (
                db.query(CODCollection)
                .filter(
                    CODCollection.id.in_(data.cod_collection_ids),
                    CODCollection.collected_by_id == agent.id,
                    CODCollection.remittance_id.is_(None),
                )
                .all()
            )
            if len(cod_rows) != len(set(data.cod_collection_ids)):
                raise HTTPException(status_code=400, detail="One or more COD collections are invalid or already remitted.")

        shipping_sum = sum((_q2(c.collected_shipping_amount) for c in cash_rows), Decimal("0.00"))
        cod_ship_sum = sum((_q2(c.collected_shipping_amount) for c in cod_rows), Decimal("0.00"))
        cod_merchant_sum = sum((_q2(c.collected_merchant_cod_amount) for c in cod_rows), Decimal("0.00"))

        decl_ship = _q2(data.declared_shipping_cash) if data.declared_shipping_cash > Decimal("0.00") else _q2(shipping_sum + cod_ship_sum)
        decl_cod = _q2(data.declared_cod_cash) if data.declared_cod_cash > Decimal("0.00") else _q2(cod_merchant_sum)
        decl_total = _q2(decl_ship + decl_cod)

        remit = CashRemittance(
            remittance_ref=f"REM-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}",
            organization_id=branch.organization_id,
            branch_id=branch.id,
            agent_id=agent.id,
            currency=settings.DEFAULT_CURRENCY,
            declared_shipping_cash=decl_ship,
            declared_cod_cash=decl_cod,
            declared_total=decl_total,
            status="SUBMITTED",
            discrepancy_notes=data.notes,
            is_demo=any(c.is_demo for c in cash_rows) or any(c.is_demo for c in cod_rows),
        )
        db.add(remit)
        db.flush()

        for c in cash_rows:
            c.remittance_id = remit.id
        for c in cod_rows:
            c.remittance_id = remit.id

        record_audit_log(
            db,
            action="FINANCE_CASH_REMITTANCE_SUBMITTED",
            resource_type="CASH_REMITTANCE",
            resource_id=remit.id,
            actor=agent,
            organization_id=remit.organization_id,
            details={"remittance_ref": remit.remittance_ref, "declared_total": str(decl_total)},
        )
        db.commit()
        db.refresh(remit)
        return remit

    @staticmethod
    def acknowledge_remittance(
        db: Session,
        manager: User,
        remittance_id: int,
        data: CashRemittanceAcknowledgeRequest,
    ) -> Tuple[CashRemittance, Optional[ReconciliationRecord]]:
        remit = db.query(CashRemittance).filter(CashRemittance.id == remittance_id).first()
        if not remit:
            raise HTTPException(status_code=404, detail="Cash remittance not found.")
        if manager.role != UserRole.SUPER_ADMIN and manager.organization_id and remit.organization_id != manager.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization remittance acknowledgement denied.")
        if remit.agent_id == manager.id and manager.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=409, detail="Two-party control: agent cannot acknowledge own remittance.")
        if remit.status != "SUBMITTED":
            raise HTTPException(status_code=409, detail=f"Remittance already processed in state '{remit.status}'.")

        verified = _q2(data.verified_total)
        variance = _q2(verified - _q2(remit.declared_total))
        now = datetime.now(timezone.utc)
        remit.verified_total = verified
        remit.variance_amount = variance
        remit.received_by_id = manager.id
        remit.acknowledged_at = now
        remit.discrepancy_notes = data.discrepancy_notes or remit.discrepancy_notes

        has_variance = abs(variance) > Decimal("0.01")
        remit.status = "DISCREPANCY" if has_variance else "ACKNOWLEDGED"

        cash_rows = db.query(CashCollection).filter(CashCollection.remittance_id == remit.id).all()
        cod_rows = db.query(CODCollection).filter(CODCollection.remittance_id == remit.id).all()
        for c in cash_rows:
            c.status = "DISPUTED" if has_variance else "REMITTED"
        for c in cod_rows:
            c.status = "DISPUTED" if has_variance else "REMITTED"

        rec_record: Optional[ReconciliationRecord] = None
        if has_variance:
            rec_record = ReconciliationRecord(
                reconciliation_ref=f"REC-{now.strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}",
                organization_id=remit.organization_id,
                branch_id=remit.branch_id,
                reconciliation_type="CASH_REMITTANCE",
                period_start=remit.submitted_at,
                period_end=now,
                currency=settings.DEFAULT_CURRENCY,
                expected_amount=_q2(remit.declared_total),
                actual_amount=verified,
                variance_amount=variance,
                status="DISCREPANCY",
                notes=f"Variance detected during remittance {remit.remittance_ref}: {data.discrepancy_notes or ''}",
                performed_by_id=manager.id,
                is_demo=remit.is_demo,
            )
            db.add(rec_record)
            db.flush()

        OutboxService.enqueue(
            db,
            event_type="COD_REMITTED",
            aggregate_type="CASH_REMITTANCE",
            aggregate_id=str(remit.id),
            organization_id=remit.organization_id,
            branch_id=remit.branch_id,
            target_user_id=remit.agent_id,
            actor_user_id=manager.id,
            idempotency_key=f"cod_remitted:{remit.id}",
            payload={
                "remittance_ref": remit.remittance_ref,
                "status": remit.status,
                "verified_total": str(verified),
                "variance": str(variance),
            },
            enqueue_notification_job=True,
        )
        record_audit_log(
            db,
            action="FINANCE_CASH_REMITTANCE_ACKNOWLEDGED",
            resource_type="CASH_REMITTANCE",
            resource_id=remit.id,
            actor=manager,
            organization_id=remit.organization_id,
            details={"status": remit.status, "verified_total": str(verified), "variance": str(variance)},
        )
        db.commit()
        db.refresh(remit)
        if rec_record:
            db.refresh(rec_record)
        return remit, rec_record
