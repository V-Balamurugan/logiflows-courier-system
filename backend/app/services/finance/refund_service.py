"""Refund lifecycle, maker-checker approval, excess-refund prevention & credit note generation."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import secrets
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ecosystem import Invoice
from app.models.enums import ParcelStatus, PaymentStatus, UserRole
from app.models.finance import Payment, Refund
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.finance import RefundActionRequest, RefundRequestCreate
from app.services.audit_service import record_audit_log
from app.services.finance.invoice_service import InvoiceService
from app.services.finance.ledger_service import LedgerService
from app.services.finance.payment_adapters import get_payment_provider
from app.services.outbox_service import OutboxService


def _q2(val: object) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class RefundService:
    """Manages controlled refunds preventing over-refunding and enforcing maker-checker separation."""

    @staticmethod
    def _find_captured_payment(db: Session, parcel: Parcel, payment_id: Optional[int]) -> Payment:
        q = db.query(Payment)
        if payment_id is not None:
            q = q.filter(Payment.id == payment_id, Payment.parcel_id == parcel.id)
        else:
            q = q.filter(
                Payment.parcel_id == parcel.id,
                Payment.status.in_(["CAPTURED", "PARTIALLY_REFUNDED"]),
            ).order_by(Payment.id.desc())
        if db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update()
        payment = q.first()
        if not payment:
            raise HTTPException(status_code=404, detail="No captured refundable payment found for parcel.")
        if payment.status not in {"CAPTURED", "PARTIALLY_REFUNDED"}:
            raise HTTPException(status_code=409, detail=f"Payment in state '{payment.status}' is not eligible for refund.")
        return payment

    @staticmethod
    def request_refund(db: Session, actor: User, data: RefundRequestCreate) -> Refund:
        if data.idempotency_key:
            existing = db.query(Refund).filter(Refund.idempotency_key == data.idempotency_key).first()
            if existing:
                return existing

        parcel = db.query(Parcel).filter(Parcel.id == data.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found.")
        if actor.role == UserRole.CUSTOMER and parcel.customer_id != actor.id:
            raise HTTPException(status_code=403, detail="Customers can only request refunds for their own shipments.")
        if actor.role not in {UserRole.CUSTOMER, UserRole.SUPER_ADMIN} and actor.organization_id:
            if parcel.booking_organization_id not in (actor.organization_id, None):
                raise HTTPException(status_code=403, detail="Cross-organization refund request denied.")

        if data.trigger_type == "CANCELLATION" and parcel.delivery_status not in {
            ParcelStatus.CANCELLED,
            ParcelStatus.BOOKED,
            ParcelStatus.PICKUP_FAILED,
            ParcelStatus.RETURN_TO_ORIGIN,
            ParcelStatus.RETURN_IN_TRANSIT,
        }:
            raise HTTPException(
                status_code=409,
                detail=f"Cancellation refund unavailable once parcel is in state '{parcel.delivery_status.value}'.",
            )

        payment = RefundService._find_captured_payment(db, parcel, data.payment_id)
        req_amt = _q2(data.requested_amount)
        pending_other = sum(
            (
                _q2(r.requested_amount)
                for r in db.query(Refund)
                .filter(
                    Refund.payment_id == payment.id,
                    Refund.status.in_(["REQUESTED", "UNDER_REVIEW", "APPROVED", "PROCESSING"]),
                )
                .all()
            ),
            Decimal("0.00"),
        )
        refundable_balance = _q2(_q2(payment.captured_amount) - _q2(payment.refunded_amount) - pending_other)
        if req_amt > refundable_balance:
            raise HTTPException(
                status_code=409,
                detail=f"Requested refund ({req_amt}) exceeds remaining refundable balance ({refundable_balance}).",
            )

        threshold = _q2(settings.REFUND_MAKER_CHECKER_THRESHOLD_INR)
        requires_mc = req_amt >= threshold or actor.role == UserRole.CUSTOMER

        refund = Refund(
            refund_ref=f"RFD-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}",
            payment_id=payment.id,
            parcel_id=parcel.id,
            organization_id=payment.organization_id,
            requested_by_id=actor.id,
            currency=payment.currency,
            requested_amount=req_amt,
            reason=data.reason,
            trigger_type=data.trigger_type,
            status="REQUESTED",
            requires_maker_checker=requires_mc,
            idempotency_key=data.idempotency_key,
            is_demo=bool(payment.is_demo),
        )
        db.add(refund)
        db.flush()

        OutboxService.enqueue(
            db,
            event_type="REFUND_REQUESTED",
            aggregate_type="REFUND",
            aggregate_id=str(refund.id),
            organization_id=refund.organization_id,
            branch_id=parcel.origin_branch_id,
            target_user_id=parcel.customer_id,
            tracking_number=parcel.tracking_number,
            actor_user_id=actor.id,
            idempotency_key=f"refund_requested:{refund.id}",
            payload={"refund_ref": refund.refund_ref, "amount": str(req_amt), "trigger_type": refund.trigger_type},
            enqueue_notification_job=True,
        )
        record_audit_log(
            db,
            action="FINANCE_REFUND_REQUESTED",
            resource_type="REFUND",
            resource_id=refund.id,
            actor=actor,
            organization_id=refund.organization_id,
            details={"refund_ref": refund.refund_ref, "requested_amount": str(req_amt)},
        )
        db.commit()
        db.refresh(refund)
        return refund

    @staticmethod
    def process_refund_action(
        db: Session,
        refund_id: int,
        actor: User,
        data: RefundActionRequest,
    ) -> Refund:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=403, detail="Only managers or administrators may review or execute refunds.")

        refund = db.query(Refund).filter(Refund.id == refund_id).first()
        if not refund:
            raise HTTPException(status_code=404, detail="Refund record not found.")
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id and refund.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization refund approval denied.")

        parcel = db.query(Parcel).filter(Parcel.id == refund.parcel_id).first()
        payment = RefundService._find_captured_payment(db, parcel, refund.payment_id)

        action = data.action.upper()
        now = datetime.now(timezone.utc)

        if action == "REVIEW":
            if refund.status != "REQUESTED":
                raise HTTPException(status_code=409, detail=f"Cannot mark review from status '{refund.status}'.")
            refund.status = "UNDER_REVIEW"
            refund.reviewed_by_id = actor.id
        elif action == "REJECT":
            if refund.status not in {"REQUESTED", "UNDER_REVIEW", "APPROVED"}:
                raise HTTPException(status_code=409, detail=f"Cannot reject refund from status '{refund.status}'.")
            refund.status = "REJECTED"
            refund.failure_reason = data.notes or "Rejected by finance reviewer."
        elif action == "APPROVE":
            if refund.status not in {"REQUESTED", "UNDER_REVIEW"}:
                raise HTTPException(status_code=409, detail=f"Refund cannot be approved in status '{refund.status}'.")
            if refund.requires_maker_checker and refund.requested_by_id == actor.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Maker-checker policy violation: requester cannot approve high-value or self-initiated refund.",
                )
            appr = _q2(data.approved_amount if data.approved_amount is not None else refund.requested_amount)
            remaining = _q2(_q2(payment.captured_amount) - _q2(payment.refunded_amount))
            if appr > remaining:
                raise HTTPException(status_code=409, detail=f"Approved amount ({appr}) exceeds refundable balance ({remaining}).")
            refund.approved_amount = appr
            refund.approved_by_id = actor.id
            refund.approved_at = now
            refund.status = "APPROVED"
        elif action == "EXECUTE":
            if refund.status == "COMPLETED":
                return refund
            if refund.status != "APPROVED":
                raise HTTPException(status_code=409, detail="Refund must be APPROVED before execution.")
            appr = _q2(refund.approved_amount or refund.requested_amount)
            remaining = _q2(_q2(payment.captured_amount) - _q2(payment.refunded_amount))
            if appr > remaining:
                raise HTTPException(status_code=409, detail="Insufficient remaining payment balance for refund execution.")

            refund.status = "PROCESSING"
            adapter = get_payment_provider(payment.provider, payment.payment_method)
            res = adapter.initiate_refund(
                provider_payment_id=payment.provider_payment_id or payment.payment_ref,
                amount=appr,
                currency=refund.currency,
                refund_ref=refund.refund_ref,
            )
            if res.status == "FAILED":
                refund.status = "FAILED"
                refund.failure_reason = res.error_message
                db.commit()
                db.refresh(refund)
                return refund

            refund.provider_refund_id = res.provider_refund_id
            refund.status = "COMPLETED"
            refund.completed_at = now

            new_refunded = _q2(_q2(payment.refunded_amount) + appr)
            payment.refunded_amount = new_refunded
            if new_refunded >= _q2(payment.captured_amount):
                payment.status = "REFUNDED"
                parcel.payment_status = PaymentStatus.REFUNDED
            else:
                payment.status = "PARTIALLY_REFUNDED"

            invoice = InvoiceService.ensure_invoice_for_parcel(db, parcel=parcel, paid=True)
            InvoiceService.create_credit_note_for_refund(db, refund=refund, invoice=invoice, parcel=parcel, actor=actor)
            LedgerService.post_refund_completion(db, refund=refund, payment=payment, parcel=parcel, actor=actor)

            OutboxService.enqueue(
                db,
                event_type="REFUND_COMPLETED",
                aggregate_type="REFUND",
                aggregate_id=str(refund.id),
                organization_id=refund.organization_id,
                branch_id=parcel.origin_branch_id,
                target_user_id=parcel.customer_id,
                tracking_number=parcel.tracking_number,
                actor_user_id=actor.id,
                idempotency_key=f"refund_completed:{refund.id}",
                payload={"refund_ref": refund.refund_ref, "amount": str(appr), "credit_note_id": refund.credit_note_id},
                enqueue_notification_job=True,
            )

        record_audit_log(
            db,
            action=f"FINANCE_REFUND_{action}",
            resource_type="REFUND",
            resource_id=refund.id,
            actor=actor,
            organization_id=refund.organization_id,
            details={"refund_ref": refund.refund_ref, "status": refund.status},
        )
        db.commit()
        db.refresh(refund)
        return refund
