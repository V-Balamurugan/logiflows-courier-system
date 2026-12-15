"""Reverse Logistics Engine: max delivery attempts -> Return to Origin (RTO), reverse journey planning, and sender return POD."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.dispatch_network import DeliveryAttempt, ShipmentJourney, ShipmentLeg
from app.models.enums import AssignmentStatus, ParcelStatus, UserRole
from app.models.lifecycle import OperationalException
from app.models.parcel import Parcel
from app.models.user import User
from app.services.assignment_service import _lock_row
from app.services.audit_service import record_audit_log
from app.services.hub_orchestration_service import OPERATOR_ROLES, HubOrchestrationService, compute_parcel_volume_cbm
from app.services.notification_service import NotificationService
from app.services.outbox_service import OutboxService
from app.services.state_machine import ShipmentStateMachine

DEFAULT_MAX_DELIVERY_ATTEMPTS = 3


class ReverseLogisticsService:
    """Manages failed delivery attempts, RTO return journey creation preserving forward legs, and return completion."""

    @classmethod
    def record_delivery_failure_or_rto(
        cls,
        db: Session,
        current_user: User,
        parcel_ref: str | int,
        *,
        reason: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        force_rto: bool = False,
        max_attempts: int = DEFAULT_MAX_DELIVERY_ATTEMPTS,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Log DeliveryAttempt; transition parcel to DELIVERY_FAILED, and automatically initiate
        RETURN_TO_ORIGIN + reverse return legs if attempt limit reached or consignee refused (force_rto).
        """
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role to record delivery failure")

        parcel = HubOrchestrationService._resolve_parcel(db, parcel_ref, lock=True)
        org_id = HubOrchestrationService._parcel_org_id(parcel)
        HubOrchestrationService._assert_org_access(current_user, org_id)

        prior_attempts = (
            db.query(DeliveryAttempt).filter(DeliveryAttempt.parcel_id == parcel.id).count()
        )
        attempt_num = prior_attempts + 1
        now = datetime.now(timezone.utc)

        attempt = DeliveryAttempt(
            organization_id=org_id,
            parcel_id=parcel.id,
            agent_id=current_user.id,
            vehicle_id=parcel.current_vehicle_id,
            attempt_number=attempt_num,
            status="FAILED",
            failure_reason=reason[:255],
            latitude=latitude,
            longitude=longitude,
            notes=reason,
            attempted_at=now,
        )
        db.add(attempt)

        if parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
            ShipmentStateMachine.transition(
                db=db,
                current_user=current_user,
                parcel=parcel,
                to_status=ParcelStatus.DELIVERY_FAILED,
                remarks=f"Delivery attempt #{attempt_num} failed: {reason}",
                branch_id=parcel.current_branch_id or parcel.dest_branch_id,
                latitude=latitude,
                longitude=longitude,
                source="DELIVERY_ATTEMPT",
                commit=False,
            )

        trigger_rto = force_rto or (attempt_num >= max_attempts)
        return_legs_created = 0
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()

        if trigger_rto:
            if parcel.delivery_status != ParcelStatus.RETURN_TO_ORIGIN and ShipmentStateMachine.is_transition_allowed(
                parcel.delivery_status, ParcelStatus.RETURN_TO_ORIGIN
            ):
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=parcel,
                    to_status=ParcelStatus.RETURN_TO_ORIGIN,
                    remarks=f"RTO triggered after attempt #{attempt_num}: {reason}",
                    branch_id=parcel.current_branch_id or parcel.dest_branch_id,
                    latitude=latitude,
                    longitude=longitude,
                    source="REVERSE_LOGISTICS",
                    commit=False,
                    allow_system_transition=True,
                )

            # Cancel pending last-mile assignment cleanly
            for assign in (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .all()
            ):
                assign.status = AssignmentStatus.FAILED
                assign.completed_at = now

            if journey:
                existing_legs = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id)
                    .order_by(ShipmentLeg.sequence_order.asc())
                    .all()
                )
                max_seq = max((l.sequence_order for l in existing_legs), default=0)
                new_ver = int(journey.journey_version or 1) + 1
                journey.journey_version = new_ver
                journey.journey_status = "RETURNING_TO_ORIGIN"

                from_hub_id = parcel.current_branch_id or journey.dest_hub_id or journey.dest_branch_id
                to_hub_id = journey.origin_hub_id or journey.origin_branch_id
                from_branch = db.query(Branch).filter(Branch.id == from_hub_id).first()
                orig_branch = db.query(Branch).filter(Branch.id == journey.origin_branch_id).first()

                if from_hub_id and to_hub_id and int(from_hub_id) != int(to_hub_id):
                    rev_path = HubOrchestrationService.plan_hub_network_hops(
                        db=db,
                        organization_id=org_id,
                        origin_hub_id=int(from_hub_id),
                        dest_hub_id=int(to_hub_id),
                        weight_kg=float(parcel.weight_kg or 1.0),
                        volume_cbm=compute_parcel_volume_cbm(parcel),
                        priority="NORMAL",
                        ready_at=now,
                    )
                    for hop in rev_path.hops:
                        max_seq += 1
                        h_o = db.query(Branch).filter(Branch.id == hop.origin_hub_id).first()
                        h_d = db.query(Branch).filter(Branch.id == hop.dest_hub_id).first()
                        db.add(
                            ShipmentLeg(
                                journey_id=journey.id,
                                organization_id=org_id,
                                sequence_order=max_seq,
                                leg_type="RETURN_HUB_TO_HUB",
                                leg_version=new_ver,
                                origin_branch_id=hop.origin_hub_id,
                                dest_branch_id=hop.dest_hub_id,
                                scheduled_departure_at=hop.scheduled_departure_at,
                                scheduled_arrival_at=hop.scheduled_arrival_at,
                                source_label=f"{h_o.branch_name if h_o else hop.origin_hub_id} [RTO]",
                                source_lat=h_o.latitude if h_o else None,
                                source_lng=h_o.longitude if h_o else None,
                                dest_label=f"{h_d.branch_name if h_d else hop.dest_hub_id} [RTO]",
                                dest_lat=h_d.latitude if h_d else None,
                                dest_lng=h_d.longitude if h_d else None,
                                estimated_distance_km=hop.road_distance_km,
                                estimated_duration_min=hop.estimated_duration_min,
                                status="PENDING",
                            )
                        )
                        return_legs_created += 1

                max_seq += 1
                db.add(
                    ShipmentLeg(
                        journey_id=journey.id,
                        organization_id=org_id,
                        sequence_order=max_seq,
                        leg_type="RETURN_TO_SENDER",
                        leg_version=new_ver,
                        origin_branch_id=orig_branch.id if orig_branch else to_hub_id,
                        dest_branch_id=None,
                        source_label=orig_branch.branch_name if orig_branch else (from_branch.branch_name if from_branch else "Origin"),
                        source_lat=orig_branch.latitude if orig_branch else None,
                        source_lng=orig_branch.longitude if orig_branch else None,
                        dest_label=f"{parcel.sender_city} Sender Return ({parcel.sender_pincode})",
                        dest_lat=parcel.origin_latitude,
                        dest_lng=parcel.origin_longitude,
                        estimated_distance_km=5.0,
                        estimated_duration_min=20.0,
                        status="PENDING",
                    )
                )
                return_legs_created += 1

                hist = json.loads(journey.replanning_history_json) if journey.replanning_history_json else []
                hist.append(
                    {
                        "version": new_ver,
                        "reason": f"RTO initiated after attempt #{attempt_num}: {reason}",
                        "replanned_at": now.isoformat(),
                        "replanned_by_id": current_user.id,
                    }
                )
                journey.replanning_history_json = json.dumps(hist)

            OutboxService.enqueue(
                db,
                event_type="RETURN_JOURNEY_PLANNED",
                aggregate_type="PARCEL",
                aggregate_id=parcel.id,
                organization_id=org_id,
                branch_id=parcel.current_branch_id or parcel.dest_branch_id,
                tracking_number=parcel.tracking_number,
                actor_user_id=current_user.id,
                idempotency_key=f"rto-planned:{parcel.id}:{attempt_num}",
                payload={
                    "tracking_number": parcel.tracking_number,
                    "attempt_number": attempt_num,
                    "reason": reason,
                    "return_legs_created": return_legs_created,
                },
            )

        if parcel.customer_id:
            cust = db.query(User).filter(User.id == parcel.customer_id).first()
            if cust:
                NotificationService.send_in_app_to_user(
                    db,
                    cust,
                    organization_id=org_id,
                    branch_id=parcel.dest_branch_id,
                    parcel_id=parcel.id,
                    category="PARCEL_UPDATE",
                    severity="WARNING",
                    title=f"{'Return to Origin Initiated' if trigger_rto else 'Delivery Attempt Failed'}: {parcel.tracking_number}",
                    message_body=f"Attempt #{attempt_num}: {reason}. {'Parcel is being returned to sender.' if trigger_rto else 'Reattempt will be scheduled.'}",
                    template_id="PARCEL_RTO_OR_FAILED",
                    action_url=f"/tracking?number={parcel.tracking_number}",
                    dedup_key=f"del_fail:{parcel.id}:{attempt_num}",
                )

        if commit:
            db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "attempt_number": attempt_num,
            "rto_triggered": trigger_rto,
            "return_legs_created": return_legs_created,
        }

    @classmethod
    def complete_return_to_sender(
        cls,
        db: Session,
        current_user: User,
        parcel_ref: str | int,
        *,
        notes: Optional[str] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Complete RTO parcel handover back to original sender and close return legs cleanly."""
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for sender return completion")

        parcel = HubOrchestrationService._resolve_parcel(db, parcel_ref, lock=True)
        org_id = HubOrchestrationService._parcel_org_id(parcel)
        HubOrchestrationService._assert_org_access(current_user, org_id)

        if parcel.delivery_status not in {ParcelStatus.RETURN_TO_ORIGIN, ParcelStatus.RETURN_IN_TRANSIT}:
            raise HTTPException(
                status_code=409,
                detail=f"Parcel must be in RETURN_TO_ORIGIN or RETURN_IN_TRANSIT, not '{parcel.delivery_status.value}'",
            )

        ShipmentStateMachine.transition(
            db=db,
            current_user=current_user,
            parcel=parcel,
            to_status=ParcelStatus.RETURNED_TO_SENDER,
            remarks=notes or "Returned parcel handed back safely to original sender",
            branch_id=parcel.origin_branch_id,
            source="REVERSE_LOGISTICS",
            commit=False,
        )

        now = datetime.now(timezone.utc)
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if journey:
            journey.journey_status = "RETURNED_TO_SENDER"
            for leg in db.query(ShipmentLeg).filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.status != "COMPLETED").all():
                leg.status = "COMPLETED"
                leg.completed_at = now

        record_audit_log(
            db,
            action="PARCEL_RETURNED_TO_SENDER",
            resource_type="PARCEL",
            resource_id=str(parcel.id),
            actor=current_user,
            organization_id=org_id,
            details={"tracking_number": parcel.tracking_number, "origin_branch_id": parcel.origin_branch_id},
        )
        if commit:
            db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "returned_at": now.isoformat(),
        }
