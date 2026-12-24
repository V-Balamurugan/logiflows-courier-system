"""Replaceable payment provider adapters with Razorpay official HMAC-SHA256 contracts, sandbox isolation & circuit breakers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import secrets
from typing import Any, Dict, Optional
import httpx
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.finance import PaymentProviderHealth


@dataclass
class ProviderOrderResult:
    provider: str
    provider_order_id: str
    status: str
    checkout_url: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


@dataclass
class ProviderVerifyResult:
    provider_payment_id: str
    status: str  # AUTHORIZED, CAPTURED, FAILED, CANCELLED
    signature_valid: bool
    raw_status: str
    error_message: Optional[str] = None


@dataclass
class ProviderRefundResult:
    provider_refund_id: str
    status: str  # COMPLETED, PROCESSING, FAILED
    error_message: Optional[str] = None


class PaymentCircuitBreaker:
    """Persistent PostgreSQL/SQLite circuit breaker tracking per-provider health."""

    @staticmethod
    def ensure_open_allowed(db: Session, provider: str) -> PaymentProviderHealth:
        row = db.query(PaymentProviderHealth).filter(PaymentProviderHealth.provider == provider).first()
        if not row:
            row = PaymentProviderHealth(provider=provider, consecutive_failures=0)
            db.add(row)
            db.flush()
        now = datetime.now(timezone.utc)
        if row.circuit_open_until is not None:
            open_until = (
                row.circuit_open_until.replace(tzinfo=timezone.utc)
                if row.circuit_open_until.tzinfo is None
                else row.circuit_open_until
            )
            if open_until > now:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Payment provider '{provider}' circuit breaker is open until {open_until.isoformat()}.",
                )
        return row

    @staticmethod
    def record_success(db: Session, provider: str) -> None:
        row = db.query(PaymentProviderHealth).filter(PaymentProviderHealth.provider == provider).first()
        if not row:
            row = PaymentProviderHealth(provider=provider)
            db.add(row)
        row.consecutive_failures = 0
        row.circuit_open_until = None
        row.last_success_at = datetime.now(timezone.utc)

    @staticmethod
    def record_failure(db: Session, provider: str, error_msg: str) -> None:
        row = db.query(PaymentProviderHealth).filter(PaymentProviderHealth.provider == provider).first()
        if not row:
            row = PaymentProviderHealth(provider=provider, consecutive_failures=0)
            db.add(row)
        row.consecutive_failures = int(row.consecutive_failures or 0) + 1
        row.last_error = (error_msg or "")[:500]
        row.last_failure_at = datetime.now(timezone.utc)
        if row.consecutive_failures >= int(settings.PAYMENT_CIRCUIT_BREAKER_THRESHOLD):
            row.circuit_open_until = datetime.now(timezone.utc) + timedelta(
                seconds=int(settings.PAYMENT_CIRCUIT_COOLDOWN_SECONDS)
            )


class BasePaymentProvider(ABC):
    name: str

    @abstractmethod
    def create_order(self, *, payment_ref: str, amount: Decimal, currency: str, notes: Dict[str, Any]) -> ProviderOrderResult:
        ...

    @abstractmethod
    def verify_payment(
        self,
        *,
        provider_order_id: str,
        provider_payment_id: Optional[str],
        provider_signature: Optional[str],
        simulate_outcome: Optional[str] = None,
        failure_reason: Optional[str] = None,
    ) -> ProviderVerifyResult:
        ...

    @abstractmethod
    def verify_webhook_signature(self, *, raw_body: bytes, signature: Optional[str]) -> bool:
        ...

    @abstractmethod
    def initiate_refund(self, *, provider_payment_id: str, amount: Decimal, currency: str, refund_ref: str) -> ProviderRefundResult:
        ...


class DemoPaymentProvider(BasePaymentProvider):
    """Sandbox-only payment adapter strictly disabled in production."""

    name = "DEMO"
    SANDBOX_SECRET = "logiflows-nonprod-sandbox-hmac-key"

    def _assert_sandbox_allowed(self) -> None:
        if settings.is_production or not settings.payment_sandbox_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="DemoPaymentProvider is disabled in production or when PAYMENT_SANDBOX_ENABLED=false.",
            )

    def create_order(self, *, payment_ref: str, amount: Decimal, currency: str, notes: Dict[str, Any]) -> ProviderOrderResult:
        self._assert_sandbox_allowed()
        order_id = f"demo_ord_{secrets.token_hex(8)}"
        return ProviderOrderResult(
            provider=self.name,
            provider_order_id=order_id,
            status="PENDING",
            checkout_url=f"/finance/sandbox-checkout/{order_id}",
            metadata={
                "sandbox": True,
                "simulated": True,
                "test_transaction": True,
                "label": "TEST_TRANSACTION",
                "amount": str(amount),
                "currency": currency,
            },
        )

    @classmethod
    def sign_sandbox_payload(cls, raw_body: bytes) -> str:
        return hmac.new(cls.SANDBOX_SECRET.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()

    def verify_payment(
        self,
        *,
        provider_order_id: str,
        provider_payment_id: Optional[str],
        provider_signature: Optional[str],
        simulate_outcome: Optional[str] = None,
        failure_reason: Optional[str] = None,
    ) -> ProviderVerifyResult:
        self._assert_sandbox_allowed()
        outcome = (simulate_outcome or "CAPTURED").upper()
        pay_id = provider_payment_id or f"demo_pay_{secrets.token_hex(8)}"
        if provider_signature:
            expected_sig = hmac.new(
                self.SANDBOX_SECRET.encode("utf-8"),
                f"{provider_order_id}|{pay_id}".encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(expected_sig, provider_signature):
                return ProviderVerifyResult(
                    provider_payment_id=pay_id,
                    status="FAILED",
                    signature_valid=False,
                    raw_status="signature_mismatch",
                    error_message="Invalid sandbox payment signature.",
                )
        if outcome == "FAILED":
            return ProviderVerifyResult(
                provider_payment_id=pay_id,
                status="FAILED",
                signature_valid=True,
                raw_status="failed",
                error_message=failure_reason or "Simulated payment failure.",
            )
        if outcome == "CANCELLED":
            return ProviderVerifyResult(
                provider_payment_id=pay_id,
                status="CANCELLED",
                signature_valid=True,
                raw_status="cancelled",
                error_message=failure_reason or "Customer cancelled payment.",
            )
        if outcome == "AUTHORIZED":
            return ProviderVerifyResult(
                provider_payment_id=pay_id,
                status="AUTHORIZED",
                signature_valid=True,
                raw_status="authorized",
            )
        return ProviderVerifyResult(
            provider_payment_id=pay_id,
            status="CAPTURED",
            signature_valid=True,
            raw_status="captured",
        )

    def verify_webhook_signature(self, *, raw_body: bytes, signature: Optional[str]) -> bool:
        self._assert_sandbox_allowed()
        if not signature:
            return False
        expected = self.sign_sandbox_payload(raw_body)
        return hmac.compare_digest(expected, signature.strip())

    def initiate_refund(self, *, provider_payment_id: str, amount: Decimal, currency: str, refund_ref: str) -> ProviderRefundResult:
        self._assert_sandbox_allowed()
        return ProviderRefundResult(
            provider_refund_id=f"demo_rfnd_{secrets.token_hex(6)}",
            status="COMPLETED",
        )


class RazorpayPaymentProvider(BasePaymentProvider):
    """Official Razorpay Orders & HMAC-SHA256 verification adapter; disabled unless credentials are configured."""

    name = "RAZORPAY"
    BASE_URL = "https://api.razorpay.com/v1"

    def _require_configured(self) -> None:
        if not settings.RAZORPAY_ENABLED or not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Razorpay payment gateway is disabled or missing credentials.",
            )

    def create_order(self, *, payment_ref: str, amount: Decimal, currency: str, notes: Dict[str, Any]) -> ProviderOrderResult:
        self._require_configured()
        amount_paise = int((amount * Decimal("100")).quantize(Decimal("1")))
        payload = {
            "amount": amount_paise,
            "currency": currency,
            "receipt": payment_ref[:40],
            "notes": {str(k): str(v) for k, v in notes.items()},
        }
        timeout = float(settings.PAYMENT_PROVIDER_TIMEOUT_SECONDS)
        last_err = None
        for _ in range(2):
            try:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(
                        f"{self.BASE_URL}/orders",
                        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                        json=payload,
                    )
                if resp.status_code in (200, 201):
                    body = resp.json()
                    return ProviderOrderResult(
                        provider=self.name,
                        provider_order_id=body["id"],
                        status="PENDING",
                        metadata={"status": body.get("status"), "amount": body.get("amount")},
                    )
                last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
                if resp.status_code < 500:
                    break
            except Exception as exc:
                last_err = str(exc)
        raise HTTPException(status_code=502, detail=f"Razorpay order creation failed: {last_err}")

    def verify_payment(
        self,
        *,
        provider_order_id: str,
        provider_payment_id: Optional[str],
        provider_signature: Optional[str],
        simulate_outcome: Optional[str] = None,
        failure_reason: Optional[str] = None,
    ) -> ProviderVerifyResult:
        self._require_configured()
        if not provider_payment_id or not provider_signature:
            return ProviderVerifyResult(
                provider_payment_id=provider_payment_id or "",
                status="FAILED",
                signature_valid=False,
                raw_status="missing_signature",
                error_message="Razorpay payment verification requires payment_id and HMAC signature.",
            )
        message = f"{provider_order_id}|{provider_payment_id}".encode("utf-8")
        expected = hmac.new(settings.RAZORPAY_KEY_SECRET.encode("utf-8"), message, hashlib.sha256).hexdigest()
        valid = hmac.compare_digest(expected, provider_signature.strip())
        if not valid:
            return ProviderVerifyResult(
                provider_payment_id=provider_payment_id,
                status="FAILED",
                signature_valid=False,
                raw_status="invalid_signature",
                error_message="Razorpay checkout signature verification failed.",
            )
        return ProviderVerifyResult(
            provider_payment_id=provider_payment_id,
            status="CAPTURED",
            signature_valid=True,
            raw_status="captured",
        )

    def verify_webhook_signature(self, *, raw_body: bytes, signature: Optional[str]) -> bool:
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        if not secret or not signature:
            return False
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature.strip())

    def initiate_refund(self, *, provider_payment_id: str, amount: Decimal, currency: str, refund_ref: str) -> ProviderRefundResult:
        self._require_configured()
        amount_paise = int((amount * Decimal("100")).quantize(Decimal("1")))
        timeout = float(settings.PAYMENT_PROVIDER_TIMEOUT_SECONDS)
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    f"{self.BASE_URL}/payments/{provider_payment_id}/refund",
                    auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                    json={"amount": amount_paise, "notes": {"refund_ref": refund_ref}},
                )
            if resp.status_code in (200, 201):
                body = resp.json()
                return ProviderRefundResult(provider_refund_id=body.get("id", refund_ref), status="COMPLETED")
            return ProviderRefundResult(provider_refund_id="", status="FAILED", error_message=resp.text[:300])
        except Exception as exc:
            return ProviderRefundResult(provider_refund_id="", status="FAILED", error_message=str(exc)[:300])


class CashPaymentProvider(BasePaymentProvider):
    """Offline courier cash collection adapter (Cash at Pickup / Cash on Delivery)."""

    name = "CASH"

    def create_order(self, *, payment_ref: str, amount: Decimal, currency: str, notes: Dict[str, Any]) -> ProviderOrderResult:
        return ProviderOrderResult(
            provider=self.name,
            provider_order_id=f"cash_ord_{payment_ref}",
            status="PENDING",
            metadata={"offline_collection": True},
        )

    def verify_payment(
        self,
        *,
        provider_order_id: str,
        provider_payment_id: Optional[str],
        provider_signature: Optional[str],
        simulate_outcome: Optional[str] = None,
        failure_reason: Optional[str] = None,
    ) -> ProviderVerifyResult:
        return ProviderVerifyResult(
            provider_payment_id=provider_payment_id or f"cash_rcpt_{secrets.token_hex(6)}",
            status="CAPTURED",
            signature_valid=True,
            raw_status="cash_collected",
        )

    def verify_webhook_signature(self, *, raw_body: bytes, signature: Optional[str]) -> bool:
        return False

    def initiate_refund(self, *, provider_payment_id: str, amount: Decimal, currency: str, refund_ref: str) -> ProviderRefundResult:
        return ProviderRefundResult(provider_refund_id=f"cash_refund_{refund_ref}", status="COMPLETED")


class CorporateCreditProvider(BasePaymentProvider):
    """Corporate credit account adapter recording receivable obligation pending statement settlement."""

    name = "CORPORATE_CREDIT"

    def create_order(self, *, payment_ref: str, amount: Decimal, currency: str, notes: Dict[str, Any]) -> ProviderOrderResult:
        return ProviderOrderResult(
            provider=self.name,
            provider_order_id=f"corp_ord_{payment_ref}",
            status="AUTHORIZED",
            metadata={"credit_account": True},
        )

    def verify_payment(
        self,
        *,
        provider_order_id: str,
        provider_payment_id: Optional[str],
        provider_signature: Optional[str],
        simulate_outcome: Optional[str] = None,
        failure_reason: Optional[str] = None,
    ) -> ProviderVerifyResult:
        return ProviderVerifyResult(
            provider_payment_id=provider_payment_id or f"corp_tx_{secrets.token_hex(6)}",
            status="CAPTURED",
            signature_valid=True,
            raw_status="corporate_credit_authorized",
        )

    def verify_webhook_signature(self, *, raw_body: bytes, signature: Optional[str]) -> bool:
        return False

    def initiate_refund(self, *, provider_payment_id: str, amount: Decimal, currency: str, refund_ref: str) -> ProviderRefundResult:
        return ProviderRefundResult(provider_refund_id=f"corp_cn_{refund_ref}", status="COMPLETED")


def get_payment_provider(name: Optional[str], payment_method: str) -> BasePaymentProvider:
    if name:
        upper = name.strip().upper()
    elif payment_method in {"CASH_ON_PICKUP", "CASH_ON_DELIVERY", "COD"}:
        upper = "CASH"
    elif payment_method == "CORPORATE_CREDIT":
        upper = "CORPORATE_CREDIT"
    elif settings.RAZORPAY_ENABLED:
        upper = "RAZORPAY"
    else:
        upper = "DEMO"

    providers: Dict[str, BasePaymentProvider] = {
        "DEMO": DemoPaymentProvider(),
        "RAZORPAY": RazorpayPaymentProvider(),
        "CASH": CashPaymentProvider(),
        "CORPORATE_CREDIT": CorporateCreditProvider(),
    }
    adapter = providers.get(upper)
    if not adapter:
        raise HTTPException(status_code=400, detail=f"Unsupported payment provider '{upper}'.")
    return adapter
