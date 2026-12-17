"""Core GPFD automatic dispatch orchestration: policies, wave dispatch, concurrent offer collection, and atomic finalization."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Any, Dict, List, Optional, Sequence
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import (
    AgentDispatchStatistics,
    DispatchJob,
    DispatchOffer,
    DispatchOutboxEvent,
    DispatchPolicy,
    DispatchRequest,
)
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence, ShipmentJourney, ShipmentLeg
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    NotificationChannel,
    NotificationProvider,
    NotificationStatus,
    ParcelStatus,
    UserRole,
    VehicleStatus,
)
from app.models.lifecycle import CustodyHandover, OperationalException
from app.models.notification import NotificationRecord
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.assignment_service import AssignmentService, _lock_row
from app.services.audit_service import record_audit_log
from app.integrations.firebase_realtime import _write_rtdb
from app.services.broadcaster import milestone_broadcaster, route_event_broadcaster
from app.services.geography_service import point_in_tamil_nadu
from app.services.gpfd.presence_service import AgentPresenceService, ensure_utc
from app.services.gpfd.scoring import (
    build_decision_summary,
    compute_road_etas_for_candidates,
    score_candidates_gpfd,
    validate_and_normalize_weights,
)
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.routing.osrm import OSRMAdapter

logger = logging.getLogger(__name__)
IST_TZ = ZoneInfo("Asia/Kolkata")

ACTIVE_DISPATCH_STATUSES = {
    "PENDING",
    "SEARCHING",
    "OFFERING",
    "COLLECTING_RESPONSES",
    "FINALIZING",
    "RETRY_PENDING",
}


def mask_phone_partial(phone: Optional[str]) -> str:
    if not phone:
        return "Hidden until confirmed"
    clean = phone.strip()
    if len(clean) <= 4:
        return "****"
    return f"{'*' * max(4, len(clean) - 4)}{clean[-4:]}"


def mask_pickup_locality(address: Optional[str], city: Optional[str], pincode: Optional[str]) -> str:
    parts = [p.strip() for p in (address or "").split(",") if p.strip()]
    area = parts[-1] if parts else (city or "Pickup Locality")
    return f"Near {area}" + (f", {city}" if city and city.lower() not in area.lower() else "") + (
        f" ({pincode})" if pincode else ""
    )


def parse_radius_steps(raw: str, max_radius_m: int) -> List[int]:
    steps: List[int] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            val = int(part)
            if 100 <= val <= max_radius_m:
                steps.append(val)
        except ValueError:
            continue
    if not steps:
        steps = [min(1000, max_radius_m), min(2000, max_radius_m), min(3000, max_radius_m), max_radius_m]
    steps = sorted(set(steps))
    return steps


class DispatchService:
    """Service layer managing GPFD policies, dispatch lifecycle, concurrency control, and notifications."""

    @staticmethod
    def _default_policy_values() -> Dict[str, Any]:
        return {
            "auto_dispatch_enabled": bool(settings.AUTO_DISPATCH_ENABLED),
            "initial_radius_meters": int(settings.DISPATCH_INITIAL_RADIUS_METERS),
            "radius_steps_meters": str(settings.DISPATCH_RADIUS_STEPS_METERS),
            "max_radius_meters": int(settings.DISPATCH_MAX_RADIUS_METERS),
            "offer_batch_size": int(settings.DISPATCH_OFFER_BATCH_SIZE),
            "offer_timeout_seconds": int(settings.DISPATCH_OFFER_TIMEOUT_SECONDS),
            "max_dispatch_duration_seconds": int(settings.DISPATCH_MAX_DURATION_SECONDS),
            "location_max_age_seconds": int(settings.DISPATCH_LOCATION_MAX_AGE_SECONDS),
            "location_max_accuracy_meters": float(settings.DISPATCH_LOCATION_MAX_ACCURACY_METERS),
            "heartbeat_timeout_seconds": int(settings.DISPATCH_HEARTBEAT_TIMEOUT_SECONDS),
            "retry_cooldown_seconds": int(settings.DISPATCH_RETRY_COOLDOWN_SECONDS),
            "max_offers_per_agent": int(settings.DISPATCH_MAX_OFFERS_PER_AGENT),
            "max_agent_workload": int(settings.DISPATCH_MAX_AGENT_WORKLOAD),
            "eta_cap_seconds": int(settings.DISPATCH_ETA_CAP_SECONDS),
            "idle_cap_seconds": int(settings.DISPATCH_IDLE_CAP_SECONDS),
            "scheduled_pickup_lead_minutes": int(settings.DISPATCH_SCHEDULED_PICKUP_LEAD_MINUTES),
            "eta_weight": float(settings.DISPATCH_ETA_WEIGHT),
            "workload_weight": float(settings.DISPATCH_WORKLOAD_WEIGHT),
            "idle_weight": float(settings.DISPATCH_IDLE_WEIGHT),
            "fairness_weight": float(settings.DISPATCH_FAIRNESS_WEIGHT),
            "allow_cross_branch": bool(settings.DISPATCH_ALLOW_CROSS_BRANCH),
            "allow_cross_company": bool(settings.DISPATCH_ALLOW_CROSS_COMPANY),
            "allow_direct_delivery": False,
        }

    @classmethod
    def ensure_platform_policy(cls, db: Session) -> DispatchPolicy:
        pol = db.query(DispatchPolicy).filter(DispatchPolicy.organization_id.is_(None)).first()
        if not pol:
            pol = DispatchPolicy(organization_id=None, **cls._default_policy_values())
            db.add(pol)
            db.commit()
            db.refresh(pol)
        return pol

    @classmethod
    def get_effective_policy(cls, db: Session, organization_id: Optional[int]) -> DispatchPolicy:
        if organization_id is not None:
            org_pol = (
                db.query(DispatchPolicy)
                .filter(DispatchPolicy.organization_id == organization_id)
                .first()
            )
            if org_pol:
                return org_pol
        return cls.ensure_platform_policy(db)

    @classmethod
    def policy_to_dict(cls, pol: DispatchPolicy, db: Optional[Session] = None) -> Dict[str, Any]:
        org_name = None
        if pol.organization_id and db is not None:
            org = db.query(Organization).filter(Organization.id == pol.organization_id).first()
            org_name = org.name if org else None
        return {
            "id": pol.id,
            "organization_id": pol.organization_id,
            "organization_name": org_name or ("Platform Global Default" if pol.organization_id is None else f"Org #{pol.organization_id}"),
            "policy_version": int(pol.policy_version),
            "auto_dispatch_enabled": bool(pol.auto_dispatch_enabled),
            "initial_radius_meters": int(pol.initial_radius_meters),
            "radius_steps_meters": pol.radius_steps_meters,
            "max_radius_meters": int(pol.max_radius_meters),
            "offer_batch_size": int(pol.offer_batch_size),
            "offer_timeout_seconds": int(pol.offer_timeout_seconds),
            "max_dispatch_duration_seconds": int(pol.max_dispatch_duration_seconds),
            "location_max_age_seconds": int(pol.location_max_age_seconds),
            "location_max_accuracy_meters": float(pol.location_max_accuracy_meters),
            "heartbeat_timeout_seconds": int(pol.heartbeat_timeout_seconds),
            "retry_cooldown_seconds": int(pol.retry_cooldown_seconds),
            "max_offers_per_agent": int(pol.max_offers_per_agent),
            "max_agent_workload": int(pol.max_agent_workload),
            "eta_cap_seconds": int(pol.eta_cap_seconds),
            "idle_cap_seconds": int(pol.idle_cap_seconds),
            "scheduled_pickup_lead_minutes": int(pol.scheduled_pickup_lead_minutes),
            "eta_weight": float(pol.eta_weight),
            "workload_weight": float(pol.workload_weight),
            "idle_weight": float(pol.idle_weight),
            "fairness_weight": float(pol.fairness_weight),
            "allow_cross_branch": bool(pol.allow_cross_branch),
            "allow_cross_company": bool(pol.allow_cross_company),
            "allow_direct_delivery": bool(getattr(pol, "allow_direct_delivery", False)),
            "workflow_mode_override": getattr(pol, "workflow_mode_override", "MANUAL_FIRST") or "MANUAL_FIRST",
            "operating_hours_start": getattr(pol, "operating_hours_start", "06:00") or "06:00",
            "operating_hours_end": getattr(pol, "operating_hours_end", "22:00") or "22:00",
            "escalation_notify_roles_json": getattr(pol, "escalation_notify_roles_json", None),
            "customer_eta_visibility": bool(getattr(pol, "customer_eta_visibility", True)),
            "linehaul_auto_recommend": bool(getattr(pol, "linehaul_auto_recommend", True)),
            "notification_channels_json": getattr(pol, "notification_channels_json", None),
            "updated_at": ensure_utc(pol.updated_at).isoformat() if pol.updated_at else None,
        }

    @classmethod
    def list_policies(cls, db: Session, current_user: User) -> List[Dict[str, Any]]:
        cls.ensure_platform_policy(db)
        if current_user.role == UserRole.SUPER_ADMIN:
            rows = db.query(DispatchPolicy).order_by(DispatchPolicy.organization_id.asc()).all()
            return [cls.policy_to_dict(r, db) for r in rows]
        if not current_user.organization_id:
            return []
        org_pol = (
            db.query(DispatchPolicy)
            .filter(DispatchPolicy.organization_id == current_user.organization_id)
            .first()
        )
        if not org_pol:
            platform_pol = cls.ensure_platform_policy(db)
            org_pol = DispatchPolicy(
                organization_id=current_user.organization_id,
                auto_dispatch_enabled=platform_pol.auto_dispatch_enabled,
                initial_radius_meters=platform_pol.initial_radius_meters,
                radius_steps_meters=platform_pol.radius_steps_meters,
                max_radius_meters=platform_pol.max_radius_meters,
                offer_batch_size=platform_pol.offer_batch_size,
                offer_timeout_seconds=platform_pol.offer_timeout_seconds,
                max_dispatch_duration_seconds=platform_pol.max_dispatch_duration_seconds,
                location_max_age_seconds=platform_pol.location_max_age_seconds,
                location_max_accuracy_meters=platform_pol.location_max_accuracy_meters,
                heartbeat_timeout_seconds=platform_pol.heartbeat_timeout_seconds,
                retry_cooldown_seconds=platform_pol.retry_cooldown_seconds,
                max_offers_per_agent=platform_pol.max_offers_per_agent,
                max_agent_workload=platform_pol.max_agent_workload,
                eta_cap_seconds=platform_pol.eta_cap_seconds,
                idle_cap_seconds=platform_pol.idle_cap_seconds,
                scheduled_pickup_lead_minutes=platform_pol.scheduled_pickup_lead_minutes,
                eta_weight=platform_pol.eta_weight,
                workload_weight=platform_pol.workload_weight,
                idle_weight=platform_pol.idle_weight,
                fairness_weight=platform_pol.fairness_weight,
                allow_cross_branch=platform_pol.allow_cross_branch,
                allow_cross_company=False,
                allow_direct_delivery=bool(getattr(platform_pol, "allow_direct_delivery", False)),
            )
            db.add(org_pol)
            db.commit()
            db.refresh(org_pol)
        return [cls.policy_to_dict(org_pol, db)]

    @classmethod
    def update_policy(
        cls,
        db: Session,
        current_user: User,
        policy_id: int,
        updates: Dict[str, Any],
    ) -> Dict[str, Any]:
        pol = db.query(DispatchPolicy).filter(DispatchPolicy.id == policy_id).first()
        if not pol:
            raise HTTPException(status_code=404, detail="Dispatch policy not found")
        if current_user.role != UserRole.SUPER_ADMIN:
            if current_user.role != UserRole.ORG_ADMIN or pol.organization_id != current_user.organization_id:
                raise HTTPException(status_code=403, detail="Unauthorized to modify this dispatch policy")
            if updates.get("allow_cross_company") is True:
                raise HTTPException(
                    status_code=403,
                    detail="Cross-company partner dispatch enablement requires Super Admin authorization",
                )

        # Validate weights cleanly
        w_eta = float(updates.get("eta_weight", pol.eta_weight))
        w_work = float(updates.get("workload_weight", pol.workload_weight))
        w_idle = float(updates.get("idle_weight", pol.idle_weight))
        w_fair = float(updates.get("fairness_weight", pol.fairness_weight))
        try:
            n_eta, n_work, n_idle, n_fair = validate_and_normalize_weights(w_eta, w_work, w_idle, w_fair)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        init_r = int(updates.get("initial_radius_meters", pol.initial_radius_meters))
        max_r = int(updates.get("max_radius_meters", pol.max_radius_meters))
        if init_r < 100 or max_r < init_r or max_r > 50000:
            raise HTTPException(status_code=422, detail="Invalid radius bounds (100m <= initial <= max <= 50000m)")

        batch_size = int(updates.get("offer_batch_size", pol.offer_batch_size))
        timeout_s = int(updates.get("offer_timeout_seconds", pol.offer_timeout_seconds))
        if batch_size < 1 or batch_size > 25:
            raise HTTPException(status_code=422, detail="offer_batch_size must be between 1 and 25")
        if timeout_s < 5 or timeout_s > 300:
            raise HTTPException(status_code=422, detail="offer_timeout_seconds must be between 5 and 300")

        allowed_fields = {
            "auto_dispatch_enabled",
            "initial_radius_meters",
            "radius_steps_meters",
            "max_radius_meters",
            "offer_batch_size",
            "offer_timeout_seconds",
            "max_dispatch_duration_seconds",
            "location_max_age_seconds",
            "location_max_accuracy_meters",
            "heartbeat_timeout_seconds",
            "retry_cooldown_seconds",
            "max_offers_per_agent",
            "max_agent_workload",
            "eta_cap_seconds",
            "idle_cap_seconds",
            "scheduled_pickup_lead_minutes",
            "allow_cross_branch",
            "allow_cross_company",
            "allow_direct_delivery",
            "workflow_mode_override",
            "operating_hours_start",
            "operating_hours_end",
            "escalation_notify_roles_json",
            "customer_eta_visibility",
            "linehaul_auto_recommend",
            "notification_channels_json",
        }
        for key, val in updates.items():
            if key in allowed_fields and val is not None:
                setattr(pol, key, val)

        pol.eta_weight = n_eta
        pol.workload_weight = n_work
        pol.idle_weight = n_idle
        pol.fairness_weight = n_fair
        pol.policy_version = int(pol.policy_version or 1) + 1
        pol.updated_by_user_id = current_user.id

        record_audit_log(
            db,
            action="DISPATCH_POLICY_UPDATED",
            resource_type="DISPATCH_POLICY",
            resource_id=str(pol.id),
            actor=current_user,
            organization_id=pol.organization_id,
            details={
                "policy_version": pol.policy_version,
                "auto_dispatch_enabled": pol.auto_dispatch_enabled,
                "weights": [n_eta, n_work, n_idle, n_fair],
            },
        )
        db.commit()
        db.refresh(pol)
        return cls.policy_to_dict(pol, db)

    @staticmethod
    def _emit_outbox(
        db: Session,
        organization_id: int,
        event_type: str,
        payload: Dict[str, Any],
        target_user_id: Optional[int] = None,
        dispatch_request_id: Optional[int] = None,
        offer_id: Optional[int] = None,
    ) -> DispatchOutboxEvent:
        evt = DispatchOutboxEvent(
            organization_id=organization_id,
            target_user_id=target_user_id,
            dispatch_request_id=dispatch_request_id,
            offer_id=offer_id,
            event_type=event_type,
            payload_json=json.dumps(payload, default=str),
            status="PENDING",
        )
        db.add(evt)
        return evt

    @staticmethod
    def publish_pending_outbox(db: Session, limit: int = 100) -> int:
        """Publish committed PENDING outbox rows to real-time SSE broadcasters."""
        pending = (
            db.query(DispatchOutboxEvent)
            .filter(DispatchOutboxEvent.status == "PENDING")
            .order_by(DispatchOutboxEvent.id.asc())
            .limit(limit)
            .all()
        )
        if not pending:
            return 0
        now = datetime.now(timezone.utc)
        count = 0
        for row in pending:
            try:
                data = json.loads(row.payload_json)
            except Exception:
                data = {}
            if row.target_user_id:
                route_event_broadcaster.broadcast_user(
                    row.target_user_id, row.event_type, data, sequence_id=row.id
                )
            else:
                route_event_broadcaster.broadcast_fleet(row.organization_id, row.event_type, data)
            tn = data.get("tracking_number")
            if tn:
                payload_evt = {**data, "event_type": row.event_type, "timestamp": now.isoformat()}
                milestone_broadcaster.broadcast(str(tn), payload_evt)
                try:
                    _write_rtdb("update", f"/parcel_updates/{str(tn).strip().upper()}", payload_evt)
                except Exception:
                    pass
            row.status = "PUBLISHED"
            row.published_at = now
            count += 1
        db.commit()
        return count

    @classmethod
    def _notify_managers_manual_fallback(
        cls,
        db: Session,
        req: DispatchRequest,
        parcel: Parcel,
        reason: str,
    ) -> None:
        from app.services.notification_service import NotificationService

        is_last_mile = str(req.assignment_type or "PICKUP").upper() == "LAST_MILE"
        stage_label = "Last-Mile Delivery" if is_last_mile else "Doorstep Pickup"
        branch_id = req.origin_branch_id or (parcel.dest_branch_id if is_last_mile else parcel.origin_branch_id)
        branch = db.query(Branch).filter(Branch.id == branch_id).first() if branch_id else None

        org_ids = {int(req.organization_id)}
        if branch and branch.organization_id:
            org_ids.add(int(branch.organization_id))
        if parcel.booking_organization_id:
            org_ids.add(int(parcel.booking_organization_id))
        if parcel.current_owner_organization_id:
            org_ids.add(int(parcel.current_owner_organization_id))

        candidates: List[User] = (
            db.query(User)
            .filter(
                User.is_active == True,
                (
                    ((User.organization_id.in_(list(org_ids))) & (User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN])))
                    | (User.role == UserRole.SUPER_ADMIN)
                ),
            )
            .all()
        )
        recipients: Dict[int, User] = {}
        for u in candidates:
            if u.role == UserRole.BRANCH_MANAGER and u.branch_id and branch_id and u.branch_id != branch_id:
                continue
            recipients[u.id] = u

        # Record structured operational exception cleanly
        exc_type = "LAST_MILE_DISPATCH_TIMEOUT" if is_last_mile else "PICKUP_DISPATCH_TIMEOUT"
        exc_key = f"exc:dispatch:{req.id}"
        if not db.query(OperationalException.id).filter(OperationalException.dedup_key == exc_key).first():
            db.add(
                OperationalException(
                    organization_id=req.organization_id,
                    branch_id=branch_id,
                    parcel_id=parcel.id,
                    dispatch_request_id=req.id,
                    exception_type=exc_type,
                    severity="CRITICAL",
                    status="OPEN",
                    dedup_key=exc_key,
                    title=f"Manual {stage_label} Required: {parcel.tracking_number}",
                    description=reason,
                    metadata_json=json.dumps(
                        {
                            "tracking_number": parcel.tracking_number,
                            "branch_id": branch_id,
                            "branch_name": branch.branch_name if branch else None,
                            "assignment_type": req.assignment_type,
                            "attempt_count": req.attempt_count,
                        }
                    ),
                )
            )

        for mgr in recipients.values():
            cls._emit_outbox(
                db,
                organization_id=req.organization_id,
                target_user_id=mgr.id,
                dispatch_request_id=req.id,
                event_type="dispatch.request.manual_required",
                payload={
                    "dispatch_request_id": req.id,
                    "parcel_id": parcel.id,
                    "tracking_number": parcel.tracking_number,
                    "assignment_type": req.assignment_type,
                    "reason": reason,
                    "origin_branch_id": branch_id,
                },
            )
            NotificationService.send_in_app_to_user(
                db,
                mgr,
                organization_id=req.organization_id,
                branch_id=branch_id,
                parcel_id=parcel.id,
                category="LAST_MILE_ESCALATION" if is_last_mile else "DISPATCH_ESCALATION",
                severity="CRITICAL",
                title=f"{stage_label} Escalation: {parcel.tracking_number}",
                message_body=(
                    f"Manual {stage_label.lower()} assignment required for {parcel.tracking_number} "
                    f"({branch.branch_name if branch else 'Assigned Branch'}): {reason}"
                ),
                template_id="DISPATCH_MANUAL_REQUIRED",
                action_url="/assignments",
                dedup_key=f"escalation:dr:{req.id}:user:{mgr.id}",
                metadata={"dispatch_request_id": req.id, "tracking_number": parcel.tracking_number},
            )
        if parcel.customer_id:
            cls._emit_outbox(
                db,
                organization_id=req.organization_id,
                target_user_id=parcel.customer_id,
                dispatch_request_id=req.id,
                event_type="dispatch.request.manual_required",
                payload={
                    "dispatch_request_id": req.id,
                    "tracking_number": parcel.tracking_number,
                    "customer_message": "Coordinating a delivery partner — our branch supervisor is assigning one directly.",
                },
            )
            cust_user = db.query(User).filter(User.id == parcel.customer_id).first()
            if cust_user:
                NotificationService.send_in_app_to_user(
                    db,
                    cust_user,
                    organization_id=req.organization_id,
                    parcel_id=parcel.id,
                    category="CUSTOMER_UPDATE",
                    severity="INFO",
                    title=f"Pickup update for {parcel.tracking_number}",
                    message_body=(
                        f"Your shipment #{parcel.tracking_number} is being coordinated directly by our "
                        f"{branch.branch_name if branch else 'local'} team to assign a partner."
                    ),
                    template_id="CUSTOMER_DISPATCH_ESCALATION",
                    action_url=f"/parcels/{parcel.tracking_number}",
                    dedup_key=f"escalation:dr:{req.id}:customer:{cust_user.id}",
                )

    @classmethod
    def enqueue_for_parcel(
        cls,
        db: Session,
        parcel: Parcel,
        now_utc: Optional[datetime] = None,
        force_enable: bool = False,
        idempotency_key: Optional[str] = None,
        commit: bool = True,
    ) -> Optional[DispatchRequest]:
        """
        Atomically create a durable DispatchRequest + DispatchJob upon eligible parcel booking.
        Never runs synchronous offer waits inside the customer HTTP booking request.
        """
        org_id = parcel.booking_organization_id or (
            parcel.origin_branch.organization_id if parcel.origin_branch else None
        )
        if not org_id:
            return None

        pol = cls.get_effective_policy(db, org_id)
        if not force_enable and not pol.auto_dispatch_enabled:
            return None

        if not force_enable:
            from app.services.platform_worker import PlatformWorker

            if not PlatformWorker.is_dispatch_worker_ready(db, now_utc=now_utc):
                logger.warning(
                    "GPFD auto-dispatch skipped for parcel #%s: worker mode=%s is not continuously active",
                    parcel.id,
                    settings.BACKGROUND_WORKER_MODE,
                )
                return None

        if idempotency_key:
            existing_idem = db.query(DispatchRequest).filter(DispatchRequest.idempotency_key == idempotency_key).first()
            if existing_idem:
                return existing_idem

        existing_active = (
            db.query(DispatchRequest)
            .filter(
                DispatchRequest.parcel_id == parcel.id,
                DispatchRequest.assignment_type == "PICKUP",
                DispatchRequest.dispatch_status.in_(list(ACTIVE_DISPATCH_STATUSES)),
            )
            .first()
        )
        if existing_active:
            return existing_active

        if parcel.delivery_status != ParcelStatus.BOOKED:
            return None

        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        policy_snapshot = cls.policy_to_dict(pol)
        lat = parcel.origin_latitude
        lng = parcel.origin_longitude

        # Validate sender pickup coordinates honestly
        coord_valid = (
            lat is not None
            and lng is not None
            and point_in_tamil_nadu(float(lat), float(lng))
            and (
                parcel.location_confirmed
                or getattr(parcel.origin_coordinate_source, "value", str(parcel.origin_coordinate_source))
                != "BRANCH_VICINITY_ESTIMATE"
            )
        )
        if not coord_valid:
            # Store manual-required dispatch request safely rather than searching around branch centroid
            branch = parcel.origin_branch or db.query(Branch).filter(Branch.id == parcel.origin_branch_id).first()
            fallback_lat = float(lat) if lat is not None else float(branch.latitude or 13.0827)
            fallback_lng = float(lng) if lng is not None else float(branch.longitude or 80.2707)
            req = DispatchRequest(
                parcel_id=parcel.id,
                organization_id=org_id,
                origin_branch_id=parcel.origin_branch_id,
                assignment_type="PICKUP",
                pickup_latitude=fallback_lat,
                pickup_longitude=fallback_lng,
                pickup_accuracy_m=None,
                pickup_coordinate_source="UNVERIFIED_REQUIRES_CONFIRMATION",
                dispatch_status="MANUAL_ASSIGNMENT_REQUIRED",
                current_search_radius_m=pol.initial_radius_meters,
                policy_version=pol.policy_version,
                policy_snapshot_json=json.dumps(policy_snapshot),
                failure_reason="Pickup coordinates unverified or missing; requires manual confirmation/assignment",
                idempotency_key=idempotency_key,
            )
            db.add(req)
            db.flush()
            cls._notify_managers_manual_fallback(db, req, parcel, req.failure_reason)
            if commit:
                db.commit()
                db.refresh(req)
                cls.publish_pending_outbox(db)
            return req

        # Determine immediate vs deferred scheduled future pickup
        next_exec = now
        job_type = "DISPATCH_WAVE"
        if parcel.pickup_window_start:
            win_start = ensure_utc(parcel.pickup_window_start)
            if win_start:
                activation_time = win_start - timedelta(minutes=int(pol.scheduled_pickup_lead_minutes or 45))
                if activation_time > now:
                    next_exec = activation_time
                    job_type = "SCHEDULED_ACTIVATION"

        deadline_at = next_exec + timedelta(seconds=int(pol.max_dispatch_duration_seconds or settings.DISPATCH_MAX_DURATION_SECONDS))
        req = DispatchRequest(
            parcel_id=parcel.id,
            organization_id=org_id,
            origin_branch_id=parcel.origin_branch_id,
            assignment_type="PICKUP",
            pickup_latitude=float(lat),
            pickup_longitude=float(lng),
            pickup_coordinate_source=(
                getattr(parcel.origin_coordinate_source, "value", str(parcel.origin_coordinate_source))
                if parcel.origin_coordinate_source
                else "CUSTOMER_PIN"
            ),
            dispatch_status="PENDING",
            current_search_radius_m=int(pol.initial_radius_meters),
            current_wave_number=0,
            attempt_count=0,
            next_execution_at=next_exec,
            overall_deadline_at=deadline_at,
            policy_version=pol.policy_version,
            policy_snapshot_json=json.dumps(policy_snapshot),
            idempotency_key=idempotency_key,
        )
        db.add(req)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return (
                db.query(DispatchRequest)
                .filter(
                    DispatchRequest.parcel_id == parcel.id,
                    DispatchRequest.assignment_type == "PICKUP",
                    DispatchRequest.dispatch_status.in_(list(ACTIVE_DISPATCH_STATUSES)),
                )
                .first()
            )

        job = DispatchJob(
            dispatch_request_id=req.id,
            job_type=job_type,
            status="QUEUED",
            scheduled_at=next_exec,
            idempotency_key=f"dr:{req.id}:{job_type}:w0",
        )
        db.add(job)
        if parcel.customer_id:
            cls._emit_outbox(
                db,
                organization_id=org_id,
                target_user_id=parcel.customer_id,
                dispatch_request_id=req.id,
                event_type="dispatch.request.created",
                payload={
                    "dispatch_request_id": req.id,
                    "tracking_number": parcel.tracking_number,
                    "customer_message": "Finding a nearby delivery agent",
                    "scheduled_at": next_exec.isoformat(),
                },
            )
        if commit:
            db.commit()
            db.refresh(req)
            cls.publish_pending_outbox(db)
        else:
            db.flush()
        return req

    @classmethod
    def enqueue_last_mile_dispatch_for_parcel(
        cls,
        db: Session,
        parcel: Parcel,
        now_utc: Optional[datetime] = None,
        force_enable: bool = False,
        commit: bool = True,
    ) -> Optional[DispatchRequest]:
        """
        Atomically create a durable LAST_MILE GPFD DispatchRequest anchored at the Destination Branch
        when a parcel arrives at AT_DESTINATION_BRANCH (15-min window with multi-tier fallback).
        """
        if parcel.delivery_status != ParcelStatus.AT_DESTINATION_BRANCH:
            return None

        dest_branch = parcel.dest_branch or (
            db.query(Branch).filter(Branch.id == parcel.dest_branch_id).first() if parcel.dest_branch_id else None
        )
        org_id = (
            (dest_branch.organization_id if dest_branch else None)
            or parcel.current_owner_organization_id
            or parcel.booking_organization_id
        )
        if not org_id:
            return None

        pol = cls.get_effective_policy(db, org_id)
        if not force_enable and not (pol.auto_dispatch_enabled or getattr(pol, "last_mile_auto_dispatch_enabled", True)):
            return None

        existing_active = (
            db.query(DispatchRequest)
            .filter(
                DispatchRequest.parcel_id == parcel.id,
                DispatchRequest.assignment_type == "LAST_MILE",
                DispatchRequest.dispatch_status.in_(list(ACTIVE_DISPATCH_STATUSES)),
            )
            .first()
        )
        if existing_active:
            return existing_active

        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        policy_snapshot = cls.policy_to_dict(pol)
        lat = dest_branch.latitude if (dest_branch and dest_branch.latitude is not None) else parcel.dest_latitude
        lng = dest_branch.longitude if (dest_branch and dest_branch.longitude is not None) else parcel.dest_longitude

        if lat is None or lng is None:
            req = DispatchRequest(
                parcel_id=parcel.id,
                organization_id=org_id,
                origin_branch_id=parcel.dest_branch_id,
                assignment_type="LAST_MILE",
                pickup_latitude=float(parcel.origin_latitude or 11.0168),
                pickup_longitude=float(parcel.origin_longitude or 76.9558),
                pickup_coordinate_source="DEST_BRANCH_COORDS_MISSING",
                dispatch_status="MANUAL_ASSIGNMENT_REQUIRED",
                current_search_radius_m=pol.initial_radius_meters,
                policy_version=pol.policy_version,
                policy_snapshot_json=json.dumps(policy_snapshot),
                failure_reason="Destination branch coordinates unavailable; requires manual last-mile assignment",
            )
            db.add(req)
            db.flush()
            cls._notify_managers_manual_fallback(db, req, parcel, req.failure_reason)
            if commit:
                db.commit()
                db.refresh(req)
                cls.publish_pending_outbox(db)
            return req

        deadline_at = now + timedelta(seconds=int(pol.max_dispatch_duration_seconds or settings.DISPATCH_MAX_DURATION_SECONDS))
        req = DispatchRequest(
            parcel_id=parcel.id,
            organization_id=org_id,
            origin_branch_id=parcel.dest_branch_id,
            assignment_type="LAST_MILE",
            pickup_latitude=float(lat),
            pickup_longitude=float(lng),
            pickup_coordinate_source="DESTINATION_BRANCH",
            dispatch_status="PENDING",
            current_search_radius_m=int(pol.initial_radius_meters),
            current_wave_number=0,
            attempt_count=0,
            next_execution_at=now,
            overall_deadline_at=deadline_at,
            policy_version=pol.policy_version,
            policy_snapshot_json=json.dumps(policy_snapshot),
            idempotency_key=f"lm:{parcel.id}:{int(now.timestamp())}",
        )
        db.add(req)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return (
                db.query(DispatchRequest)
                .filter(
                    DispatchRequest.parcel_id == parcel.id,
                    DispatchRequest.assignment_type == "LAST_MILE",
                    DispatchRequest.dispatch_status.in_(list(ACTIVE_DISPATCH_STATUSES)),
                )
                .first()
            )

        db.add(
            DispatchJob(
                dispatch_request_id=req.id,
                job_type="DISPATCH_WAVE",
                status="QUEUED",
                scheduled_at=now,
                idempotency_key=f"dr:{req.id}:DISPATCH_WAVE:w0",
            )
        )
        if commit:
            db.commit()
            db.refresh(req)
            cls.publish_pending_outbox(db)
        else:
            db.flush()
        return req

    @classmethod
    def execute_dispatch_wave(
        cls,
        db: Session,
        dispatch_request_id: int,
        osrm_adapter: Optional[OSRMAdapter] = None,
        now_utc: Optional[datetime] = None,
    ) -> DispatchRequest:
        """
        Execute one progressive GPFD wave:
        1. Discover eligible agents within radius steps (1km -> 2km -> 3km -> 5km) without holding locks on OSRM calls.
        2. Compute batched road pickup ETA matrix via OSRM.
        3. Lock DispatchRequest, rank top N batch candidates, emit simultaneous offers & schedule FINALIZE_WAVE job.
        """
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        req = db.query(DispatchRequest).filter(DispatchRequest.id == dispatch_request_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="Dispatch request not found")

        if req.dispatch_status not in {"PENDING", "SEARCHING", "RETRY_PENDING"}:
            return req

        parcel = db.query(Parcel).filter(Parcel.id == req.parcel_id).first()
        expected_status = (
            ParcelStatus.AT_DESTINATION_BRANCH
            if str(req.assignment_type or "PICKUP").upper() == "LAST_MILE"
            else ParcelStatus.BOOKED
        )
        if not parcel or parcel.delivery_status != expected_status:
            req.dispatch_status = "CANCELLED"
            req.failure_reason = f"Parcel no longer eligible for {req.assignment_type} automatic dispatch"
            db.commit()
            return req

        policy_snap = json.loads(req.policy_snapshot_json) if req.policy_snapshot_json else cls._default_policy_values()
        max_duration = int(policy_snap.get("max_dispatch_duration_seconds", settings.DISPATCH_MAX_DURATION_SECONDS))
        deadline = ensure_utc(req.overall_deadline_at) or (ensure_utc(req.created_at) + timedelta(seconds=max_duration))
        if now > deadline:
            req.dispatch_status = "MANUAL_ASSIGNMENT_REQUIRED"
            req.failure_reason = "Automatic dispatch overall timeout reached before confirmation"
            cls._notify_managers_manual_fallback(db, req, parcel, req.failure_reason)
            db.commit()
            cls.publish_pending_outbox(db)
            return req

        # Build radius steps & prior exclusions (explicitly declined or already exceeded offer cap)
        max_r = int(policy_snap.get("max_radius_meters", 5000))
        steps = parse_radius_steps(str(policy_snap.get("radius_steps_meters", "1000,2000,3000,5000")), max_r)
        prior_offers = db.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == req.id).all()
        declined_ids = {o.agent_user_id for o in prior_offers if o.offer_status == "DECLINED"}
        offer_counts: Dict[int, int] = {}
        for o in prior_offers:
            offer_counts[o.agent_user_id] = offer_counts.get(o.agent_user_id, 0) + 1
        max_per_agent = int(policy_snap.get("max_offers_per_agent", 3))
        over_cap_ids = {uid for uid, cnt in offer_counts.items() if cnt >= max_per_agent}
        # Avoid spamming same agents on unchanged radius wave if already offered
        active_or_same_wave_ids = {o.agent_user_id for o in prior_offers if o.wave_number == req.current_wave_number}
        excluded_ids = declined_ids | over_cap_ids | active_or_same_wave_ids

        # Start at current or next radius step
        candidate_steps = [r for r in steps if r >= int(req.current_search_radius_m or steps[0])]
        if not candidate_steps:
            candidate_steps = [steps[-1]]

        chosen_radius = candidate_steps[-1]
        discovered: List[Dict[str, Any]] = []
        skipped_reasons: List[Dict[str, Any]] = []

        for r_m in candidate_steps:
            disc = AgentPresenceService.discover_eligible_candidates(
                db=db,
                parcel=parcel,
                pickup_lat=req.pickup_latitude,
                pickup_lng=req.pickup_longitude,
                radius_meters=r_m,
                organization_id=req.organization_id,
                origin_branch_id=req.origin_branch_id,
                max_gps_age_seconds=int(policy_snap.get("location_max_age_seconds", 60)),
                max_gps_accuracy_meters=float(policy_snap.get("location_max_accuracy_meters", 50.0)),
                max_agent_workload=int(policy_snap.get("max_agent_workload", 3)),
                allow_cross_branch=bool(policy_snap.get("allow_cross_branch", False)),
                allow_cross_company=bool(policy_snap.get("allow_cross_company", False)),
                exclude_agent_ids=list(excluded_ids),
                now_utc=now,
            )
            chosen_radius = r_m
            skipped_reasons = disc["skipped"]
            if disc["candidates"]:
                discovered = disc["candidates"]
                break

        if not discovered:
            req = _lock_row(db.query(DispatchRequest).filter(DispatchRequest.id == dispatch_request_id), db).first()
            req.current_search_radius_m = chosen_radius
            req.attempt_count = int(req.attempt_count or 0) + 1
            reason = (
                "All nearby eligible agents declined or expired"
                if declined_ids
                else f"No eligible available agents within {chosen_radius}m radius"
            )
            req.dispatch_status = "MANUAL_ASSIGNMENT_REQUIRED"
            req.failure_reason = reason
            req.decision_details_json = json.dumps({"skipped_candidates": skipped_reasons, "radius_meters": chosen_radius})
            cls._notify_managers_manual_fallback(db, req, parcel, reason)
            db.commit()
            db.refresh(req)
            cls.publish_pending_outbox(db)
            return req

        # Compute batched road pickup ETA WITHOUT holding DB row locks
        eta_map, eta_source = compute_road_etas_for_candidates(
            req.pickup_latitude,
            req.pickup_longitude,
            discovered,
            osrm_adapter=osrm_adapter,
        )
        for cand in discovered:
            cand.update(eta_map.get(cand["agent_user_id"], {}))

        ranked = score_candidates_gpfd(
            discovered,
            dispatch_request_id=req.id,
            policy_version=req.policy_version,
            eta_weight=float(policy_snap.get("eta_weight", 0.40)),
            workload_weight=float(policy_snap.get("workload_weight", 0.30)),
            idle_weight=float(policy_snap.get("idle_weight", 0.20)),
            fairness_weight=float(policy_snap.get("fairness_weight", 0.10)),
            eta_cap_seconds=int(policy_snap.get("eta_cap_seconds", 1800)),
            idle_cap_seconds=int(policy_snap.get("idle_cap_seconds", 3600)),
            max_workload=int(policy_snap.get("max_agent_workload", 3)),
        )
        batch_size = max(1, int(policy_snap.get("offer_batch_size", 5)))
        selected_batch = ranked[:batch_size]

        # Reacquire row lock on DispatchRequest before persisting wave offers
        req = _lock_row(db.query(DispatchRequest).filter(DispatchRequest.id == dispatch_request_id), db).first()
        if req.dispatch_status not in {"PENDING", "SEARCHING", "RETRY_PENDING"}:
            return req

        next_wave = int(req.current_wave_number or 0) + 1
        timeout_s = max(5, int(policy_snap.get("offer_timeout_seconds", 15)))
        expires_at = now + timedelta(seconds=timeout_s)

        req.current_wave_number = next_wave
        req.current_search_radius_m = chosen_radius
        req.attempt_count = int(req.attempt_count or 0) + 1
        req.dispatch_status = "OFFERING"
        req.next_execution_at = expires_at
        req.version_number = int(req.version_number or 1) + 1

        org = db.query(Organization).filter(Organization.id == req.organization_id).first()
        org_name = org.name if org else f"Company #{req.organization_id}"

        created_offers: List[DispatchOffer] = []
        for cand in selected_batch:
            off = DispatchOffer(
                dispatch_request_id=req.id,
                parcel_id=parcel.id,
                agent_user_id=cand["agent_user_id"],
                organization_id=cand["organization_id"],
                branch_id=cand["branch_id"],
                eligible_vehicle_id=cand["vehicle_id"],
                wave_number=next_wave,
                straight_line_distance_m=cand["straight_line_distance_m"],
                road_distance_m=cand.get("road_distance_m"),
                pickup_eta_seconds=cand.get("pickup_eta_seconds"),
                eta_source=cand.get("eta_source", eta_source),
                is_degraded_estimate=bool(cand.get("is_degraded_estimate", False)),
                workload_snapshot=int(cand.get("active_assignments", 0)),
                idle_time_snapshot_seconds=float(cand.get("idle_seconds", 0.0)),
                fairness_snapshot_rate=float(cand.get("fairness_snapshot_rate", 0.0)),
                eta_score=cand["eta_score"],
                workload_score=cand["workload_score"],
                idle_score=cand["idle_score"],
                fairness_score=cand["fairness_score"],
                decision_score=cand["decision_score"],
                tie_breaker_key=cand["tie_breaker_key"],
                offer_status="PENDING",
                offered_at=now,
                expires_at=expires_at,
            )
            db.add(off)
            created_offers.append(off)

        db.flush()

        for off in created_offers:
            cls._emit_outbox(
                db,
                organization_id=req.organization_id,
                target_user_id=off.agent_user_id,
                dispatch_request_id=req.id,
                offer_id=off.id,
                event_type="dispatch.offer.created",
                payload={
                    "offer_id": off.id,
                    "dispatch_request_id": req.id,
                    "wave_number": next_wave,
                    "company_name": org_name,
                    "pickup_area": mask_pickup_locality(parcel.sender_address, parcel.sender_city, parcel.sender_pincode),
                    "straight_line_distance_m": off.straight_line_distance_m,
                    "road_distance_m": off.road_distance_m,
                    "pickup_eta_seconds": off.pickup_eta_seconds,
                    "eta_source": off.eta_source,
                    "weight_kg": parcel.weight_kg,
                    "expires_at": expires_at.isoformat(),
                },
            )

        # Durable scheduled FINALIZE_WAVE job at server-side offer expiration deadline
        fin_job = DispatchJob(
            dispatch_request_id=req.id,
            job_type="FINALIZE_WAVE",
            status="QUEUED",
            scheduled_at=expires_at,
            idempotency_key=f"dr:{req.id}:FINALIZE_WAVE:w{next_wave}",
        )
        db.add(fin_job)
        db.commit()
        db.refresh(req)
        cls.publish_pending_outbox(db)
        return req

    @classmethod
    def accept_offer(
        cls,
        db: Session,
        agent_user: User,
        offer_id: int,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Idempotent agent offer acceptance (§16, §19, §22, §27):
        - Verifies authenticated agent ownership (`agent_user.id == offer.agent_user_id`).
        - Never creates a DeliveryAssignment directly (no first-click-wins).
        - Marks ACCEPTED_PENDING_CONFIRMATION and schedules immediate FINALIZE_WAVE if all wave offers responded.
        """
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        offer = _lock_row(db.query(DispatchOffer).filter(DispatchOffer.id == offer_id), db).first()
        if not offer:
            raise HTTPException(status_code=404, detail="Dispatch offer not found")

        if offer.agent_user_id != agent_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized: Offer belongs to another agent")

        req = _lock_row(db.query(DispatchRequest).filter(DispatchRequest.id == offer.dispatch_request_id), db).first()
        if not req:
            raise HTTPException(status_code=404, detail="Dispatch request not found")

        # Idempotent repeat acceptance
        if offer.offer_status == "ACCEPTED_PENDING_CONFIRMATION":
            return {
                "offer": cls.serialize_offer_for_agent(db, offer, now_utc=now),
                "message": "Acceptance received. Waiting for assignment confirmation.",
            }
        if offer.offer_status == "SELECTED":
            return {
                "offer": cls.serialize_offer_for_agent(db, offer, now_utc=now),
                "message": "Assignment Confirmed.",
            }

        if offer.offer_status in {"DECLINED", "EXPIRED", "NOT_SELECTED", "REVOKED"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Offer is already '{offer.offer_status}' and cannot be accepted.",
            )

        exp = ensure_utc(offer.expires_at)
        if exp and now > exp:
            offer.offer_status = "EXPIRED"
            offer.closure_reason = "Offer response window expired before acceptance"
            cls._emit_outbox(
                db,
                organization_id=offer.organization_id,
                target_user_id=agent_user.id,
                dispatch_request_id=req.id,
                offer_id=offer.id,
                event_type="dispatch.offer.expired",
                payload={"offer_id": offer.id, "dispatch_request_id": req.id},
            )
            db.commit()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Offer Expired")

        if req.dispatch_status not in {"OFFERING", "COLLECTING_RESPONSES"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Dispatch request is already '{req.dispatch_status}'",
            )

        offer.offer_status = "ACCEPTED_PENDING_CONFIRMATION"
        offer.responded_at = now
        offer.version_number = int(offer.version_number or 1) + 1
        req.dispatch_status = "COLLECTING_RESPONSES"
        req.version_number = int(req.version_number or 1) + 1

        cls._emit_outbox(
            db,
            organization_id=req.organization_id,
            target_user_id=agent_user.id,
            dispatch_request_id=req.id,
            offer_id=offer.id,
            event_type="dispatch.offer.accepted",
            payload={
                "offer_id": offer.id,
                "dispatch_request_id": req.id,
                "message": "Acceptance received. Waiting for assignment confirmation.",
            },
        )

        # Early wave close only when ALL offers in the current wave have responded
        db.flush()
        pending_remaining = (
            db.query(DispatchOffer.id)
            .filter(
                DispatchOffer.dispatch_request_id == req.id,
                DispatchOffer.wave_number == req.current_wave_number,
                DispatchOffer.offer_status == "PENDING",
            )
            .count()
        )
        if pending_remaining == 0:
            early_key = f"dr:{req.id}:FINALIZE_WAVE:w{req.current_wave_number}:early"
            if not db.query(DispatchJob.id).filter(DispatchJob.idempotency_key == early_key).first():
                db.add(
                    DispatchJob(
                        dispatch_request_id=req.id,
                        job_type="FINALIZE_WAVE",
                        status="QUEUED",
                        scheduled_at=now,
                        idempotency_key=early_key,
                    )
                )

        db.commit()
        db.refresh(offer)
        cls.publish_pending_outbox(db)
        return {
            "offer": cls.serialize_offer_for_agent(db, offer, now_utc=now),
            "message": "Acceptance received. Waiting for assignment confirmation.",
        }

    @classmethod
    def decline_offer(
        cls,
        db: Session,
        agent_user: User,
        offer_id: int,
        reason: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Neutrally record offer decline without penalizing agent fairness score."""
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        offer = _lock_row(db.query(DispatchOffer).filter(DispatchOffer.id == offer_id), db).first()
        if not offer:
            raise HTTPException(status_code=404, detail="Dispatch offer not found")
        if offer.agent_user_id != agent_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized: Offer belongs to another agent")

        if offer.offer_status == "DECLINED":
            return {"offer": cls.serialize_offer_for_agent(db, offer, now_utc=now), "message": "Offer already declined."}
        if offer.offer_status in {"SELECTED", "NOT_SELECTED", "REVOKED", "EXPIRED"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Offer is already '{offer.offer_status}' and cannot be declined.",
            )

        req = _lock_row(db.query(DispatchRequest).filter(DispatchRequest.id == offer.dispatch_request_id), db).first()
        offer.offer_status = "DECLINED"
        offer.decline_reason = (reason or "Agent declined offer").strip()
        offer.closure_reason = offer.decline_reason
        offer.responded_at = now
        offer.version_number = int(offer.version_number or 1) + 1

        cls._emit_outbox(
            db,
            organization_id=offer.organization_id,
            target_user_id=agent_user.id,
            dispatch_request_id=offer.dispatch_request_id,
            offer_id=offer.id,
            event_type="dispatch.offer.declined",
            payload={"offer_id": offer.id, "dispatch_request_id": offer.dispatch_request_id},
        )

        if req and req.dispatch_status in {"OFFERING", "COLLECTING_RESPONSES"}:
            db.flush()
            pending_remaining = (
                db.query(DispatchOffer.id)
                .filter(
                    DispatchOffer.dispatch_request_id == req.id,
                    DispatchOffer.wave_number == req.current_wave_number,
                    DispatchOffer.offer_status == "PENDING",
                )
                .count()
            )
            if pending_remaining == 0:
                early_key = f"dr:{req.id}:FINALIZE_WAVE:w{req.current_wave_number}:early"
                if not db.query(DispatchJob.id).filter(DispatchJob.idempotency_key == early_key).first():
                    db.add(
                        DispatchJob(
                            dispatch_request_id=req.id,
                            job_type="FINALIZE_WAVE",
                            status="QUEUED",
                            scheduled_at=now,
                            idempotency_key=early_key,
                        )
                    )

        db.commit()
        db.refresh(offer)
        cls.publish_pending_outbox(db)
        return {"offer": cls.serialize_offer_for_agent(db, offer, now_utc=now), "message": "Offer declined."}

    @classmethod
    def finalize_dispatch_wave(
        cls,
        db: Session,
        dispatch_request_id: int,
        now_utc: Optional[datetime] = None,
        osrm_adapter: Optional[OSRMAdapter] = None,
    ) -> DispatchRequest:
        """
        Atomically finalize an offer wave (§19):
        - Row locks DispatchRequest & Parcel
        - Closes expired PENDING offers
        - Scores & ranks all ACCEPTED_PENDING_CONFIRMATION offers using GPFD + deterministic tie-breakers
        - Revalidates candidate, vehicle & parcel eligibility inside shared AssignmentService
        - Guarantees at most ONE confirmed DeliveryAssignment across concurrent waves/workers
        """
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        req = _lock_row(db.query(DispatchRequest).filter(DispatchRequest.id == dispatch_request_id), db).first()
        if not req:
            raise HTTPException(status_code=404, detail="Dispatch request not found")

        if req.dispatch_status in {"ASSIGNED", "CANCELLED", "MANUAL_ASSIGNMENT_REQUIRED", "FAILED"}:
            return req

        parcel = _lock_row(db.query(Parcel).filter(Parcel.id == req.parcel_id), db).first()
        expected_status = (
            ParcelStatus.AT_DESTINATION_BRANCH
            if str(req.assignment_type or "PICKUP").upper() == "LAST_MILE"
            else ParcelStatus.BOOKED
        )
        if not parcel or parcel.delivery_status != expected_status:
            req.dispatch_status = "CANCELLED"
            req.failure_reason = "Parcel no longer in eligible status or already assigned"
            db.execute(
                update(DispatchOffer)
                .where(
                    DispatchOffer.dispatch_request_id == req.id,
                    DispatchOffer.offer_status.in_(["PENDING", "ACCEPTED_PENDING_CONFIRMATION"]),
                )
                .values(offer_status="REVOKED", closure_reason="Parcel cancelled or transitioned")
            )
            db.commit()
            cls.publish_pending_outbox(db)
            return req

        wave_offers = _lock_row(
            db.query(DispatchOffer).filter(
                DispatchOffer.dispatch_request_id == req.id,
                DispatchOffer.wave_number == req.current_wave_number,
            ),
            db,
        ).all()

        # Check if any offers are still PENDING and unexpired
        unexpired_pending = [
            o for o in wave_offers if o.offer_status == "PENDING" and ensure_utc(o.expires_at) > now
        ]
        if unexpired_pending:
            return req

        req.dispatch_status = "FINALIZING"

        # Mark expired PENDING offers as EXPIRED
        for o in wave_offers:
            if o.offer_status == "PENDING":
                o.offer_status = "EXPIRED"
                o.closure_reason = "Offer window elapsed without agent response"
                cls._emit_outbox(
                    db,
                    organization_id=req.organization_id,
                    target_user_id=o.agent_user_id,
                    dispatch_request_id=req.id,
                    offer_id=o.id,
                    event_type="dispatch.offer.expired",
                    payload={"offer_id": o.id, "dispatch_request_id": req.id, "tracking_number": parcel.tracking_number},
                )

        accepting = [o for o in wave_offers if o.offer_status == "ACCEPTED_PENDING_CONFIRMATION"]
        policy_snap = json.loads(req.policy_snapshot_json) if req.policy_snapshot_json else cls._default_policy_values()

        if accepting:
            # Refresh live candidate stats under locks and score accepting offers cleanly
            scored_input: List[Dict[str, Any]] = []
            for off in accepting:
                usr = db.query(User).filter(User.id == off.agent_user_id).first()
                pres = db.query(AgentPresence).filter(AgentPresence.user_id == off.agent_user_id).first()
                veh = db.query(Vehicle).filter(Vehicle.id == off.eligible_vehicle_id).first() if off.eligible_vehicle_id else None
                stats = AgentPresenceService.get_or_create_stats(db, usr) if usr else None
                active_cnt = (
                    db.query(DeliveryAssignment.id)
                    .filter(
                        DeliveryAssignment.employee_id == off.agent_user_id,
                        DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                    )
                    .count()
                )
                live_idle = float(stats.available_waiting_seconds or 0.0) if stats else float(off.idle_time_snapshot_seconds or 0.0)
                if pres and pres.available_since_at:
                    since = ensure_utc(pres.available_since_at)
                    if since and now > since:
                        live_idle += (now - since).total_seconds()

                scored_input.append(
                    {
                        "offer_id": off.id,
                        "agent_user_id": off.agent_user_id,
                        "agent_name": usr.full_name if usr else f"Agent #{off.agent_user_id}",
                        "vehicle_id": off.eligible_vehicle_id,
                        "vehicle_utilization": (parcel.weight_kg / float(veh.max_weight_kg)) if (veh and veh.max_weight_kg) else 0.0,
                        "active_assignments": active_cnt,
                        "pickup_eta_seconds": float(off.pickup_eta_seconds or 600.0),
                        "is_degraded_estimate": bool(off.is_degraded_estimate),
                        "idle_seconds": live_idle,
                        "recent_available_seconds": float(stats.recent_available_working_seconds or 0.0) if stats else 0.0,
                        "recent_confirmed_assignments": int(stats.recent_confirmed_assignments or 0) if stats else 0,
                        "last_confirmed_assignment_at": ensure_utc(stats.last_confirmed_assignment_at) if stats else None,
                    }
                )

            ranked_accepting = score_candidates_gpfd(
                scored_input,
                dispatch_request_id=req.id,
                policy_version=req.policy_version,
                eta_weight=float(policy_snap.get("eta_weight", 0.40)),
                workload_weight=float(policy_snap.get("workload_weight", 0.30)),
                idle_weight=float(policy_snap.get("idle_weight", 0.20)),
                fairness_weight=float(policy_snap.get("fairness_weight", 0.10)),
                eta_cap_seconds=int(policy_snap.get("eta_cap_seconds", 1800)),
                idle_cap_seconds=int(policy_snap.get("idle_cap_seconds", 3600)),
                max_workload=int(policy_snap.get("max_agent_workload", 3)),
            )

            attempt_failures: List[Dict[str, Any]] = []
            winning_cand: Optional[Dict[str, Any]] = None
            confirmed_assignment: Optional[DeliveryAssignment] = None

            for cand in ranked_accepting:
                # Per-candidate revalidation inside savepoint
                pres = _lock_row(
                    db.query(AgentPresence).filter(AgentPresence.user_id == cand["agent_user_id"]), db
                ).first()
                if not pres or pres.availability_state != "AVAILABLE" or not pres.is_online:
                    attempt_failures.append({"agent_id": cand["agent_user_id"], "reason": "Agent became offline/unavailable before confirmation"})
                    continue

                sp = db.begin_nested()
                is_last_mile = str(req.assignment_type or "PICKUP").upper() == "LAST_MILE"
                target_assign_type = AssignmentType.LAST_MILE if is_last_mile else AssignmentType.PICKUP
                try:
                    assignment = AssignmentService.assign_parcel_internal(
                        db=db,
                        actor=None,
                        parcel_id=parcel.id,
                        employee_id=cand["agent_user_id"],
                        vehicle_id=cand.get("vehicle_id"),
                        assignment_type=target_assign_type,
                        assignment_source="AUTO_DISPATCH",
                        dispatch_request_id=req.id,
                        notes=f"GPFD auto-assigned {target_assign_type.value} wave #{req.current_wave_number} (score {cand['decision_score']:.2f}/100)",
                        bypass_actor_check=True,
                        allow_cross_branch=bool(policy_snap.get("allow_cross_branch", False)),
                        allow_cross_company=bool(policy_snap.get("allow_cross_company", False)),
                        max_concurrent_workload=int(policy_snap.get("max_agent_workload", 3)),
                        defer_status_transition=is_last_mile,
                        commit=False,
                    )
                    if is_last_mile:
                        # Create pending two-party collection handover at Destination Branch (parcel becomes OUT_FOR_DELIVERY only upon handover)
                        import secrets as _sec
                        dest_branch_id = parcel.dest_branch_id or req.origin_branch_id
                        existing_ho = (
                            db.query(CustodyHandover)
                            .filter(
                                CustodyHandover.parcel_id == parcel.id,
                                CustodyHandover.handover_type == "BRANCH_TO_LAST_MILE_AGENT",
                                CustodyHandover.status == "INITIATED",
                            )
                            .first()
                        )
                        if not existing_ho:
                            branch_clerk = (
                                db.query(User)
                                .filter(
                                    User.organization_id == req.organization_id,
                                    User.is_active == True,
                                    User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
                                )
                                .order_by(User.id.asc())
                                .first()
                            )
                            db.add(
                                CustodyHandover(
                                    organization_id=req.organization_id,
                                    parcel_id=parcel.id,
                                    branch_id=dest_branch_id,
                                    vehicle_id=cand.get("vehicle_id"),
                                    handover_type="BRANCH_TO_LAST_MILE_AGENT",
                                    status="INITIATED",
                                    handover_code=f"HO-LM-{parcel.id}-{_sec.token_hex(4).upper()}",
                                    initiated_by_id=branch_clerk.id if branch_clerk else cand["agent_user_id"],
                                    received_by_id=cand["agent_user_id"],
                                    notes="Awaiting Destination Branch to Last-Mile Agent physical QR collection handover",
                                )
                            )
                    sp.commit()
                    winning_cand = cand
                    confirmed_assignment = assignment
                    break
                except HTTPException as exc:
                    sp.rollback()
                    attempt_failures.append({"agent_id": cand["agent_user_id"], "reason": str(exc.detail)})
                except Exception as exc:
                    sp.rollback()
                    attempt_failures.append({"agent_id": cand["agent_user_id"], "reason": str(exc)})

            if winning_cand is not None and confirmed_assignment is not None:
                winner_offer = next((o for o in wave_offers if o.id == winning_cand["offer_id"]), None)
                if winner_offer:
                    winner_offer.offer_status = "SELECTED"
                    winner_offer.decision_score = winning_cand["decision_score"]
                    winner_offer.eta_score = winning_cand["eta_score"]
                    winner_offer.workload_score = winning_cand["workload_score"]
                    winner_offer.idle_score = winning_cand["idle_score"]
                    winner_offer.fairness_score = winning_cand["fairness_score"]
                    winner_offer.closure_reason = "Selected as winning GPFD candidate"

                for other in wave_offers:
                    if winner_offer and other.id == winner_offer.id:
                        continue
                    if other.offer_status == "ACCEPTED_PENDING_CONFIRMATION":
                        other.offer_status = "NOT_SELECTED"
                        other.closure_reason = "This pickup was assigned to another eligible agent"
                        cls._emit_outbox(
                            db,
                            organization_id=req.organization_id,
                            target_user_id=other.agent_user_id,
                            dispatch_request_id=req.id,
                            offer_id=other.id,
                            event_type="dispatch.offer.not_selected",
                            payload={
                                "offer_id": other.id,
                                "dispatch_request_id": req.id,
                                "message": "This pickup was assigned to another eligible agent.",
                            },
                        )

                # Update winner presence & statistics
                winner_user = db.query(User).filter(User.id == winning_cand["agent_user_id"]).first()
                winner_pres = db.query(AgentPresence).filter(AgentPresence.user_id == winning_cand["agent_user_id"]).first()
                if winner_user:
                    stats = AgentPresenceService.get_or_create_stats(db, winner_user)
                    if winner_pres:
                        AgentPresenceService._accrue_waiting_time(db, winner_pres, stats, now)
                        winner_pres.availability_state = "ON_TRIP"
                        winner_pres.is_available = False
                        winner_pres.available_since_at = None
                        winner_pres.active_task_count = int(winner_pres.active_task_count or 0) + 1
                    stats.recent_confirmed_assignments = int(stats.recent_confirmed_assignments or 0) + 1
                    stats.last_confirmed_assignment_at = now
                    stats.available_waiting_seconds = 0.0
                    stats.current_workload = int(stats.current_workload or 0) + 1
                    winner_user.availability_status = "ON_TRIP"

                # Prepare Leg 1 pickup route geometry on existing ShipmentJourney if present
                cls._sync_journey_pickup_leg(db, parcel, req, confirmed_assignment, winner_pres, now)

                eta_source = winner_offer.eta_source if winner_offer else "OSRM_TABLE"
                summary = build_decision_summary(winning_cand, ranked_accepting, eta_source)
                req.dispatch_status = "ASSIGNED"
                req.winning_agent_id = winning_cand["agent_user_id"]
                req.confirmed_assignment_id = confirmed_assignment.id
                req.finalized_at = now
                req.decision_summary = summary
                req.decision_details_json = json.dumps(
                    {
                        "wave_number": req.current_wave_number,
                        "search_radius_m": req.current_search_radius_m,
                        "policy_version": req.policy_version,
                        "assignment_source": "AUTO_DISPATCH",
                        "selected_agent_id": winning_cand["agent_user_id"],
                        "ranked_accepting": ranked_accepting,
                        "skipped_during_finalization": attempt_failures,
                    },
                    default=str,
                )
                req.version_number = int(req.version_number or 1) + 1

                record_audit_log(
                    db,
                    action="AUTO_DISPATCH_ASSIGNED",
                    resource_type="DISPATCH_REQUEST",
                    resource_id=str(req.id),
                    actor=None,
                    organization_id=req.organization_id,
                    details={
                        "parcel_id": parcel.id,
                        "tracking_number": parcel.tracking_number,
                        "assignment_id": confirmed_assignment.id,
                        "winning_agent_id": req.winning_agent_id,
                        "wave": req.current_wave_number,
                    },
                )

                # Confirm events: winner, customer, managers
                cls._emit_outbox(
                    db,
                    organization_id=req.organization_id,
                    target_user_id=winning_cand["agent_user_id"],
                    dispatch_request_id=req.id,
                    offer_id=winner_offer.id if winner_offer else None,
                    event_type="dispatch.assignment.confirmed",
                    payload={
                        "dispatch_request_id": req.id,
                        "assignment_id": confirmed_assignment.id,
                        "parcel_id": parcel.id,
                        "tracking_number": parcel.tracking_number,
                        "vehicle_id": confirmed_assignment.vehicle_id,
                        "sender_name": parcel.sender_name,
                        "sender_phone": parcel.sender_phone,
                        "sender_address": parcel.sender_address,
                        "pickup_latitude": req.pickup_latitude,
                        "pickup_longitude": req.pickup_longitude,
                        "message": "Assignment Confirmed.",
                    },
                )
                if parcel.customer_id:
                    cls._emit_outbox(
                        db,
                        organization_id=req.organization_id,
                        target_user_id=parcel.customer_id,
                        dispatch_request_id=req.id,
                        event_type="dispatch.assignment.confirmed",
                        payload={
                            "dispatch_request_id": req.id,
                            "tracking_number": parcel.tracking_number,
                            "agent_name": winner_user.full_name if winner_user else "Assigned Agent",
                            "customer_message": "Your pickup agent has been assigned.",
                        },
                    )
                try:
                    from app.services.notification_service import NotificationService

                    if winner_user:
                        NotificationService.send_in_app_to_user(
                            db,
                            winner_user,
                            organization_id=req.organization_id,
                            branch_id=req.origin_branch_id,
                            parcel_id=parcel.id,
                            category="DISPATCH_ASSIGNMENT",
                            severity="INFO",
                            title=f"Assignment Confirmed: {parcel.tracking_number}",
                            message_body=(
                                f"Navigate to {'Destination Branch collection' if str(req.assignment_type).upper() == 'LAST_MILE' else parcel.sender_address} "
                                f"for {parcel.tracking_number}."
                            ),
                            template_id="AGENT_TASK_ASSIGNED",
                            action_url="/driver",
                            dedup_key=f"gpfd:assign:{confirmed_assignment.id}:agent:{winner_user.id}",
                        )
                    if parcel.customer_id:
                        cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
                        if cust_u:
                            NotificationService.send_in_app_to_user(
                                db,
                                cust_u,
                                organization_id=req.organization_id,
                                branch_id=req.origin_branch_id,
                                parcel_id=parcel.id,
                                category="PARCEL_UPDATE",
                                severity="INFO",
                                title=f"Pickup Agent Assigned: {parcel.tracking_number}",
                                message_body="Your pickup agent has been assigned.",
                                template_id="CUSTOMER_AGENT_ASSIGNED",
                                action_url=f"/tracking?number={parcel.tracking_number}",
                                dedup_key=f"gpfd:assign:{confirmed_assignment.id}:cust:{cust_u.id}",
                            )
                except Exception:
                    pass
                cls._emit_outbox(
                    db,
                    organization_id=req.organization_id,
                    target_user_id=None,
                    dispatch_request_id=req.id,
                    event_type="dispatch.assignment.confirmed",
                    payload={
                        "dispatch_request_id": req.id,
                        "assignment_id": confirmed_assignment.id,
                        "tracking_number": parcel.tracking_number,
                        "winning_agent_id": winning_cand["agent_user_id"],
                        "decision_summary": summary,
                    },
                )
                db.commit()
                db.refresh(req)
                cls.publish_pending_outbox(db)
                return req

        # No accepting candidates remained eligible — expand radius or escalate cleanly
        max_r = int(policy_snap.get("max_radius_meters", 5000))
        steps = parse_radius_steps(str(policy_snap.get("radius_steps_meters", "1000,2000,3000,5000")), max_r)
        next_radii = [r for r in steps if r > int(req.current_search_radius_m or 1000)]
        deadline = ensure_utc(req.overall_deadline_at) or (ensure_utc(req.created_at) + timedelta(seconds=int(settings.DISPATCH_MAX_DURATION_SECONDS)))

        if next_radii and now < deadline:
            req.current_search_radius_m = next_radii[0]
            req.dispatch_status = "RETRY_PENDING"
            req.next_execution_at = now
            req.version_number = int(req.version_number or 1) + 1
            cls._emit_outbox(
                db,
                organization_id=req.organization_id,
                target_user_id=None,
                dispatch_request_id=req.id,
                event_type="dispatch.request.retrying",
                payload={
                    "dispatch_request_id": req.id,
                    "tracking_number": parcel.tracking_number,
                    "next_radius_meters": next_radii[0],
                },
            )
            db.commit()
            # Execute expanded wave immediately if invoked cleanly, plus durable job
            return cls.execute_dispatch_wave(db, req.id, osrm_adapter=osrm_adapter, now_utc=now)

        reason = (
            "All nearby offers were declined"
            if any(o.offer_status == "DECLINED" for o in wave_offers)
            else f"No eligible agent accepted within {req.current_search_radius_m}m max search radius"
        )
        req.dispatch_status = "MANUAL_ASSIGNMENT_REQUIRED"
        req.failure_reason = reason
        req.version_number = int(req.version_number or 1) + 1
        cls._notify_managers_manual_fallback(db, req, parcel, reason)
        db.commit()
        db.refresh(req)
        cls.publish_pending_outbox(db)
        return req

    @staticmethod
    def _sync_journey_pickup_leg(
        db: Session,
        parcel: Parcel,
        req: DispatchRequest,
        assignment: DeliveryAssignment,
        winner_pres: Optional[AgentPresence],
        now_utc: datetime,
    ) -> None:
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if not journey:
            return
        is_last_mile = str(req.assignment_type or "PICKUP").upper() == "LAST_MILE"
        target_leg_type = "DEST_BRANCH_TO_CONSIGNEE" if is_last_mile else "PICKUP_TO_SENDER"
        leg1 = (
            db.query(ShipmentLeg)
            .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == target_leg_type)
            .first()
        )
        if leg1:
            if is_last_mile:
                src_lat = float(req.pickup_latitude)
                src_lng = float(req.pickup_longitude)
                dst_lat = float(parcel.dest_latitude or req.pickup_latitude)
                dst_lng = float(parcel.dest_longitude or req.pickup_longitude)
            else:
                src_lat = (
                    float(winner_pres.current_latitude)
                    if (winner_pres and winner_pres.current_latitude is not None)
                    else float(req.pickup_latitude)
                )
                src_lng = (
                    float(winner_pres.current_longitude)
                    if (winner_pres and winner_pres.current_longitude is not None)
                    else float(req.pickup_longitude)
                )
                dst_lat = float(req.pickup_latitude)
                dst_lng = float(req.pickup_longitude)
            try:
                alts = compute_alternative_road_routes(
                    src_lat, src_lng, dst_lat, dst_lng, max_alternatives=3
                )
                leg1.alternatives_json = json.dumps(alts["alternatives"])
                leg1.selected_alternative_id = alts["selected_alternative_id"]
                if alts["alternatives"]:
                    leg1.estimated_distance_km = alts["alternatives"][0]["distance_km"]
                    leg1.estimated_duration_min = alts["alternatives"][0]["duration_min"]
            except Exception:
                pass
            leg1.source_lat = src_lat
            leg1.source_lng = src_lng
            leg1.assigned_agent_id = assignment.employee_id
            leg1.assigned_vehicle_id = assignment.vehicle_id
            leg1.status = "IN_PROGRESS" if not is_last_mile else "ASSIGNED"
            leg1.started_at = now_utc
        journey.journey_status = "IN_PROGRESS"
        journey.current_leg_sequence = leg1.sequence_order if leg1 else 1

    @classmethod
    def manual_assign_dispatch_request(
        cls,
        db: Session,
        current_user: User,
        dispatch_request_id: int,
        agent_id: int,
        vehicle_id: Optional[int] = None,
        reason: str = "Authorized manual dispatch override",
    ) -> Dict[str, Any]:
        """Override an active/manual-queue DispatchRequest via shared transactional AssignmentService."""
        if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=403, detail="Unauthorized to manually assign dispatch requests")

        now = datetime.now(timezone.utc)
        req = _lock_row(db.query(DispatchRequest).filter(DispatchRequest.id == dispatch_request_id), db).first()
        if not req:
            raise HTTPException(status_code=404, detail="Dispatch request not found")

        if current_user.role != UserRole.SUPER_ADMIN and req.organization_id != current_user.organization_id:
            raise HTTPException(status_code=404, detail="Dispatch request not found")

        if req.dispatch_status in {"ASSIGNED", "CANCELLED"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Dispatch request is already '{req.dispatch_status}'",
            )

        parcel = db.query(Parcel).filter(Parcel.id == req.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found")

        is_last_mile = str(req.assignment_type or "PICKUP").upper() == "LAST_MILE"
        assignment = AssignmentService.assign_parcel_internal(
            db=db,
            actor=current_user,
            parcel_id=req.parcel_id,
            employee_id=agent_id,
            vehicle_id=vehicle_id,
            assignment_type=AssignmentType.LAST_MILE if is_last_mile else AssignmentType.PICKUP,
            assignment_source="MANUAL_ASSIGNMENT",
            dispatch_request_id=req.id,
            notes=reason,
            bypass_actor_check=False,
            commit=False,
        )

        # Auto-resolve any open escalation exception for this dispatch request
        db.execute(
            update(OperationalException)
            .where(
                OperationalException.dispatch_request_id == req.id,
                OperationalException.status.in_(["OPEN", "ASSIGNED"]),
            )
            .values(
                status="RESOLVED",
                resolved_by_id=current_user.id,
                resolved_at=now,
                resolution_notes=f"Manually assigned to agent #{agent_id}: {reason}",
            )
        )

        # Revoke any open automatic offers & pending jobs
        open_offers = (
            db.query(DispatchOffer)
            .filter(
                DispatchOffer.dispatch_request_id == req.id,
                DispatchOffer.offer_status.in_(["PENDING", "ACCEPTED_PENDING_CONFIRMATION"]),
            )
            .all()
        )
        for off in open_offers:
            off.offer_status = "REVOKED"
            off.closure_reason = f"Manually assigned by {current_user.full_name}"
            cls._emit_outbox(
                db,
                organization_id=req.organization_id,
                target_user_id=off.agent_user_id,
                dispatch_request_id=req.id,
                offer_id=off.id,
                event_type="dispatch.offer.revoked",
                payload={"offer_id": off.id, "dispatch_request_id": req.id, "reason": off.closure_reason},
            )

        db.execute(
            update(DispatchJob)
            .where(DispatchJob.dispatch_request_id == req.id, DispatchJob.status == "QUEUED")
            .values(status="CANCELLED")
        )

        req.dispatch_status = "ASSIGNED"
        req.winning_agent_id = agent_id
        req.confirmed_assignment_id = assignment.id
        req.finalized_at = now
        req.decision_summary = f"Manual assignment by {current_user.full_name}: {reason}"
        req.version_number = int(req.version_number or 1) + 1

        record_audit_log(
            db,
            action="DISPATCH_MANUAL_ASSIGNED",
            resource_type="DISPATCH_REQUEST",
            resource_id=str(req.id),
            actor=current_user,
            organization_id=req.organization_id,
            details={"assignment_id": assignment.id, "agent_id": agent_id, "reason": reason},
        )
        cls._emit_outbox(
            db,
            organization_id=req.organization_id,
            target_user_id=agent_id,
            dispatch_request_id=req.id,
            event_type="dispatch.assignment.confirmed",
            payload={
                "dispatch_request_id": req.id,
                "assignment_id": assignment.id,
                "tracking_number": parcel.tracking_number,
                "sender_address": parcel.sender_address,
                "sender_phone": parcel.sender_phone,
                "message": "Manual pickup assignment confirmed.",
            },
        )
        if parcel.customer_id:
            cls._emit_outbox(
                db,
                organization_id=req.organization_id,
                target_user_id=parcel.customer_id,
                dispatch_request_id=req.id,
                event_type="dispatch.assignment.confirmed",
                payload={
                    "dispatch_request_id": req.id,
                    "tracking_number": parcel.tracking_number,
                    "customer_message": "Pickup agent assigned",
                },
            )
        db.commit()
        db.refresh(req)
        cls.publish_pending_outbox(db)
        return {"dispatch_request": cls.serialize_request(db, req), "assignment_id": assignment.id}

    @classmethod
    def cancel_dispatch_for_parcel(
        cls,
        db: Session,
        parcel: Parcel,
        actor: Optional[User],
        reason: str = "Cancelled prior to pickup",
        commit: bool = True,
    ) -> Optional[DispatchRequest]:
        """Atomically cancel active dispatch requests, revoke open offers, and release pre-pickup reservations."""
        now = datetime.now(timezone.utc)
        req = _lock_row(
            db.query(DispatchRequest).filter(
                DispatchRequest.parcel_id == parcel.id,
                DispatchRequest.dispatch_status.in_(
                    list(ACTIVE_DISPATCH_STATUSES | {"ASSIGNED", "MANUAL_ASSIGNMENT_REQUIRED"})
                ),
            ),
            db,
        ).first()
        if not req:
            return None

        # Only release prior to physical PICKED_UP
        if parcel.delivery_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.CANCELLED}:
            return req

        open_offers = (
            db.query(DispatchOffer)
            .filter(
                DispatchOffer.dispatch_request_id == req.id,
                DispatchOffer.offer_status.in_(["PENDING", "ACCEPTED_PENDING_CONFIRMATION", "SELECTED"]),
            )
            .all()
        )
        for off in open_offers:
            off.offer_status = "REVOKED"
            off.closure_reason = reason
            cls._emit_outbox(
                db,
                organization_id=req.organization_id,
                target_user_id=off.agent_user_id,
                dispatch_request_id=req.id,
                offer_id=off.id,
                event_type="dispatch.offer.revoked",
                payload={"offer_id": off.id, "tracking_number": parcel.tracking_number, "reason": "Order Cancelled"},
            )

        if req.confirmed_assignment_id:
            da = db.query(DeliveryAssignment).filter(DeliveryAssignment.id == req.confirmed_assignment_id).first()
            if da and da.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}:
                da.status = AssignmentStatus.CANCELLED
                da.completed_at = now
                da.notes = reason
                if da.vehicle:
                    da.vehicle.status = VehicleStatus.AVAILABLE
                pres = db.query(AgentPresence).filter(AgentPresence.user_id == da.employee_id).first()
                if pres:
                    pres.active_task_count = max(0, int(pres.active_task_count or 1) - 1)
                    if pres.availability_state == "ON_TRIP" and pres.active_task_count == 0:
                        pres.availability_state = "AVAILABLE"
                        pres.is_available = True
                        pres.available_since_at = now
                    if da.employee:
                        da.employee.availability_status = pres.availability_state

        db.execute(
            update(DispatchJob)
            .where(DispatchJob.dispatch_request_id == req.id, DispatchJob.status == "QUEUED")
            .values(status="CANCELLED")
        )
        req.dispatch_status = "CANCELLED"
        req.failure_reason = reason
        req.version_number = int(req.version_number or 1) + 1
        cls._emit_outbox(
            db,
            organization_id=req.organization_id,
            target_user_id=None,
            dispatch_request_id=req.id,
            event_type="dispatch.request.cancelled",
            payload={"dispatch_request_id": req.id, "tracking_number": parcel.tracking_number, "reason": reason},
        )
        if actor:
            record_audit_log(
                db,
                action="DISPATCH_CANCELLED",
                resource_type="DISPATCH_REQUEST",
                resource_id=str(req.id),
                actor=actor,
                organization_id=req.organization_id,
                details={"reason": reason, "tracking_number": parcel.tracking_number},
            )
        if commit:
            db.commit()
            db.refresh(req)
            cls.publish_pending_outbox(db)
        else:
            db.flush()
        return req

    @classmethod
    def retry_dispatch_request(
        cls,
        db: Session,
        current_user: User,
        dispatch_request_id: int,
    ) -> DispatchRequest:
        if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=403, detail="Unauthorized to retry dispatch request")
        req = db.query(DispatchRequest).filter(DispatchRequest.id == dispatch_request_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="Dispatch request not found")
        if current_user.role != UserRole.SUPER_ADMIN and req.organization_id != current_user.organization_id:
            raise HTTPException(status_code=404, detail="Dispatch request not found")
        if req.dispatch_status == "ASSIGNED":
            raise HTTPException(status_code=409, detail="Dispatch request is already ASSIGNED")

        now = datetime.now(timezone.utc)
        pol = cls.get_effective_policy(db, req.organization_id)
        req.dispatch_status = "RETRY_PENDING"
        req.current_search_radius_m = int(pol.initial_radius_meters)
        req.overall_deadline_at = now + timedelta(seconds=int(pol.max_dispatch_duration_seconds or settings.DISPATCH_MAX_DURATION_SECONDS))
        req.next_execution_at = now
        req.failure_reason = None
        db.commit()
        return cls.execute_dispatch_wave(db, req.id, now_utc=now)

    @classmethod
    def serialize_offer_for_agent(
        cls,
        db: Session,
        offer: DispatchOffer,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Mask full sender address & phone until offer_status == 'SELECTED' (§26)."""
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        parcel = db.query(Parcel).filter(Parcel.id == offer.parcel_id).first()
        org = db.query(Organization).filter(Organization.id == offer.organization_id).first()
        req = db.query(DispatchRequest).filter(DispatchRequest.id == offer.dispatch_request_id).first()
        veh = db.query(Vehicle).filter(Vehicle.id == offer.eligible_vehicle_id).first() if offer.eligible_vehicle_id else None

        exp = ensure_utc(offer.expires_at)
        seconds_remaining = max(0, int((exp - now).total_seconds())) if exp and offer.offer_status == "PENDING" else 0
        is_confirmed = offer.offer_status == "SELECTED"

        return {
            "offer_id": offer.id,
            "dispatch_request_id": offer.dispatch_request_id,
            "parcel_id": offer.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "company_name": org.name if org else f"Company #{offer.organization_id}",
            "wave_number": offer.wave_number,
            "offer_status": offer.offer_status,
            "dispatch_status": req.dispatch_status if req else None,
            "confirmed_assignment_id": req.confirmed_assignment_id if (is_confirmed and req) else None,
            "straight_line_distance_m": offer.straight_line_distance_m,
            "road_distance_m": offer.road_distance_m,
            "pickup_eta_seconds": offer.pickup_eta_seconds,
            "eta_source": offer.eta_source,
            "is_degraded_estimate": bool(offer.is_degraded_estimate),
            "parcel_category": parcel.parcel_category if parcel else "Standard",
            "weight_kg": parcel.weight_kg if parcel else None,
            "required_vehicle_type": veh.vehicle_type.value if (veh and veh.vehicle_type) else None,
            "vehicle_number": veh.vehicle_number if (is_confirmed and veh) else None,
            "pickup_window_start": parcel.pickup_window_start.isoformat() if (parcel and parcel.pickup_window_start) else None,
            "pickup_window_end": parcel.pickup_window_end.isoformat() if (parcel and parcel.pickup_window_end) else None,
            "offered_at": ensure_utc(offer.offered_at).isoformat() if offer.offered_at else None,
            "expires_at": exp.isoformat() if exp else None,
            "seconds_remaining": seconds_remaining,
            "pii_masked": not is_confirmed,
            "pickup_area": mask_pickup_locality(parcel.sender_address, parcel.sender_city, parcel.sender_pincode) if parcel else None,
            "sender_name": (parcel.sender_name if is_confirmed else "Consignor (masked until confirmed)") if parcel else None,
            "sender_phone": (parcel.sender_phone if is_confirmed else mask_phone_partial(parcel.sender_phone)) if parcel else None,
            "sender_address": (parcel.sender_address if is_confirmed else mask_pickup_locality(parcel.sender_address, parcel.sender_city, parcel.sender_pincode)) if parcel else None,
            "pickup_latitude": (req.pickup_latitude if is_confirmed and req else (round(req.pickup_latitude, 2) if req else None)),
            "pickup_longitude": (req.pickup_longitude if is_confirmed and req else (round(req.pickup_longitude, 2) if req else None)),
            "closure_reason": offer.closure_reason,
        }

    @classmethod
    def serialize_request(cls, db: Session, req: DispatchRequest, include_offers: bool = True) -> Dict[str, Any]:
        parcel = db.query(Parcel).filter(Parcel.id == req.parcel_id).first()
        org = db.query(Organization).filter(Organization.id == req.organization_id).first()
        branch = db.query(Branch).filter(Branch.id == req.origin_branch_id).first() if req.origin_branch_id else None
        winner = db.query(User).filter(User.id == req.winning_agent_id).first() if req.winning_agent_id else None
        offers_list = []
        if include_offers:
            offers = (
                db.query(DispatchOffer)
                .filter(DispatchOffer.dispatch_request_id == req.id)
                .order_by(DispatchOffer.wave_number.desc(), DispatchOffer.decision_score.desc())
                .all()
            )
            for o in offers:
                u = db.query(User).filter(User.id == o.agent_user_id).first()
                offers_list.append(
                    {
                        "offer_id": o.id,
                        "wave_number": o.wave_number,
                        "agent_user_id": o.agent_user_id,
                        "agent_name": u.full_name if u else f"Agent #{o.agent_user_id}",
                        "vehicle_id": o.eligible_vehicle_id,
                        "offer_status": o.offer_status,
                        "straight_line_distance_m": o.straight_line_distance_m,
                        "road_distance_m": o.road_distance_m,
                        "pickup_eta_seconds": o.pickup_eta_seconds,
                        "eta_source": o.eta_source,
                        "eta_score": o.eta_score,
                        "workload_score": o.workload_score,
                        "idle_score": o.idle_score,
                        "fairness_score": o.fairness_score,
                        "decision_score": o.decision_score,
                        "closure_reason": o.closure_reason,
                        "expires_at": ensure_utc(o.expires_at).isoformat() if o.expires_at else None,
                    }
                )
        return {
            "id": req.id,
            "parcel_id": req.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "parcel_status": parcel.delivery_status.value if parcel else None,
            "sender_city": parcel.sender_city if parcel else None,
            "sender_district": parcel.sender_district if parcel else None,
            "weight_kg": parcel.weight_kg if parcel else None,
            "organization_id": req.organization_id,
            "organization_name": org.name if org else f"Org #{req.organization_id}",
            "origin_branch_id": req.origin_branch_id,
            "origin_branch_name": branch.branch_name if branch else None,
            "assignment_type": req.assignment_type,
            "dispatch_status": req.dispatch_status,
            "current_search_radius_m": req.current_search_radius_m,
            "current_wave_number": req.current_wave_number,
            "attempt_count": req.attempt_count,
            "winning_agent_id": req.winning_agent_id,
            "winning_agent_name": winner.full_name if winner else None,
            "confirmed_assignment_id": req.confirmed_assignment_id,
            "policy_version": req.policy_version,
            "decision_summary": req.decision_summary,
            "decision_details": json.loads(req.decision_details_json) if req.decision_details_json else None,
            "failure_reason": req.failure_reason,
            "created_at": ensure_utc(req.created_at).isoformat() if req.created_at else None,
            "finalized_at": ensure_utc(req.finalized_at).isoformat() if req.finalized_at else None,
            "offers": offers_list,
        }

    @classmethod
    def get_customer_pickup_status(
        cls,
        db: Session,
        parcel: Parcel,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Privacy-preserving customer pickup status & active pickup leg tracking (§29, §30)."""
        now = ensure_utc(now_utc) or datetime.now(timezone.utc)
        req = (
            db.query(DispatchRequest)
            .filter(DispatchRequest.parcel_id == parcel.id)
            .order_by(DispatchRequest.id.desc())
            .first()
        )
        msg = "Booking confirmed"
        if parcel.delivery_status == ParcelStatus.PICKED_UP or parcel.delivery_status == ParcelStatus.AT_ORIGIN_BRANCH:
            msg = "Parcel collected"
        elif parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED:
            msg = "Agent travelling to pickup location"
        elif req:
            if req.dispatch_status in {"PENDING", "SEARCHING", "OFFERING"}:
                msg = "Finding a nearby delivery agent"
            elif req.dispatch_status in {"COLLECTING_RESPONSES", "FINALIZING"}:
                msg = "Waiting for pickup confirmation"
            elif req.dispatch_status == "ASSIGNED":
                msg = "Pickup agent assigned"
            elif req.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED":
                msg = "Pickup rescheduled"

        active_agent = None
        if parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED and req and req.winning_agent_id:
            agent = db.query(User).filter(User.id == req.winning_agent_id).first()
            pres = db.query(AgentPresence).filter(AgentPresence.user_id == req.winning_agent_id).first()
            last_gps = ensure_utc(pres.last_gps_at) if pres else None
            gps_age_s = max(0, int((now - last_gps).total_seconds())) if last_gps else None
            active_agent = {
                "agent_name": agent.full_name if agent else "Assigned Pickup Partner",
                "agent_phone": agent.phone if agent else None,
                "latitude": pres.current_latitude if (pres and pres.availability_state in {"AVAILABLE", "BUSY", "ON_TRIP"}) else None,
                "longitude": pres.current_longitude if (pres and pres.availability_state in {"AVAILABLE", "BUSY", "ON_TRIP"}) else None,
                "last_location_update_utc": last_gps.isoformat() if last_gps else None,
                "last_location_update_ist": last_gps.astimezone(IST_TZ).strftime("%d %b %Y %H:%M:%S IST") if last_gps else None,
                "gps_stale": bool(gps_age_s is None or gps_age_s > 60),
            }

        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "dispatch_status": req.dispatch_status if req else None,
            "customer_message": msg,
            "pickup_latitude": parcel.origin_latitude,
            "pickup_longitude": parcel.origin_longitude,
            "assigned_agent": active_agent,
        }

    @classmethod
    def dispatch_last_mile_zone_batch(
        cls,
        db: Session,
        actor_user: User,
        hub_id: int,
        *,
        zone_key: Optional[str] = None,
        osrm_adapter: Optional[OSRMAdapter] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Last-mile spatial zone clustering + shared GPFD allocation:
        Groups ready destination parcels by delivery_zone_key and queues GPFD LAST_MILE offers
        to nearby eligible agents using the same offer/timeout/fairness engine.
        """
        from app.services.hub_orchestration_service import compute_delivery_zone_key

        hub = db.query(Branch).filter(Branch.id == hub_id).first()
        if not hub:
            raise HTTPException(status_code=404, detail="Destination hub/branch not found")
        if actor_user.role != UserRole.SUPER_ADMIN and actor_user.organization_id != hub.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized across organizations")

        ready_parcels = (
            db.query(Parcel)
            .filter(
                Parcel.current_owner_organization_id == hub.organization_id,
                Parcel.delivery_status.in_(
                    [ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.SORTED]
                ),
            )
            .all()
        )
        # Filter parcels physically at this destination branch/hub
        scoped = []
        for p in ready_parcels:
            if (p.current_branch_id or p.dest_branch_id) != hub.id:
                continue
            zk = p.delivery_zone_key or compute_delivery_zone_key(
                p.receiver_city, p.receiver_pincode, p.dest_latitude, p.dest_longitude
            )
            p.delivery_zone_key = zk
            if zone_key and zk != zone_key:
                continue
            scoped.append(p)

        clusters: Dict[str, List[int]] = {}
        enqueued_requests: List[int] = []
        for p in scoped:
            clusters.setdefault(p.delivery_zone_key or "DEFAULT", []).append(p.id)
            req = cls.enqueue_for_parcel(
                db=db,
                parcel=p,
                assignment_type=AssignmentType.LAST_MILE.value,
                idempotency_key=f"parcel:{p.id}:LAST_MILE:{hub.id}",
                commit=False,
            )
            enqueued_requests.append(req.id)

        processed = 0
        for req_id in enqueued_requests:
            req_obj = db.query(DispatchRequest).filter(DispatchRequest.id == req_id).first()
            if req_obj and req_obj.dispatch_status in {"PENDING", "SEARCHING", "RETRY_PENDING"}:
                cls.process_dispatch_wave(db, req_obj, osrm_adapter=osrm_adapter, commit=False)
                processed += 1

        if commit:
            db.commit()
        return {
            "hub_id": hub.id,
            "clusters": {k: len(v) for k, v in clusters.items()},
            "enqueued_count": len(enqueued_requests),
            "waves_dispatched": processed,
        }
