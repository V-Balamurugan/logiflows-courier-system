"""Secure HMAC-SHA256 Pickup OTP generation, rate-limited verification, and weight/condition check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.lifecycle import OperationalException
from app.models.parcel import Parcel
from app.models.user import User
from app.services.audit_service import record_audit_log
from app.services.gpfd.presence_service import ensure_utc
from app.services.notification_service import NotificationService
from app.services.outbox_service import OutboxService

PICKUP_OTP_TTL_HOURS = 48
MAX_PICKUP_OTP_ATTEMPTS = 5
PICKUP_OTP_LOCK_MINUTES = 15
PICKUP_WEIGHT_TOLERANCE_KG = 0.25


def _compute_pickup_otp_digest(tracking_number: str, salt: str, otp_code: str) -> str:
    payload = f"PICKUP:{tracking_number.strip().upper()}:{salt}:{otp_code.strip()}"
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


class PickupOtpService:
    """Issues and verifies keyed 6-digit sender Pickup OTP without ever storing or logging plaintext OTPs."""

    @staticmethod
    def issue_pickup_otp(
        db: Session,
        parcel: Parcel,
        *,
        recipient_user: Optional[User] = None,
        force_refresh: bool = False,
        commit: bool = False,
    ) -> Optional[str]:
        """Generate HMAC-hashed pickup OTP on Parcel and notify customer/sender privately."""
        if parcel.pickup_otp_verified_at is not None and not force_refresh:
            return None
        if parcel.pickup_otp_hash and not force_refresh:
            return None

        now = datetime.now(timezone.utc)
        otp_code = f"{secrets.randbelow(900000) + 100000:06d}"
        salt = secrets.token_hex(16)
        ttl_seconds = max(
            30,
            int(getattr(settings, "PICKUP_OTP_EXPIRY_SECONDS", PICKUP_OTP_TTL_HOURS * 3600) or (PICKUP_OTP_TTL_HOURS * 3600)),
        )
        parcel.pickup_otp_salt = salt
        parcel.pickup_otp_hash = _compute_pickup_otp_digest(parcel.tracking_number, salt, otp_code)
        parcel.pickup_otp_expires_at = now + timedelta(seconds=ttl_seconds)
        parcel.pickup_otp_attempts = 0
        parcel.pickup_otp_locked_until = None
        if force_refresh:
            parcel.pickup_otp_verified_at = None

        notify_user = recipient_user
        if notify_user is None and parcel.customer_id:
            notify_user = db.query(User).filter(User.id == parcel.customer_id).first()
        if notify_user is not None:
            NotificationService.send_in_app_to_user(
                db,
                notify_user,
                organization_id=parcel.current_owner_organization_id or parcel.booking_organization_id,
                branch_id=parcel.origin_branch_id,
                parcel_id=parcel.id,
                category="PICKUP_OTP",
                severity="INFO",
                title=f"Pickup Verification Code for {parcel.tracking_number}",
                message_body=(
                    f"Share pickup code {otp_code} with your assigned LogiFlows pickup agent after QR verification "
                    f"at parcel handover."
                ),
                template_id="PICKUP_OTP_ISSUED",
                action_url=f"/parcels/{parcel.tracking_number}",
                dedup_key=f"pk_otp:{parcel.id}:{salt[:8]}",
            )

        db.flush()
        if commit:
            db.commit()
        return otp_code

    @staticmethod
    def verify_pickup_otp(
        db: Session,
        parcel: Parcel,
        agent_user: User,
        otp_code: str,
        *,
        verified_weight_kg: Optional[float] = None,
        condition_notes: Optional[str] = None,
        commit: bool = False,
    ) -> Parcel:
        """Validate sender Pickup OTP with brute-force lockout protection and optional weight verification."""
        if not parcel.pickup_otp_hash or not parcel.pickup_otp_salt:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Pickup OTP has not been issued for this parcel yet",
            )

        now = datetime.now(timezone.utc)
        locked_until = ensure_utc(parcel.pickup_otp_locked_until)
        if locked_until and now < locked_until:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Pickup OTP verification locked due to repeated invalid attempts. Regenerate OTP or retry later.",
            )

        expires_at = ensure_utc(parcel.pickup_otp_expires_at)
        if expires_at and now > expires_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Pickup OTP expired. Issue a fresh Pickup OTP for the sender.",
            )

        clean_otp = (otp_code or "").strip()
        if not clean_otp.isdigit() or len(clean_otp) != 6:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid 6-digit Pickup OTP format")

        expected_digest = _compute_pickup_otp_digest(parcel.tracking_number, parcel.pickup_otp_salt, clean_otp)
        max_attempts = max(
            1,
            int(getattr(settings, "OTP_MAX_ATTEMPTS", MAX_PICKUP_OTP_ATTEMPTS) or MAX_PICKUP_OTP_ATTEMPTS),
        )
        if not hmac.compare_digest(parcel.pickup_otp_hash, expected_digest):
            parcel.pickup_otp_attempts = int(parcel.pickup_otp_attempts or 0) + 1
            if parcel.pickup_otp_attempts >= max_attempts:
                parcel.pickup_otp_locked_until = now + timedelta(minutes=PICKUP_OTP_LOCK_MINUTES)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Incorrect Pickup OTP ({parcel.pickup_otp_attempts}/{max_attempts} attempts used)",
            )

        parcel.pickup_otp_verified_at = now
        if verified_weight_kg is not None:
            parcel.pickup_verified_weight_kg = float(verified_weight_kg)
            diff = abs(float(verified_weight_kg) - float(parcel.weight_kg or 0.0))
            if diff > PICKUP_WEIGHT_TOLERANCE_KG:
                org_id = int(parcel.current_owner_organization_id or parcel.booking_organization_id or 1)
                dedup = f"PICKUP_WEIGHT_MISMATCH:{parcel.id}"
                if not db.query(OperationalException).filter(OperationalException.dedup_key == dedup).first():
                    db.add(
                        OperationalException(
                            organization_id=org_id,
                            branch_id=parcel.origin_branch_id,
                            parcel_id=parcel.id,
                            exception_type="WEIGHT_MISMATCH_REVIEW",
                            severity="MEDIUM",
                            status="OPEN",
                            dedup_key=dedup,
                            title=f"Pickup weight mismatch on {parcel.tracking_number}",
                            description=(
                                f"Booked {parcel.weight_kg:.2f} kg vs verified pickup {float(verified_weight_kg):.2f} kg. "
                                "Manager review required before invoice adjustment."
                            ),
                            metadata_json=json.dumps(
                                {
                                    "booked_weight_kg": float(parcel.weight_kg or 0.0),
                                    "verified_weight_kg": float(verified_weight_kg),
                                    "delta_kg": round(diff, 2),
                                }
                            ),
                        )
                    )
        if condition_notes:
            parcel.pickup_condition_notes = condition_notes.strip()[:500]

        org_id = int(parcel.current_owner_organization_id or parcel.booking_organization_id or 1)
        OutboxService.enqueue(
            db,
            event_type="PICKUP_OTP_VERIFIED",
            aggregate_type="PARCEL",
            aggregate_id=parcel.id,
            organization_id=org_id,
            branch_id=parcel.origin_branch_id,
            tracking_number=parcel.tracking_number,
            actor_user_id=agent_user.id,
            idempotency_key=f"pickup-otp-verified:{parcel.id}",
            payload={
                "tracking_number": parcel.tracking_number,
                "verified_by_agent_id": agent_user.id,
                "verified_weight_kg": parcel.pickup_verified_weight_kg,
            },
        )
        record_audit_log(
            db,
            action="PICKUP_OTP_VERIFIED",
            resource_type="PARCEL",
            resource_id=str(parcel.id),
            actor=agent_user,
            organization_id=org_id,
            details={"tracking_number": parcel.tracking_number, "branch_id": parcel.origin_branch_id},
        )
        db.flush()
        if commit:
            db.commit()
            db.refresh(parcel)
        return parcel
