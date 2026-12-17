"""Standardized versioned operational domain events mapped to existing LogiFlows state machine transitions."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Dict, Optional
import uuid

from app.models.enums import ParcelStatus

EVENT_SCHEMA_VERSION = "1.0"

DOMAIN_EVENT_TYPES = frozenset(
    {
        "PARCEL_BOOKED",
        "BOOKING_APPROVED",
        "DISPATCH_SEARCH_STARTED",
        "DISPATCH_OFFER_CREATED",
        "DISPATCH_OFFER_ACCEPTED",
        "DISPATCH_OFFER_DECLINED",
        "ASSIGNMENT_CONFIRMED",
        "DISPATCH_ESCALATED",
        "PICKUP_NAVIGATION_STARTED",
        "PICKUP_ARRIVAL_CONFIRMED",
        "PICKUP_QR_VERIFIED",
        "PARCEL_PICKED_UP",
        "TRANSPORT_TO_BRANCH_STARTED",
        "ORIGIN_BRANCH_RECEIVED",
        "PARCEL_SORTED",
        "MANIFEST_CREATED",
        "PARCEL_LOADED",
        "LINEHAUL_DEPARTED",
        "DESTINATION_BRANCH_ARRIVED",
        "DESTINATION_BRANCH_RECEIVED",
        "LAST_MILE_ASSIGNED",
        "OUT_FOR_DELIVERY",
        "RECEIVER_QR_VERIFIED",
        "DELIVERY_OTP_VERIFIED",
        "SIGNATURE_CAPTURED",
        "PARCEL_DELIVERED",
        "ETA_UPDATED",
        "DELAY_RISK_DETECTED",
        "DELIVERY_FAILED",
        "RETURN_INITIATED",
        "QUOTATION_ACCEPTED",
        "PAYMENT_CAPTURED",
        "PAYMENT_FAILED",
        "CASH_COLLECTED",
        "COD_COLLECTED",
        "COD_REMITTED",
        "INVOICE_GENERATED",
        "REFUND_REQUESTED",
        "REFUND_COMPLETED",
        "COMPANY_SETTLEMENT_CREATED",
        "COMPANY_SETTLEMENT_SETTLED",
        "RECONCILIATION_DISCREPANCY",
        "EXPENSE_RECORDED",
        "JOURNEY_PLANNED",
        "JOURNEY_REPLANNED",
        "PICKUP_OTP_VERIFIED",
        "HUB_RECEIVED",
        "BATCH_CREATED",
        "BATCH_DISPATCHED",
        "VEHICLE_RESERVED",
        "RETURN_JOURNEY_PLANNED",
        "DISPATCH_OFFER_EXPIRED",
    }
)

STATE_TO_DOMAIN_EVENT: Dict[ParcelStatus, str] = {
    ParcelStatus.BOOKED: "PARCEL_BOOKED",
    ParcelStatus.PICKUP_SCHEDULED: "ASSIGNMENT_CONFIRMED",
    ParcelStatus.PICKED_UP: "PARCEL_PICKED_UP",
    ParcelStatus.AT_ORIGIN_BRANCH: "ORIGIN_BRANCH_RECEIVED",
    ParcelStatus.SORTED: "PARCEL_SORTED",
    ParcelStatus.AT_ORIGIN_HUB: "ORIGIN_BRANCH_RECEIVED",
    ParcelStatus.IN_TRANSIT: "LINEHAUL_DEPARTED",
    ParcelStatus.AT_DESTINATION_HUB: "DESTINATION_BRANCH_ARRIVED",
    ParcelStatus.AT_DESTINATION_BRANCH: "DESTINATION_BRANCH_RECEIVED",
    ParcelStatus.OUT_FOR_DELIVERY: "OUT_FOR_DELIVERY",
    ParcelStatus.DELIVERED: "PARCEL_DELIVERED",
    ParcelStatus.DELIVERY_FAILED: "DELIVERY_FAILED",
    ParcelStatus.PICKUP_FAILED: "DELIVERY_FAILED",
    ParcelStatus.RETURN_TO_ORIGIN: "RETURN_INITIATED",
    ParcelStatus.RETURN_IN_TRANSIT: "RETURN_INITIATED",
}

SENSITIVE_KEYS = {
    "otp",
    "otp_code",
    "otp_digest",
    "password",
    "hashed_password",
    "secret",
    "token",
    "api_key",
    "sender_phone",
    "receiver_phone",
    "sender_email",
    "receiver_email",
    "signature_data",
}


def sanitize_event_payload(payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Strip secrets, OTP values, and raw contact PII before emitting domain outbox payloads."""
    if not payload:
        return {}
    clean: Dict[str, Any] = {}
    for k, v in payload.items():
        if str(k).lower() in SENSITIVE_KEYS:
            continue
        if isinstance(v, dict):
            clean[k] = sanitize_event_payload(v)
        elif isinstance(v, str) and re.search(r"\bOTP\b", v, re.IGNORECASE) and re.search(r"\b\d{4,8}\b", v):
            clean[k] = "[REDACTED_OTP_TEXT]"
        else:
            clean[k] = v
    return clean


def build_domain_event_envelope(
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str | int,
    organization_id: Optional[int] = None,
    branch_id: Optional[int] = None,
    actor_user_id: Optional[int] = None,
    correlation_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
    event_id: Optional[str] = None,
    occurred_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build a versioned, sanitized domain event contract suitable for outbox & SSE delivery."""
    evt_id = event_id or f"evt_{uuid.uuid4().hex}"
    ts = (occurred_at or datetime.now(timezone.utc)).isoformat()
    return {
        "event_id": evt_id,
        "event_type": event_type,
        "schema_version": EVENT_SCHEMA_VERSION,
        "aggregate_type": aggregate_type,
        "aggregate_id": str(aggregate_id),
        "organization_id": organization_id,
        "branch_id": branch_id,
        "timestamp": ts,
        "correlation_id": correlation_id or evt_id,
        "actor_user_id": actor_user_id,
        "idempotency_key": idempotency_key,
        "payload": sanitize_event_payload(payload),
    }
