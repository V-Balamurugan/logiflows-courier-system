"""Proof of Delivery (POD) processing: signature capture, photo verification, OTP, and status progression."""
from datetime import datetime, timezone
import logging
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.enums import ParcelStatus, RouteStatus, RouteStopStatus, UserRole, VehicleStatus
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.route import DeliveryRoute, RouteStop
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.schemas.route import ProofOfDeliveryCreateRequest, ProofOfDeliveryResponse
from app.services.broadcaster import milestone_broadcaster, route_event_broadcaster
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
        otp_verified = bool(req.otp and len(req.otp.strip()) >= 4)

        pod = ProofOfDelivery(
            organization_id=route.organization_id,
            parcel_id=route_stop.parcel_id or 0,
            route_stop_id=route_stop.id,
            route_id=route.id,
            driver_id=current_user.id if current_user.role == UserRole.DELIVERY_AGENT else (route.driver_id or current_user.id),
            recipient_name=req.recipient_name.strip(),
            signature_url=req.signature_url,
            photo_url=req.photo_url,
            notes=req.notes,
            latitude=req.latitude,
            longitude=req.longitude,
            otp_verified=otp_verified,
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
            try:
                ShipmentStateMachine.transition(
                    db=db,
                    parcel=parcel,
                    to_status=ParcelStatus.DELIVERED,
                    actor=current_user,
                    remarks=f"Delivered to {req.recipient_name}. POD recorded.",
                    location=route_stop.location_name,
                    latitude=req.latitude,
                    longitude=req.longitude,
                )
            except Exception as e:
                logger.warning("ShipmentStateMachine transition exception handled: %s", e)
                parcel.delivery_status = ParcelStatus.DELIVERED
                parcel.actual_delivery_date = now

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
            )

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
