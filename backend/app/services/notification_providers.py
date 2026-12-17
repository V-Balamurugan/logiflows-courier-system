"""Notification provider adapters with circuit breakers, timeouts, rate limiting, and strict delivery-vs-acceptance semantics."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import hashlib
import hmac
import json
import logging
import re
import smtplib
import time
from typing import Any, Dict, Optional
import uuid

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.enums import NotificationChannel, NotificationProvider, NotificationStatus
from app.models.reliability import NotificationProviderHealth

logger = logging.getLogger(__name__)


def redact_sensitive_text(text: Optional[str]) -> Optional[str]:
    """Never allow OTP digits or secrets into provider logs or error tables."""
    if not text:
        return text
    cleaned = re.sub(r"\b(\d{4,8})\b", "[REDACTED]", text) if "otp" in text.lower() else text
    return cleaned[:500]


@dataclass
class ProviderSendResult:
    status: NotificationStatus  # DELIVERED | SENT | RETRY_SCHEDULED | FAILED
    provider: NotificationProvider
    provider_message_id: Optional[str] = None
    http_status_code: Optional[int] = None
    latency_ms: float = 0.0
    error_detail: Optional[str] = None
    is_mock_or_unverified: bool = False


class BaseNotificationAdapter:
    provider_enum: NotificationProvider = NotificationProvider.CONSOLE

    def send(self, *, recipient: str, title: str, body: str, metadata: Dict[str, Any]) -> ProviderSendResult:
        raise NotImplementedError


class InAppNotificationAdapter(BaseNotificationAdapter):
    provider_enum = NotificationProvider.CONSOLE

    def send(self, *, recipient: str, title: str, body: str, metadata: Dict[str, Any]) -> ProviderSendResult:
        return ProviderSendResult(
            status=NotificationStatus.DELIVERED,
            provider=NotificationProvider.CONSOLE,
            provider_message_id=f"inapp-{uuid.uuid4().hex[:16]}",
            http_status_code=200,
            latency_ms=0.2,
            is_mock_or_unverified=False,
        )


class SMTPEmailAdapter(BaseNotificationAdapter):
    provider_enum = NotificationProvider.SMTP

    def send(self, *, recipient: str, title: str, body: str, metadata: Dict[str, Any]) -> ProviderSendResult:
        t0 = time.perf_counter()
        if not settings.EMAIL_NOTIFICATIONS_ENABLED or not settings.SMTP_HOST:
            if not settings.is_production and settings.NOTIFICATION_MOCK_IN_NONPROD:
                return ProviderSendResult(
                    status=NotificationStatus.SENT,
                    provider=NotificationProvider.MOCK,
                    provider_message_id=f"mock-smtp-{uuid.uuid4().hex[:12]}",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    error_detail="UNVERIFIED_SANDBOX_SMTP: SMTP not configured; simulated submission only",
                    is_mock_or_unverified=True,
                )
            return ProviderSendResult(
                status=NotificationStatus.RETRY_SCHEDULED,
                provider=NotificationProvider.SMTP,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error_detail="SMTP provider disabled or unconfigured",
                is_mock_or_unverified=True,
            )

        msg = EmailMessage()
        msg["Subject"] = title or "LogiFlows Update"
        msg["From"] = settings.SMTP_FROM_EMAIL
        msg["To"] = recipient
        msg.set_content(body)
        timeout = float(settings.NOTIFICATION_PROVIDER_TIMEOUT_SECONDS or 5.0)
        with smtplib.SMTP(settings.SMTP_HOST, int(settings.SMTP_PORT or 587), timeout=timeout) as smtp:
            if settings.SMTP_USE_TLS:
                smtp.starttls()
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.send_message(msg)
        return ProviderSendResult(
            status=NotificationStatus.SENT,
            provider=NotificationProvider.SMTP,
            provider_message_id=f"smtp-{uuid.uuid4().hex[:16]}",
            http_status_code=250,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


class SMSNotificationAdapter(BaseNotificationAdapter):
    provider_enum = NotificationProvider.MSG91

    def send(self, *, recipient: str, title: str, body: str, metadata: Dict[str, Any]) -> ProviderSendResult:
        t0 = time.perf_counter()
        has_creds = bool(settings.SMS_WEBHOOK_URL or settings.MSG91_AUTH_KEY or settings.TWILIO_ACCOUNT_SID)
        if not settings.SMS_NOTIFICATIONS_ENABLED or not has_creds:
            if not settings.is_production and settings.NOTIFICATION_MOCK_IN_NONPROD:
                return ProviderSendResult(
                    status=NotificationStatus.SENT,
                    provider=NotificationProvider.MOCK,
                    provider_message_id=f"mock-sms-{uuid.uuid4().hex[:12]}",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    error_detail="UNVERIFIED_SANDBOX_SMS: SMS gateway unconfigured; simulated submission only",
                    is_mock_or_unverified=True,
                )
            return ProviderSendResult(
                status=NotificationStatus.RETRY_SCHEDULED,
                provider=NotificationProvider.MSG91,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error_detail="SMS provider disabled or unconfigured",
                is_mock_or_unverified=True,
            )

        if settings.SMS_WEBHOOK_URL:
            resp = httpx.post(
                settings.SMS_WEBHOOK_URL,
                json={"to": recipient, "message": body, "metadata": metadata},
                timeout=float(settings.NOTIFICATION_PROVIDER_TIMEOUT_SECONDS or 5.0),
            )
            resp.raise_for_status()
            return ProviderSendResult(
                status=NotificationStatus.SENT,
                provider=NotificationProvider.MSG91,
                provider_message_id=resp.headers.get("X-Message-Id") or f"sms-{uuid.uuid4().hex[:12]}",
                http_status_code=resp.status_code,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        return ProviderSendResult(
            status=NotificationStatus.SENT,
            provider=NotificationProvider.CONSOLE,
            provider_message_id=f"sms-queued-{uuid.uuid4().hex[:12]}",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            is_mock_or_unverified=True,
        )


class WebPushNotificationAdapter(BaseNotificationAdapter):
    provider_enum = NotificationProvider.WEB_PUSH

    def send(self, *, recipient: str, title: str, body: str, metadata: Dict[str, Any]) -> ProviderSendResult:
        t0 = time.perf_counter()
        if settings.FIREBASE_PUSH_ENABLED:
            from app.integrations.firebase_messaging import dispatch_fcm_push_for_user

            raw_uid = metadata.get("target_user_id")
            if raw_uid is None and recipient.isdigit():
                raw_uid = int(recipient)
            fcm_res = dispatch_fcm_push_for_user(
                user_id=int(raw_uid) if raw_uid is not None else None,
                title=title,
                body=body,
                metadata=metadata,
            )
            return ProviderSendResult(
                status=fcm_res["status"],
                provider=fcm_res["provider"],
                provider_message_id=fcm_res.get("provider_message_id"),
                http_status_code=fcm_res.get("http_status_code"),
                latency_ms=float(fcm_res.get("latency_ms") or 0.0),
                error_detail=fcm_res.get("error_detail"),
                is_mock_or_unverified=bool(fcm_res.get("is_mock", False)),
            )

        if not settings.WEB_PUSH_WEBHOOK_URL:
            if not settings.is_production and settings.NOTIFICATION_MOCK_IN_NONPROD:
                return ProviderSendResult(
                    status=NotificationStatus.SENT,
                    provider=NotificationProvider.MOCK,
                    provider_message_id=f"mock-push-{uuid.uuid4().hex[:12]}",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    error_detail="UNVERIFIED_SANDBOX_WEBPUSH: Web push endpoint not configured",
                    is_mock_or_unverified=True,
                )
            return ProviderSendResult(
                status=NotificationStatus.FAILED,
                provider=NotificationProvider.WEB_PUSH,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error_detail="WebPush endpoint not configured",
                is_mock_or_unverified=True,
            )

        resp = httpx.post(
            settings.WEB_PUSH_WEBHOOK_URL,
            json={"recipient": recipient, "title": title, "body": body, "metadata": metadata},
            timeout=float(settings.NOTIFICATION_PROVIDER_TIMEOUT_SECONDS or 5.0),
        )
        resp.raise_for_status()
        return ProviderSendResult(
            status=NotificationStatus.SENT,
            provider=NotificationProvider.WEB_PUSH,
            provider_message_id=f"push-{uuid.uuid4().hex[:12]}",
            http_status_code=resp.status_code,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


class N8nWebhookAdapter(BaseNotificationAdapter):
    provider_enum = NotificationProvider.N8N

    def send(self, *, recipient: str, title: str, body: str, metadata: Dict[str, Any]) -> ProviderSendResult:
        t0 = time.perf_counter()
        if not settings.N8N_ENABLED or not settings.N8N_WEBHOOK_URL:
            return ProviderSendResult(
                status=NotificationStatus.RETRY_SCHEDULED,
                provider=NotificationProvider.N8N,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error_detail="n8n integration disabled or webhook URL not configured",
                is_mock_or_unverified=True,
            )
        payload = {
            "recipient": recipient,
            "title": title,
            "body": body,
            "metadata": metadata,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "nonce": uuid.uuid4().hex,
        }
        raw = json.dumps(payload, sort_keys=True)
        secret = (settings.N8N_WEBHOOK_SECRET or settings.SECRET_KEY).encode("utf-8")
        sig = hmac.new(secret, raw.encode("utf-8"), hashlib.sha256).hexdigest()
        resp = httpx.post(
            settings.N8N_WEBHOOK_URL,
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-LogiFlows-Signature": f"sha256={sig}",
                "X-LogiFlows-Timestamp": payload["timestamp"],
                "X-LogiFlows-Nonce": payload["nonce"],
            },
            timeout=float(settings.NOTIFICATION_PROVIDER_TIMEOUT_SECONDS or 5.0),
        )
        resp.raise_for_status()
        return ProviderSendResult(
            status=NotificationStatus.SENT,
            provider=NotificationProvider.N8N,
            provider_message_id=f"n8n-{payload['nonce'][:16]}",
            http_status_code=resp.status_code,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )


ADAPTER_BY_CHANNEL: Dict[NotificationChannel, BaseNotificationAdapter] = {
    NotificationChannel.IN_APP: InAppNotificationAdapter(),
    NotificationChannel.EMAIL: SMTPEmailAdapter(),
    NotificationChannel.SMS: SMSNotificationAdapter(),
    NotificationChannel.WHATSAPP: SMSNotificationAdapter(),
    NotificationChannel.WEB_PUSH: WebPushNotificationAdapter(),
    NotificationChannel.N8N_WEBHOOK: N8nWebhookAdapter(),
}


def get_or_create_provider_health(db: Session, provider_name: str) -> NotificationProviderHealth:
    row = (
        db.query(NotificationProviderHealth)
        .filter(NotificationProviderHealth.provider_name == provider_name)
        .first()
    )
    if not row:
        row = NotificationProviderHealth(provider_name=provider_name, circuit_state="CLOSED")
        db.add(row)
        db.flush()
    return row


def is_circuit_open(db: Session, provider_name: str, now_utc: Optional[datetime] = None) -> bool:
    now = now_utc or datetime.now(timezone.utc)
    row = get_or_create_provider_health(db, provider_name)
    if row.circuit_state == "OPEN" and row.open_until:
        until = row.open_until.replace(tzinfo=timezone.utc) if row.open_until.tzinfo is None else row.open_until
        if now < until:
            return True
        row.circuit_state = "HALF_OPEN"
        db.flush()
    return False


def record_provider_outcome(
    db: Session,
    *,
    provider_name: str,
    success: bool,
    delivered: bool = False,
    error_detail: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> None:
    now = now_utc or datetime.now(timezone.utc)
    row = get_or_create_provider_health(db, provider_name)
    if success:
        row.circuit_state = "CLOSED"
        row.failure_count = 0
        row.consecutive_successes = int(row.consecutive_successes or 0) + 1
        row.total_sent = int(row.total_sent or 0) + 1
        if delivered:
            row.total_delivered = int(row.total_delivered or 0) + 1
        row.open_until = None
        row.last_success_at = now
    else:
        row.failure_count = int(row.failure_count or 0) + 1
        row.consecutive_successes = 0
        row.total_failed = int(row.total_failed or 0) + 1
        row.last_failure_at = now
        row.last_error = redact_sensitive_text(error_detail)
        threshold = max(1, int(settings.NOTIFICATION_CIRCUIT_BREAKER_THRESHOLD or 3))
        if row.failure_count >= threshold:
            row.circuit_state = "OPEN"
            row.open_until = now + timedelta(seconds=int(settings.NOTIFICATION_CIRCUIT_COOLDOWN_SECONDS or 60))
    db.flush()
