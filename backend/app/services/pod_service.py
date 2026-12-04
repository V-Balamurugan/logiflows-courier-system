"""Proof of Delivery (POD) processing: signature capture, photo verification, OTP, and status progression."""
from datetime import datetime, timezone
import logging
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.dispatch_network import AgentPresence, ShipmentJourney, ShipmentLeg
from app.models.enums import (
    AssignmentStatus,
    ParcelStatus,
    RouteStatus,
    RouteStopStatus,
    UserRole,
    VehicleStatus,
)
from app.models.lifecycle import DeliveryConfirmationSession
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.route import DeliveryRoute, RouteStop
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.schemas.route import ProofOfDeliveryCreateRequest, ProofOfDeliveryResponse
from app.services.broadcaster import milestone_broadcaster, route_event_broadcaster
from app.services.delivery_confirmation_service import DeliveryConfirmationService, compute_signature_hash
from app.services.notification_service import NotificationService
from app.services.state_machine import ShipmentStateMachine

logger = logging.getLogger(__name__)


class PodService:
    """Manages proof of delivery recording, stop progression, and customer notification."""

    @staticmethod
    def submit_pod(
        db: Session,
        current_user: User,
        route_id: int,
        stop_id: int,
        req: ProofOfDeliveryCreateRequest,
    ) -> ProofOfDeliveryResponse:
        route_stop = (
            db.query(RouteStop)
            .filter(RouteStop.id == stop_id, RouteStop.route_id == route_id)
            .first()
        )
        if not route_stop:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Route stop not found on the specified route",
            )

        route = route_stop.route
        if not route:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found")

        # Multi-tenant & agent authorization
        if current_user.role != UserRole.SUPER_ADMIN:
            if route.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
            if current_user.role == UserRole.DELIVERY_AGENT and route.driver_id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Delivery agents may only submit POD for their own assigned route",
                )

        if route_stop.status == RouteStopStatus.COMPLETED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This route stop has already been completed with proof of delivery",
            )

        now = datetime.now(timezone.utc)
        active_session = None
        if route_stop.parcel_id:
            active_session = (
                db.query(DeliveryConfirmationSession)
                .filter(
                    DeliveryConfirmationSession.parcel_id == route_stop.parcel_id,
                    DeliveryConfirmationSession.status.in_(["PENDING", "OTP_SENT", "VERIFIED"]),
                )
                .order_by(DeliveryConfirmationSession.id.desc())
                .first()
            )

        if active_session is not None:
            res = DeliveryConfirmationService.verify_and_complete_delivery(
                db,
                session=active_session,
                otp_code=req.otp or "",
                recipient_name=req.recipient_name,
                signature_data=req.signature_url or "",
                photo_url=req.photo_url,
                notes=req.notes,
                latitude=req.latitude,
                longitude=req.longitude,
                actor=current_user,
                now_utc=now,
            )
            pod_row = db.query(ProofOfDelivery).filter(ProofOfDelivery.id == res["pod_id"]).first()
            return ProofOfDeliveryResponse.model_validate(pod_row)

        otp_verified = bool(req.otp and len(req.otp.strip()) >= 4)
        sig_hash = compute_signature_hash(req.signature_url) if req.signature_url else None

        pod = ProofOfDelivery(
            organization_id=route.organization_id,
            parcel_id=route_stop.parcel_id or 0,
            route_stop_id=route_stop.id,
            route_id=route.id,
            driver_id=current_user.id if current_user.role == UserRole.DELIVERY_AGENT else (route.driver_id or current_user.id),
            recipient_name=req.recipient_name.strip(),
            signature_url=req.signature_url,
            signature_hash=sig_hash,
            photo_url=req.photo_url,
            notes=req.notes,
            latitude=req.latitude,
            longitude=req.longitude,
            otp_verified=otp_verified,
            otp_verified_at=now if otp_verified else None,
            confirmation_method="OTP_AND_SIGNATURE" if (otp_verified and sig_hash) else "MANUAL_POD",
            delivered_at=now,
            created_at=now,
        )
        db.add(pod)

        # Update RouteStop status
        route_stop.status = RouteStopStatus.COMPLETED
        route_stop.completed_at = now
        if not route_stop.arrived_at:
            route_stop.arrived_at = now
        route_stop.is_active = False

        # Update Route progress
        route.completed_stops = sum(1 for s in route.stops if s.status == RouteStopStatus.COMPLETED) + 1
        route.updated_at = now

        # Update Parcel status & custody history if associated
        if route_stop.parcel:
            parcel = route_stop.parcel
            ShipmentStateMachine.transition(
                db=db,
                current_user=current_user,
                parcel=parcel,
                to_status=ParcelStatus.DELIVERED,
                remarks=f"Delivered to {req.recipient_name}. POD recorded.",
                location_name=route_stop.location_name,
                branch_id=route.branch_id,
                latitude=req.latitude,
                longitude=req.longitude,
                source="POD_SUBMISSION",
                commit=False,
            )

            # Broadcast parcel milestone
            milestone_broadcaster.broadcast(
                parcel.tracking_number,
                {
                    "type": "MILESTONE_UPDATED",
                    "tracking_number": parcel.tracking_number,
                    "status": "DELIVERED",
                    "recipient_name": req.recipient_name,
                    "timestamp": now.isoformat(),
                },
            )

            # Send SMS/WhatsApp alert to recipient
            NotificationService.notify_delivered(
                db=db,
                organization_id=route.organization_id,
                recipient_phone=parcel.receiver_phone,
                tracking_number=parcel.tracking_number,
                recipient_name=req.recipient_name,
                parcel_id=parcel.id,
                target_user_id=parcel.customer_id,
            )

            # Complete any active DeliveryAssignment + free agent task slot + finish journey leg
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
                assign.completed_at = now
                if assign.employee_id:
                    pres = db.query(AgentPresence).filter(AgentPresence.user_id == assign.employee_id).first()
                    if pres:
                        pres.active_task_count = max(0, int(pres.active_task_count or 1) - 1)
                        if pres.active_task_count == 0 and pres.is_online:
                            pres.availability_state = "AVAILABLE"
                            pres.is_available = True
                            pres.available_since_at = now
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

        # Check if all stops on route are completed/terminal
        all_done = all(
            (s.id == route_stop.id) or (s.status in (RouteStopStatus.COMPLETED, RouteStopStatus.FAILED, RouteStopStatus.SKIPPED))
            for s in route.stops
        )
        if all_done:
            route.status = RouteStatus.COMPLETED
            route.completed_at = now
            route.is_active_dispatch = False
            if route.vehicle:
                route.vehicle.status = VehicleStatus.AVAILABLE
            route_event_broadcaster.broadcast(
                str(route.id),
                "ROUTE_COMPLETED",
                {
                    "route_id": route.id,
                    "route_code": route.route_code,
                    "completed_at": now.isoformat(),
                },
                organization_id=route.organization_id,
            )

        db.commit()
        db.refresh(pod)

        # Broadcast stop completion event
        route_event_broadcaster.broadcast(
            str(route.id),
            "STOP_COMPLETED",
            {
                "route_id": route.id,
                "stop_id": route_stop.id,
                "parcel_id": route_stop.parcel_id,
                "recipient_name": req.recipient_name,
                "completed_at": now.isoformat(),
                "all_completed": all_done,
            },
            organization_id=route.organization_id,
        )

        return ProofOfDeliveryResponse.model_validate(pod)
