"""Authoritative payment state machine, gateway orchestration & replay-protected webhook processor."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import secrets
from typing import Any, Dict, Optional, Set, Tuple
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.enums import PaymentStatus, UserRole
from app.models.finance import (
    Payment,
    PaymentAttempt,
    PaymentProviderEvent,
)
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.finance import PaymentCreateOrderRequest, PaymentVerifyRequest
from app.services.audit_service import record_audit_log
from app.services.finance.payment_adapters import (
    PaymentCircuitBreaker,
    get_payment_provider,
)
from app.services.outbox_service import OutboxService


ALLOWED_PAYMENT_TRANSITIONS: Dict[str, Set[str]] = {
    "CREATED": {"PENDING", "AUTHORIZED", "CAPTURED", "FAILED", "EXPIRED", "CANCELLED"},
    "PENDING": {"AUTHORIZED", "CAPTURED", "FAILED", "EXPIRED", "CANCELLED"},
    "AUTHORIZED": {"CAPTURED", "FAILED", "EXPIRED", "CANCELLED"},
    "CAPTURED": {"PARTIALLY_REFUNDED", "REFUNDED"},
    "PARTIALLY_REFUNDED": {"PARTIALLY_REFUNDED", "REFUNDED"},
    "FAILED": set(),
    "EXPIRED": set(),
    "CANCELLED": set(),
    "REFUNDED": set(),
}


def _q2(val: object) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PaymentGatewayService:
    """Transactional payment orchestrator with strict state machine, concurrency locks & idempotency."""

    @staticmethod
    def transition_payment_status(payment: Payment, target_status: str) -> None:
        current = payment.status
        if current == target_status:
            return
        allowed = ALLOWED_PAYMENT_TRANSITIONS.get(current, set())
        if target_status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Invalid payment transition from '{current}' to '{target_status}'.",
            )
        payment.status = target_status

    @staticmethod
    def _next_payment_ref(db: Session) -> str:
        prefix = datetime.now(timezone.utc).strftime("PAY-%Y%m%d")
        for _ in range(5):
            cand = f"{prefix}-{secrets.randbelow(900000) + 100000}"
            if not db.query(Payment.id).filter(Payment.payment_ref == cand).first():
                return cand
        raise HTTPException(status_code=500, detail="Failed to allocate payment reference.")

    @staticmethod
    def _assert_parcel_access(parcel: Parcel, actor: User) -> None:
        if actor.role == UserRole.SUPER_ADMIN:
            return
        if actor.role == UserRole.CUSTOMER:
            if parcel.customer_id != actor.id:
                raise HTTPException(status_code=403, detail="Access denied for another customer's parcel.")
            return
        if actor.organization_id and parcel.booking_organization_id not in (actor.organization_id, None):
            if parcel.current_owner_organization_id != actor.organization_id:
                raise HTTPException(status_code=403, detail="Cross-organization payment access denied.")

    @staticmethod
    def create_payment_order(
        db: Session,
        actor: User,
        data: PaymentCreateOrderRequest,
    ) -> Payment:
        if data.idempotency_key:
            existing = db.query(Payment).filter(Payment.idempotency_key == data.idempotency_key).first()
            if existing:
                return existing

        parcel = db.query(Parcel).filter(Parcel.id == data.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found.")
        PaymentGatewayService._assert_parcel_access(parcel, actor)

        if parcel.payment_status == PaymentStatus.PAID:
            existing_paid = (
                db.query(Payment)
                .filter(Payment.parcel_id == parcel.id, Payment.status.in_(["CAPTURED", "AUTHORIZED"]))
                .order_by(Payment.id.desc())
                .first()
            )
            if existing_paid:
                return existing_paid
            raise HTTPException(status_code=409, detail="Parcel shipping charge has already been paid.")

        expected_amount = _q2(parcel.total_charge)
        if expected_amount <= Decimal("0.00"):
            raise HTTPException(status_code=400, detail="Parcel shipping amount must be positive.")

        adapter = get_payment_provider(data.provider, data.payment_method)
        PaymentCircuitBreaker.ensure_open_allowed(db, adapter.name)
        payment_ref = PaymentGatewayService._next_payment_ref(db)

        try:
            order = adapter.create_order(
                payment_ref=payment_ref,
                amount=expected_amount,
                currency=settings.DEFAULT_CURRENCY,
                notes={"parcel_id": parcel.id, "tracking_number": parcel.tracking_number},
            )
            PaymentCircuitBreaker.record_success(db, adapter.name)
        except HTTPException as exc:
            PaymentCircuitBreaker.record_failure(db, adapter.name, str(exc.detail))
            db.commit()
            raise
        except Exception as exc:
            PaymentCircuitBreaker.record_failure(db, adapter.name, str(exc))
            db.commit()
            raise HTTPException(status_code=502, detail=f"Payment provider error: {exc}")

        now = datetime.now(timezone.utc)
        payment = Payment(
            payment_ref=payment_ref,
            parcel_id=parcel.id,
            quotation_id=data.quotation_id or parcel.quotation_id,
            organization_id=parcel.booking_organization_id or actor.organization_id or 1,
            customer_id=parcel.customer_id or actor.id,
            provider=adapter.name,
            payment_method=data.payment_method,
            currency=settings.DEFAULT_CURRENCY,
            expected_amount=expected_amount,
            provider_order_id=order.provider_order_id,
            status=order.status,
            checkout_url=order.checkout_url,
            idempotency_key=data.idempotency_key,
            is_demo=bool(parcel.is_demo or adapter.name == "DEMO"),
            expires_at=now + timedelta(minutes=30),
        )
        db.add(payment)
        db.flush()

        db.add(
            PaymentAttempt(
                payment_id=payment.id,
                attempt_number=1,
                provider=adapter.name,
                payment_method=data.payment_method,
                amount=expected_amount,
                currency=settings.DEFAULT_CURRENCY,
                status=order.status,
                provider_reference=order.provider_order_id,
                raw_status="order_created",
            )
        )

        record_audit_log(
            db,
            action="FINANCE_PAYMENT_ORDER_CREATED",
            resource_type="PAYMENT",
            resource_id=payment.id,
            actor=actor,
            organization_id=payment.organization_id,
            details={
                "payment_ref": payment.payment_ref,
                "provider": payment.provider,
                "expected_amount": str(expected_amount),
                "parcel_id": parcel.id,
            },
        )
        db.commit()
        db.refresh(payment)
        return payment

    @staticmethod
    def _post_capture_side_effects(
        db: Session,
        payment: Payment,
        parcel: Parcel,
        actor: Optional[User],
    ) -> None:
        """Finalize parcel payment state, release held dispatch, generate invoice & post ledger without auto-pickup/delivery."""
        from app.services.finance.invoice_service import InvoiceService
        from app.services.finance.ledger_service import LedgerService

        now = datetime.now(timezone.utc)
        parcel.payment_status = PaymentStatus.PAID
        parcel.payment_method = payment.payment_method
        parcel.transaction_reference = payment.provider_payment_id or payment.payment_ref
        parcel.paid_at = now

        release_dispatch = False
        if parcel.dispatch_held_for_payment:
            parcel.dispatch_held_for_payment = False
            release_dispatch = True

        LedgerService.post_payment_capture(db, payment=payment, parcel=parcel, actor=actor)
        InvoiceService.ensure_invoice_for_parcel(
            db,
            parcel=parcel,
            payment_method=payment.payment_method,
            payment_reference=payment.provider_payment_id or payment.payment_ref,
            paid=True,
        )

        OutboxService.enqueue(
            db,
            event_type="PAYMENT_CAPTURED",
            aggregate_type="PAYMENT",
            aggregate_id=str(payment.id),
            organization_id=payment.organization_id,
            branch_id=parcel.origin_branch_id,
            target_user_id=parcel.customer_id,
            tracking_number=parcel.tracking_number,
            actor_user_id=actor.id if actor else None,
            idempotency_key=f"payment_captured:{payment.id}",
            payload={
                "payment_ref": payment.payment_ref,
                "parcel_id": parcel.id,
                "tracking_number": parcel.tracking_number,
                "amount_inr": str(payment.captured_amount),
                "provider": payment.provider,
            },
            enqueue_notification_job=True,
        )

        if release_dispatch:
            from app.services.gpfd.dispatch_service import DispatchService

            pol = DispatchService.get_effective_policy(db, parcel.booking_organization_id)
            auto_enabled = bool(pol and pol.auto_dispatch_enabled) or (
                not settings.is_manual_mode and settings.AUTO_PICKUP_ASSIGNMENT_ENABLED
            )
            if auto_enabled:
                DispatchService.enqueue_for_parcel(
                    db=db,
                    parcel=parcel,
                    idempotency_key=f"parcel:{parcel.id}:PICKUP",
                    commit=False,
                )

    @staticmethod
    def verify_and_capture_payment(
        db: Session,
        payment_id: int,
        actor: User,
        data: PaymentVerifyRequest,
    ) -> Payment:
        q = db.query(Payment).filter(Payment.id == payment_id)
        if db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update()
        payment = q.first()
        if not payment:
            raise HTTPException(status_code=404, detail="Payment order not found.")

        parcel = db.query(Parcel).filter(Parcel.id == payment.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Linked parcel not found.")
        PaymentGatewayService._assert_parcel_access(parcel, actor)

        if payment.status == "CAPTURED":
            return payment

        if data.currency.upper() != payment.currency:
            raise HTTPException(status_code=400, detail=f"Currency mismatch: expected {payment.currency}.")

        paid_amt = _q2(data.amount if data.amount is not None else payment.expected_amount)
        if abs(paid_amt - _q2(payment.expected_amount)) > Decimal("0.01"):
            raise HTTPException(
                status_code=400,
                detail=f"Payment amount mismatch: expected {payment.expected_amount}, got {paid_amt}.",
            )

        adapter = get_payment_provider(payment.provider, payment.payment_method)
        result = adapter.verify_payment(
            provider_order_id=payment.provider_order_id or payment.payment_ref,
            provider_payment_id=data.provider_payment_id,
            provider_signature=data.provider_signature,
            simulate_outcome=data.simulate_outcome,
            failure_reason=data.failure_reason,
        )

        attempt_num = db.query(PaymentAttempt).filter(PaymentAttempt.payment_id == payment.id).count() + 1
        db.add(
            PaymentAttempt(
                payment_id=payment.id,
                attempt_number=attempt_num,
                provider=payment.provider,
                payment_method=payment.payment_method,
                amount=paid_amt,
                currency=payment.currency,
                status=result.status,
                provider_reference=result.provider_payment_id,
                error_message=result.error_message,
                raw_status=result.raw_status,
            )
        )

        PaymentGatewayService.transition_payment_status(payment, result.status)
        now = datetime.now(timezone.utc)
        payment.provider_payment_id = result.provider_payment_id or payment.provider_payment_id

        if result.status == "AUTHORIZED":
            payment.authorized_amount = paid_amt
            payment.authorized_at = now
        elif result.status == "CAPTURED":
            payment.authorized_amount = paid_amt
            payment.captured_amount = paid_amt
            payment.authorized_at = payment.authorized_at or now
            payment.captured_at = now
            PaymentGatewayService._post_capture_side_effects(db, payment, parcel, actor)
        elif result.status in {"FAILED", "CANCELLED"}:
            payment.failure_reason = result.error_message
            parcel.payment_status = PaymentStatus.FAILED if result.status == "FAILED" else PaymentStatus.CANCELLED
            OutboxService.enqueue(
                db,
                event_type="PAYMENT_FAILED",
                aggregate_type="PAYMENT",
                aggregate_id=str(payment.id),
                organization_id=payment.organization_id,
                branch_id=parcel.origin_branch_id,
                target_user_id=parcel.customer_id,
                tracking_number=parcel.tracking_number,
                actor_user_id=actor.id,
                idempotency_key=f"payment_failed:{payment.id}:{attempt_num}",
                payload={"payment_ref": payment.payment_ref, "reason": result.error_message or result.status},
                enqueue_notification_job=True,
            )

        record_audit_log(
            db,
            action=f"FINANCE_PAYMENT_{result.status}",
            resource_type="PAYMENT",
            resource_id=payment.id,
            actor=actor,
            organization_id=payment.organization_id,
            details={"payment_ref": payment.payment_ref, "amount": str(paid_amt), "status": payment.status},
        )
        db.commit()
        db.refresh(payment)
        return payment

    @staticmethod
    def process_webhook(
        db: Session,
        provider_name: str,
        raw_body: bytes,
        signature: Optional[str],
    ) -> Tuple[PaymentProviderEvent, Optional[Payment]]:
        """Process signed payment provider webhooks with strict HMAC validation & atomic replay deduplication."""
        provider_upper = provider_name.strip().upper()
        adapter = get_payment_provider(provider_upper, "ONLINE")
        if not adapter.verify_webhook_signature(raw_body=raw_body, signature=signature):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature.")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=400, detail="Malformed webhook JSON payload.")

        external_event_id = str(payload.get("event_id") or payload.get("id") or "").strip()
        if not external_event_id:
            raise HTTPException(status_code=400, detail="Webhook missing mandatory external event ID.")
        event_type = str(payload.get("event") or payload.get("event_type") or "payment.captured")
        payload_sha = hashlib.sha256(raw_body).hexdigest()

        # Idempotent replay check before mutation
        existing_evt = (
            db.query(PaymentProviderEvent)
            .filter(
                PaymentProviderEvent.provider == provider_upper,
                PaymentProviderEvent.external_event_id == external_event_id,
            )
            .first()
        )
        if existing_evt:
            return existing_evt, None

        evt = PaymentProviderEvent(
            provider=provider_upper,
            external_event_id=external_event_id,
            event_type=event_type,
            signature_valid=True,
            payload_sha256=payload_sha,
            payload_json=raw_body.decode("utf-8"),
            processing_status="RECEIVED",
        )
        db.add(evt)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            existing = (
                db.query(PaymentProviderEvent)
                .filter(
                    PaymentProviderEvent.provider == provider_upper,
                    PaymentProviderEvent.external_event_id == external_event_id,
                )
                .first()
            )
            return existing, None

        order_id = payload.get("provider_order_id") or (
            payload.get("payload", {}).get("payment", {}).get("entity", {}).get("order_id")
        )
        pay_id = payload.get("provider_payment_id") or (
            payload.get("payload", {}).get("payment", {}).get("entity", {}).get("id")
        )
        q = db.query(Payment)
        if order_id:
            q = q.filter(Payment.provider_order_id == order_id)
        elif payload.get("payment_ref"):
            q = q.filter(Payment.payment_ref == payload["payment_ref"])
        else:
            q = q.filter(Payment.id == -1)

        if db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update()
        payment = q.first()

        if not payment:
            evt.processing_status = "FAILED"
            evt.error_message = "No matching Payment order found."
            evt.processed_at = datetime.now(timezone.utc)
            db.commit()
            return evt, None

        evt.payment_id = payment.id
        target = "CAPTURED" if "captured" in event_type.lower() else ("FAILED" if "failed" in event_type.lower() else "AUTHORIZED")
        if payment.status == "CAPTURED" and target == "CAPTURED":
            evt.processing_status = "IGNORED_DUPLICATE"
            evt.processed_at = datetime.now(timezone.utc)
            db.commit()
            return evt, payment

        parcel = db.query(Parcel).filter(Parcel.id == payment.parcel_id).first()
        PaymentGatewayService.transition_payment_status(payment, target)
        now = datetime.now(timezone.utc)
        if pay_id:
            payment.provider_payment_id = str(pay_id)
        if target == "CAPTURED":
            payment.authorized_amount = payment.expected_amount
            payment.captured_amount = payment.expected_amount
            payment.authorized_at = payment.authorized_at or now
            payment.captured_at = now
            if parcel:
                PaymentGatewayService._post_capture_side_effects(db, payment, parcel, actor=None)
        elif target == "FAILED":
            payment.failure_reason = str(payload.get("failure_reason") or "Webhook failure event")
            if parcel and parcel.payment_status != PaymentStatus.PAID:
                parcel.payment_status = PaymentStatus.FAILED

        evt.processing_status = "PROCESSED"
        evt.processed_at = now
        db.commit()
        db.refresh(evt)
        db.refresh(payment)
        return evt, payment
