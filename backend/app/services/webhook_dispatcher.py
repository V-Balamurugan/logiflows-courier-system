"""Signed outbound webhook dispatcher and replay-protected inbound webhook signature verifier."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import json
import logging
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import SessionLocal
from app.models.reliability import WebhookReplayNonce
from app.models.webhook import WebhookDelivery, WebhookEndpoint

logger = logging.getLogger(__name__)


def _is_safe_webhook_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        return False
    if settings.is_production and parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").strip().lower()
    if settings.is_production and host in {"localhost", "127.0.0.1", "0.0.0.0", "169.254.169.254"}:
        return False
    try:
        ip = ipaddress.ip_address(host)
        if settings.is_production and (ip.is_private or ip.is_loopback or ip.is_link_local):
            return False
    except ValueError:
        pass
    return True


class WebhookDispatcher:
    """Delivers signed tenant webhook events outside DB transactions & records delivery logs."""

    @staticmethod
    def dispatch_for_envelope(
        *,
        organization_id: Optional[int],
        event_type: str,
        envelope: Dict[str, Any],
    ) -> int:
        if organization_id is None:
            return 0
        db = SessionLocal()
        try:
            endpoints = (
                db.query(WebhookEndpoint)
                .filter(WebhookEndpoint.organization_id == organization_id, WebhookEndpoint.is_active == True)  # noqa: E712
                .all()
            )
            matching = []
            for ep in endpoints:
                ev_list = {e.strip().upper() for e in str(ep.event_types or "").split(",") if e.strip()}
                if "*" in ev_list or event_type.upper() in ev_list:
                    matching.append((ep.id, ep.url, ep.secret))
        finally:
            db.close()

        if not matching:
            return 0

        raw_payload = json.dumps(envelope, sort_keys=True, default=str)
        ts = datetime.now(timezone.utc).isoformat()
        delivered = 0

        for ep_id, url, secret in matching:
            status_code: Optional[int] = None
            resp_body: Optional[str] = None
            ok = False
            if not _is_safe_webhook_url(url):
                resp_body = "Blocked unsafe webhook destination URL"
            else:
                sig = hmac.new(secret.encode("utf-8"), raw_payload.encode("utf-8"), hashlib.sha256).hexdigest()
                try:
                    resp = httpx.post(
                        url,
                        content=raw_payload,
                        headers={
                            "Content-Type": "application/json",
                            "X-LogiFlows-Event": event_type,
                            "X-LogiFlows-Timestamp": ts,
                            "X-LogiFlows-Signature": f"sha256={sig}",
                        },
                        timeout=5.0,
                    )
                    status_code = resp.status_code
                    resp_body = resp.text[:500]
                    ok = 200 <= resp.status_code < 300
                except Exception as exc:
                    resp_body = str(exc)[:500]

            db2 = SessionLocal()
            try:
                db2.add(
                    WebhookDelivery(
                        webhook_endpoint_id=ep_id,
                        event_type=event_type,
                        payload=raw_payload[:4000],
                        response_status_code=status_code,
                        response_body=resp_body,
                        attempt_count=1,
                        success=ok,
                    )
                )
                db2.commit()
                if ok:
                    delivered += 1
            finally:
                db2.close()

        return delivered

    @staticmethod
    def verify_signed_inbound_webhook(
        db: Session,
        *,
        source: str,
        raw_body: bytes,
        signature_header: Optional[str],
        timestamp_header: Optional[str],
        nonce_header: Optional[str],
        secret: Optional[str] = None,
    ) -> None:
        """Verify HMAC-SHA256 signature, bounded timestamp window (<=300s), and single-use nonce."""
        if not signature_header or not timestamp_header or not nonce_header:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing required webhook security headers (signature, timestamp, nonce).",
            )

        try:
            req_ts = datetime.fromisoformat(timestamp_header.replace("Z", "+00:00"))
            if req_ts.tzinfo is None:
                req_ts = req_ts.replace(tzinfo=timezone.utc)
        except Exception:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook timestamp header.")

        now = datetime.now(timezone.utc)
        if abs((now - req_ts).total_seconds()) > 300:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook timestamp outside allowed window.")

        signing_key = (secret or settings.N8N_WEBHOOK_SECRET or settings.SECRET_KEY).encode("utf-8")
        expected_hex = hmac.new(signing_key, raw_body, hashlib.sha256).hexdigest()
        provided = signature_header.replace("sha256=", "").strip()
        if not hmac.compare_digest(expected_hex, provided):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook HMAC signature.")

        clean_nonce = f"{source.strip().lower()}:{nonce_header.strip()}"
        try:
            with db.begin_nested():
                db.add(
                    WebhookReplayNonce(
                        source=source.strip().lower(),
                        nonce=clean_nonce,
                        expires_at=now + timedelta(minutes=15),
                        created_at=now,
                    )
                )
                db.flush()
        except IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Webhook replay detected: nonce already consumed.",
            )
