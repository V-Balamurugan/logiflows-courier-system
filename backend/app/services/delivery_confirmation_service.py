"""Receiver-side secure delivery confirmation service: QR session token, keyed 6-digit OTP, and atomic POD completion."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any, Dict, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence, DeliveryAttempt, ShipmentJourney, ShipmentLeg
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    NotificationChannel,
    NotificationProvider,
    ParcelStatus,
    RouteStatus,
    RouteStopStatus,
    ScanType,
    UserRole,
    VehicleStatus,
)
from app.models.lifecycle import DeliveryConfirmationSession, OperationalException
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.route import DeliveryRoute, RouteStop
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.custody import CustodyScanRequest
from app.services.audit_service import record_audit_log
from app.services.broadcaster import route_event_broadcaster
from app.services.custody_service import CustodyService
from app.services.gpfd.presence_service import ensure_utc
from app.services.notification_service import NotificationService


def _mask_contact(phone: Optional[str], email: Optional[str]) -> str:
    if phone and len(phone.strip()) >= 4:
        p = phone.strip()
        return f"{'*' * max(4, len(p) - 4)}{p[-4:]}"
    if email and "@" in email:
        local, dom = email.split("@", 1)
        return f"{local[:2]}***@{dom}"
    return "Verified receiver contact"


def _compute_otp_digest(session_token: str, salt: str, otp_code: str) -> str:
    payload = f"{session_token}:{salt}:{otp_code.strip()}"
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def compute_signature_hash(signature_data: str) -> str:
    return hashlib.sha256(signature_data.strip().encode("utf-8")).hexdigest()


class DeliveryConfirmationService:
    """Manages receiver-side OTP + signature sessions and atomic final delivery completion."""

    @staticmethod
    def _parcel_org_id(parcel: Parcel) -> int:
        return int(
            parcel.current_owner_organization_id
            or parcel.booking_organization_id
            or (parcel.dest_branch.organization_id if parcel.dest_branch else None)
            or (parcel.origin_branch.organization_id if parcel.origin_branch else 1)
        )

    @classmethod
    def _issue_fresh_otp(
        cls,
        db: Session,
        session: DeliveryConfirmationSession,
        parcel: Parcel,
        now: datetime,
    ) -> str:
        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(16)
        session.otp_salt = salt
        session.otp_hash = _compute_otp_digest(session.session_token, salt, otp_code)
        session.otp_sent_at = now
        session.otp_expires_at = now + timedelta(seconds=int(settings.DELIVERY_OTP_EXPIRY_SECONDS or 300))
        session.otp_resend_available_at = now + timedelta(
            seconds=int(settings.DELIVERY_OTP_RESEND_COOLDOWN_SECONDS or 30)
        )
        session.failed_attempts = 0
        session.is_locked = False
        session.locked_until = None
        session.status = "OTP_SENT"

        # Send ONLY to receiver phone/email (never to delivery agent inbox!)
        org_id = cls._parcel_org_id(parcel)
        confirm_path = f"/confirm-delivery/{session.session_token}"
        NotificationService.send(
            db=db,
            organization_id=org_id,
            recipient_phone=parcel.receiver_phone,
            recipient_email=parcel.receiver_email,
            message_body=(
                f"LogiFlows Delivery Verification for #{parcel.tracking_number}: "
                f"Your one-time 6-digit OTP is {otp_code} (valid 5 min). "
                f"Open {confirm_path} to sign and confirm delivery. Never share until parcel arrives."
            ),
            channel=NotificationChannel.SMS,
            template_id="DELIVERY_OTP_RECEIVER",
            provider=NotificationProvider.CONSOLE,
            parcel_id=parcel.id,
            category="DELIVERY_OTP",
            severity="INFO",
            title=f"Delivery OTP for {parcel.tracking_number}",
            action_url=confirm_path,
        )
        return otp_code

    @classmethod
    def initiate_confirmation_session(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Agent or branch staff initiates a receiver confirmation link & sends 6-digit OTP
        to the receiver's registered contact. Never exposes the plaintext OTP in the agent response.
        """
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        org_id = cls._parcel_org_id(parcel)
        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != org_id:
            if parcel.origin_branch and parcel.origin_branch.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        if parcel.delivery_status == ParcelStatus.DELIVERED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Parcel is already delivered")
        if parcel.delivery_status != ParcelStatus.OUT_FOR_DELIVERY:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Delivery confirmation requires OUT_FOR_DELIVERY status (current: {parcel.delivery_status.value})",
            )

        active_assign = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.assignment_type.in_([AssignmentType.LAST_MILE, AssignmentType.PICKUP]),
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .order_by(DeliveryAssignment.id.desc())
            .first()
        )
        if current_user.role == UserRole.DELIVERY_AGENT and active_assign and active_assign.employee_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned delivery agent can initiate delivery confirmation")
        if active_assign:
            active_assign.workflow_stage = "DELIVERY_VERIFICATION_PENDING"

        route_stop = (
            db.query(RouteStop)
            .filter(RouteStop.parcel_id == parcel.id, RouteStop.status != RouteStopStatus.COMPLETED)
            .order_by(RouteStop.id.desc())
            .first()
        )

        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        existing_session = (
            db.query(DeliveryConfirmationSession)
            .filter(
                DeliveryConfirmationSession.parcel_id == parcel.id,
                DeliveryConfirmationSession.status.in_(["PENDING", "OTP_SENT", "VERIFIED"]),
            )
            .order_by(DeliveryConfirmationSession.id.desc())
            .first()
        )

        if existing_session:
            session = existing_session
            resend_at = ensure_utc(session.otp_resend_available_at)
            if not session.otp_hash or not resend_at or now >= resend_at:
                cls._issue_fresh_otp(db, session, parcel, now)
        else:
            session = DeliveryConfirmationSession(
                organization_id=org_id,
                parcel_id=parcel.id,
                assignment_id=active_assign.id if active_assign else None,
                route_stop_id=route_stop.id if route_stop else None,
                agent_id=active_assign.employee_id if active_assign else current_user.id,
                session_token=secrets.token_urlsafe(24),
                max_attempts=int(settings.DELIVERY_OTP_MAX_ATTEMPTS or 5),
                status="PENDING",
            )
            db.add(session)
            db.flush()
            cls._issue_fresh_otp(db, session, parcel, now)

        record_audit_log(
            db,
            action="DELIVERY_CONFIRMATION_INITIATED",
            resource_type="PARCEL",
            resource_id=parcel.tracking_number,
            actor=current_user,
            organization_id=org_id,
            details={"session_id": session.id, "sent_to": _mask_contact(parcel.receiver_phone, parcel.receiver_email)},
        )
        db.commit()
        db.refresh(session)

        return {
            "session_id": session.id,
            "session_token": session.session_token,
            "confirmation_url": f"/confirm-delivery/{session.session_token}",
            "tracking_number": parcel.tracking_number,
            "status": session.status,
            "sent_to": _mask_contact(parcel.receiver_phone, parcel.receiver_email),
            "otp_expires_at": session.otp_expires_at.isoformat() if session.otp_expires_at else None,
            "max_attempts": session.max_attempts,
        }

    @classmethod
    def get_public_session_summary(
        cls,
        db: Session,
        session_token: str,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        session = (
            db.query(DeliveryConfirmationSession)
            .filter(DeliveryConfirmationSession.session_token == session_token)
            .first()
        )
        if not session:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Confirmation session not found or expired")

        parcel = db.query(Parcel).filter(Parcel.id == session.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        exp = ensure_utc(session.otp_expires_at)
        resend_at = ensure_utc(session.otp_resend_available_at)
        agent_first = None
        if session.agent_id:
            ag = db.query(User).filter(User.id == session.agent_id).first()
            if ag and ag.full_name:
                agent_first = ag.full_name.strip().split(" ")[0]

        return {
            "session_token": session.session_token,
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "session_status": session.status,
            "receiver_name": parcel.receiver_name,
            "sent_to": _mask_contact(parcel.receiver_phone, parcel.receiver_email),
            "sender_city": parcel.sender_city,
            "receiver_city": parcel.receiver_city,
            "weight_kg": parcel.weight_kg,
            "agent_first_name": agent_first,
            "otp_expires_at": exp.isoformat() if exp else None,
            "otp_expired": bool(exp and now > exp and session.status != "COMPLETED"),
            "resend_available_in_seconds": max(0, int((resend_at - now).total_seconds())) if resend_at else 0,
            "failed_attempts": int(session.failed_attempts or 0),
            "max_attempts": int(session.max_attempts or 5),
            "is_locked": bool(session.is_locked),
            "already_completed": session.status == "COMPLETED" or parcel.delivery_status == ParcelStatus.DELIVERED,
            "completed_at": session.completed_at.isoformat() if session.completed_at else None,
        }

    @classmethod
    def resend_otp(
        cls,
        db: Session,
        session_token: str,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        session = (
            db.query(DeliveryConfirmationSession)
            .filter(DeliveryConfirmationSession.session_token == session_token)
            .first()
        )
        if not session:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Confirmation session not found")
        parcel = db.query(Parcel).filter(Parcel.id == session.parcel_id).first()
        if not parcel or parcel.delivery_status == ParcelStatus.DELIVERED or session.status == "COMPLETED":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Delivery already confirmed")

        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        if session.is_locked and session.locked_until and now < ensure_utc(session.locked_until):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Confirmation locked due to repeated invalid OTP attempts",
            )

        resend_at = ensure_utc(session.otp_resend_available_at)
        if resend_at and now < resend_at:
            wait_s = max(1, int((resend_at - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait_s}s before requesting a new verification code",
            )

        cls._issue_fresh_otp(db, session, parcel, now)
        db.commit()
        db.refresh(session)
        return {
            "tracking_number": parcel.tracking_number,
            "status": session.status,
            "sent_to": _mask_contact(parcel.receiver_phone, parcel.receiver_email),
            "otp_expires_at": session.otp_expires_at.isoformat() if session.otp_expires_at else None,
        }

    @classmethod
    def verify_and_complete_delivery(
        cls,
        db: Session,
        *,
        session: DeliveryConfirmationSession,
        otp_code: str,
        recipient_name: str,
        signature_data: str,
        photo_url: Optional[str] = None,
        notes: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        actor: Optional[User] = None,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Validate OTP + expiry + lockout + signature integrity and atomically finalize delivery.
        Commits failed OTP attempts & lockouts even when rejecting bad codes.
        """
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        parcel = db.query(Parcel).filter(Parcel.id == session.parcel_id).with_for_update().first() if (
            db.get_bind() is not None and db.get_bind().dialect.name == "postgresql"
        ) else db.query(Parcel).filter(Parcel.id == session.parcel_id).first()

        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        if session.status == "COMPLETED" or parcel.delivery_status == ParcelStatus.DELIVERED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Delivery already confirmed and completed")

        if parcel.delivery_status != ParcelStatus.OUT_FOR_DELIVERY:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel must be OUT_FOR_DELIVERY to confirm delivery (current: {parcel.delivery_status.value})",
            )

        if session.is_locked:
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Delivery confirmation locked after maximum invalid OTP attempts. Request assistance.",
            )

        exp = ensure_utc(session.otp_expires_at)
        if not exp or now > exp:
            session.status = "EXPIRED"
            db.commit()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Delivery OTP has expired; request a new code")

        cleaned_otp = (otp_code or "").strip()
        if len(cleaned_otp) != 6 or not cleaned_otp.isdigit():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Enter a valid 6-digit numeric OTP")

        expected_hash = _compute_otp_digest(session.session_token, session.otp_salt or "", cleaned_otp)
        if not hmac.compare_digest(expected_hash, session.otp_hash or ""):
            session.failed_attempts = int(session.failed_attempts or 0) + 1
            remaining = max(0, int(session.max_attempts or 5) - session.failed_attempts)
            if remaining <= 0:
                session.is_locked = True
                session.locked_until = now + timedelta(minutes=15)
                session.status = "LOCKED"
                org_id = cls._parcel_org_id(parcel)
                db.add(
                    OperationalException(
                        organization_id=org_id,
                        branch_id=parcel.dest_branch_id,
                        parcel_id=parcel.id,
                        exception_type="OTP_LOCKED",
                        severity="HIGH",
                        status="OPEN",
                        dedup_key=f"exc:otp_locked:{session.id}",
                        title=f"Delivery OTP locked for {parcel.tracking_number}",
                        description="Receiver entered maximum invalid OTP attempts during final delivery confirmation.",
                    )
                )
            db.commit()
            if remaining <= 0:
                raise HTTPException(
                    status_code=status.HTTP_423_LOCKED,
                    detail="Maximum invalid OTP attempts exceeded; session locked and branch notified.",
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid verification OTP ({remaining} attempt{'s' if remaining != 1 else ''} remaining)",
            )

        clean_name = (recipient_name or "").strip()
        clean_sig = (signature_data or "").strip()
        if not clean_name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Recipient name is required")
        if len(clean_sig) < 12:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Digital signature is required to complete delivery")

        sig_hash = compute_signature_hash(clean_sig)
        org_id = cls._parcel_org_id(parcel)
        acting_user = actor or (db.query(User).filter(User.id == session.agent_id).first() if session.agent_id else None)
        if not acting_user:
            acting_user = (
                db.query(User)
                .filter(User.organization_id == org_id, User.is_active == True)
                .order_by(User.id.asc())
                .first()
            )

        # Finalize session
        session.recipient_name = clean_name
        session.signature_data = clean_sig
        session.signature_hash = sig_hash
        session.photo_url = photo_url
        session.verified_at = now
        session.completed_at = now
        session.status = "COMPLETED"

        # Resolve route stop if present
        stop_id = session.route_stop_id
        route_id = None
        if stop_id:
            rs = db.query(RouteStop).filter(RouteStop.id == stop_id).first()
            if rs:
                rs.status = RouteStopStatus.COMPLETED
                rs.completed_at = now
                rs.arrived_at = rs.arrived_at or now
                route_id = rs.route_id
                route = db.query(DeliveryRoute).filter(DeliveryRoute.id == rs.route_id).first()
                if route:
                    pending_stops = (
                        db.query(RouteStop)
                        .filter(
                            RouteStop.route_id == route.id,
                            RouteStop.id != rs.id,
                            RouteStop.status.in_(
                                [RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED]
                            ),
                        )
                        .count()
                    )
                    if pending_stops == 0:
                        route.status = RouteStatus.COMPLETED
                        route.completed_at = now
                        route.is_active_dispatch = False
                        if route.vehicle_id:
                            veh = db.query(Vehicle).filter(Vehicle.id == route.vehicle_id).first()
                            if veh and veh.status in {VehicleStatus.ASSIGNED, VehicleStatus.IN_TRANSIT}:
                                veh.status = VehicleStatus.AVAILABLE

        # Create tamper-evident ProofOfDelivery record
        pod = ProofOfDelivery(
            organization_id=org_id,
            parcel_id=parcel.id,
            route_stop_id=stop_id,
            route_id=route_id,
            driver_id=session.agent_id,
            confirmation_session_id=session.id,
            recipient_name=clean_name,
            signature_url=clean_sig,
            signature_hash=sig_hash,
            photo_url=photo_url,
            notes=notes or "Confirmed via secure receiver QR + OTP + signature",
            latitude=latitude if latitude is not None else parcel.dest_latitude,
            longitude=longitude if longitude is not None else parcel.dest_longitude,
            otp_verified=True,
            otp_verified_at=now,
            confirmation_method="RECEIVER_QR_OTP_SIGNATURE",
            delivered_at=now,
        )
        db.add(pod)
        db.flush()

        # Record immutable hash-chained DELIVERY_CONFIRMATION CustodyScan -> transitions Parcel to DELIVERED
        scan_ref = f"DELIVER-{parcel.tracking_number}-{session.id}-{secrets.token_hex(4)}"
        if acting_user:
            CustodyService.process_scan(
                db,
                acting_user,
                CustodyScanRequest(
                    tracking_number=parcel.tracking_number,
                    qr_payload=parcel.qr_code_data or parcel.tracking_number,
                    scan_type=ScanType.DELIVERY_CONFIRMATION,
                    branch_id=parcel.dest_branch_id,
                    scan_reference=scan_ref,
                    evidence_reference=f"POD:{pod.id}:SIG:{sig_hash[:16]}",
                    latitude=latitude if latitude is not None else parcel.dest_latitude,
                    longitude=longitude if longitude is not None else parcel.dest_longitude,
                    notes=f"Signed by {clean_name} (OTP verified)",
                    timestamp=now,
                ),
                commit=False,
            )
        parcel.actual_delivery_date = now

        # Sync active LAST_MILE assignments & agent presence/vehicle
        active_assigns = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .all()
        )
        for assign in active_assigns:
            assign.status = AssignmentStatus.COMPLETED
            assign.workflow_stage = "DELIVERED"
            assign.completed_at = now
            if assign.active_route_id:
                r_obj = db.query(DeliveryRoute).filter(DeliveryRoute.id == assign.active_route_id).first()
                if r_obj:
                    r_obj.status = RouteStatus.COMPLETED
                    r_obj.is_active_dispatch = False
                    r_obj.completed_at = now
                    r_obj.remaining_distance_km = 0.0
                    r_obj.remaining_duration_min = 0.0
            if assign.employee_id:
                pres = db.query(AgentPresence).filter(AgentPresence.user_id == assign.employee_id).first()
                if pres:
                    pres.active_task_count = max(0, int(pres.active_task_count or 1) - 1)
                    if pres.active_task_count == 0 and pres.is_online:
                        pres.availability_state = "AVAILABLE"
                        pres.is_available = True
                        pres.available_since_at = now
            if assign.vehicle_id:
                other_active = (
                    db.query(DeliveryAssignment)
                    .filter(
                        DeliveryAssignment.vehicle_id == assign.vehicle_id,
                        DeliveryAssignment.id != assign.id,
                        DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                    )
                    .count()
                )
                if other_active == 0:
                    veh = db.query(Vehicle).filter(Vehicle.id == assign.vehicle_id).first()
                    if veh and veh.status in {VehicleStatus.ASSIGNED, VehicleStatus.IN_TRANSIT}:
                        veh.status = VehicleStatus.AVAILABLE

        # Close ShipmentJourney & last-mile leg
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if journey:
            last_leg = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "DEST_BRANCH_TO_CONSIGNEE")
                .first()
            )
            if last_leg:
                last_leg.status = "COMPLETED"
                last_leg.completed_at = now
            journey.journey_status = "COMPLETED"

        db.add(
            DeliveryAttempt(
                organization_id=org_id,
                parcel_id=parcel.id,
                agent_id=session.agent_id,
                attempt_number=db.query(DeliveryAttempt).filter(DeliveryAttempt.parcel_id == parcel.id).count() + 1,
                status="DELIVERED",
                latitude=latitude if latitude is not None else parcel.dest_latitude,
                longitude=longitude if longitude is not None else parcel.dest_longitude,
                notes=f"OTP verified & signed by {clean_name}",
                attempted_at=now,
            )
        )

        # Notify customer / sender + destination manager
        NotificationService.notify_delivered(
            db=db,
            organization_id=org_id,
            recipient_phone=parcel.sender_phone,
            tracking_number=parcel.tracking_number,
            recipient_name=clean_name,
            parcel_id=parcel.id,
            target_user_id=parcel.customer_id,
        )
        db.commit()
        db.refresh(pod)
        from app.ml.lifecycle_hooks import safe_handle_parcel_ml_event

        safe_handle_parcel_ml_event(db, parcel, trigger_event="DELIVERED_OTP_POD", force_recalculate=True)

        route_event_broadcaster.broadcast(
            f"parcel:{parcel.tracking_number}",
            "PARCEL_DELIVERED",
            {
                "tracking_number": parcel.tracking_number,
                "recipient_name": clean_name,
                "pod_id": pod.id,
                "signature_hash": sig_hash,
                "delivered_at": now.isoformat(),
            },
            organization_id=org_id,
        )

        return {
            "pod_id": pod.id,
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "recipient_name": clean_name,
            "otp_verified": True,
            "signature_hash": sig_hash,
            "delivered_at": now.isoformat(),
        }
