from datetime import datetime, timezone
from typing import Optional, List
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.route import RouteStop
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.models.enums import AssignmentStatus, ParcelStatus, RouteStopStatus, UserRole
from app.services.identity_enrichment import format_public_agent_label
from app.services.state_machine import ShipmentStateMachine
from app.schemas.tracking import (
    TrackingUpdateRequest,
    PublicTrackingResponse,
    PublicTrackingMilestone,
    TrackingHistoryResponse,
    AuthenticatedTrackingDetailResponse
)


class TrackingService:
    @staticmethod
    def get_public_tracking(db: Session, tracking_number: str) -> PublicTrackingResponse:
        """Public tracking milestone details. Strictly sanitized with 0 PII leakage."""
        if not tracking_number or not isinstance(tracking_number, str) or not tracking_number.strip():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment tracking number not found")

        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number.strip()).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment tracking number not found")

        # Deterministic chronological order: created_at ASC, id ASC
        history_records = (
            db.query(TrackingHistory)
            .filter(TrackingHistory.parcel_id == parcel.id)
            .order_by(TrackingHistory.created_at.asc(), TrackingHistory.id.asc())
            .all()
        )

        milestones = [
            PublicTrackingMilestone(
                status=h.status,
                location=h.location_name,
                remarks=h.remarks,
                timestamp=h.created_at
            )
            for h in history_records
        ]

        # Deterministic latest point: created_at DESC, id DESC
        latest_event = (
            db.query(TrackingHistory)
            .filter(TrackingHistory.parcel_id == parcel.id)
            .order_by(TrackingHistory.created_at.desc(), TrackingHistory.id.desc())
            .first()
        )

        current_lat = latest_event.latitude if latest_event and latest_event.latitude is not None else (
            parcel.origin_branch.latitude if parcel.origin_branch else None
        )
        current_lng = latest_event.longitude if latest_event and latest_event.longitude is not None else (
            parcel.origin_branch.longitude if parcel.origin_branch else None
        )

        # Dynamic live route context when out for delivery
        driver_first_name: Optional[str] = None
        veh_type_str: Optional[str] = None
        live_eta: Optional[float] = None
        stops_away_count: Optional[int] = None

        if parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
            route_stop = (
                db.query(RouteStop)
                .filter(RouteStop.parcel_id == parcel.id, RouteStop.is_active == True)
                .first()
            )
            if route_stop and route_stop.route:
                route = route_stop.route
                if route.driver and route.driver.full_name:
                    driver_first_name = route.driver.full_name.strip().split()[0]
                if route.vehicle:
                    veh_type_str = route.vehicle.vehicle_type.value
                live_eta = route_stop.eta_minutes_from_start
                # Calculate stops away
                prior_pending = [
                    s for s in route.stops
                    if s.sequence_order < route_stop.sequence_order and s.status in (RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE)
                ]
                stops_away_count = len(prior_pending)
                if route.current_latitude and route.current_longitude:
                    current_lat = route.current_latitude
                    current_lng = route.current_longitude

        # Check for proof of delivery if delivered
        pod_rec = None
        if parcel.delivery_status == ParcelStatus.DELIVERED:
            pod_rec = (
                db.query(ProofOfDelivery)
                .filter(ProofOfDelivery.parcel_id == parcel.id)
                .order_by(ProofOfDelivery.delivered_at.desc())
                .first()
            )

        org_id = parcel.current_owner_organization_id or parcel.booking_organization_id or (
            parcel.origin_branch.organization_id if parcel.origin_branch else None
        )
        org_obj = db.query(Organization).filter(Organization.id == org_id).first() if org_id else None
        curr_branch = (
            db.query(Branch).filter(Branch.id == parcel.current_branch_id).first()
            if parcel.current_branch_id
            else parcel.origin_branch
        )
        active_assign = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .order_by(DeliveryAssignment.id.desc())
            .first()
        )
        agent_pub = format_public_agent_label(active_assign.employee if active_assign else None)

        # Sanitized customer-facing ETA window (strictly hides internal backlogs, weights & agent metrics)
        pred_at = None
        win_start = None
        win_end = None
        pred_updated = None
        pred_stage_label = None
        pred_source = None
        cust_msg = None
        try:
            from app.core.config import settings
            from app.ml.inference import predict_for_parcel
            from app.models.ml import MLShipmentPrediction

            if settings.ML_ENABLED and settings.INTELLIGENT_ETA_ENABLED:
                latest_ml = (
                    db.query(MLShipmentPrediction)
                    .filter(MLShipmentPrediction.parcel_id == parcel.id)
                    .order_by(MLShipmentPrediction.predicted_at.desc(), MLShipmentPrediction.id.desc())
                    .first()
                )
                if latest_ml is None and parcel.delivery_status != ParcelStatus.DELIVERED:
                    ml_dict = predict_for_parcel(db, parcel, trigger_event="PUBLIC_TRACKING_VIEW")
                    pred_at = ml_dict.get("predicted_delivery_at")
                    win_start = ml_dict.get("uncertainty_low_at")
                    win_end = ml_dict.get("uncertainty_high_at")
                    pred_updated = ml_dict.get("predicted_at")
                    pred_stage_label = ml_dict.get("shipment_stage")
                    pred_source = ml_dict.get("prediction_source")
                    cust_msg = ml_dict.get("customer_message")
                elif latest_ml is not None:
                    pred_at = latest_ml.predicted_delivery_at
                    win_start = latest_ml.uncertainty_low_at
                    win_end = latest_ml.uncertainty_high_at
                    pred_updated = latest_ml.predicted_at
                    pred_stage_label = latest_ml.shipment_stage
                    pred_source = latest_ml.prediction_source
                    cust_msg = latest_ml.customer_message
        except Exception:
            pass

        return PublicTrackingResponse(
            tracking_number=parcel.tracking_number,
            status=parcel.delivery_status,
            company_name=org_obj.name if org_obj else None,
            origin_branch_name=parcel.origin_branch.branch_name if parcel.origin_branch else None,
            dest_branch_name=parcel.dest_branch.branch_name if parcel.dest_branch else None,
            current_branch_name=curr_branch.branch_name if curr_branch else None,
            assigned_agent_name=agent_pub["name"] or driver_first_name,
            assigned_agent_employee_code=agent_pub["employee_code"],
            origin_city=parcel.sender_city,
            destination_city=parcel.receiver_city,
            booking_date=parcel.booking_date,
            expected_delivery_date=parcel.expected_delivery_date,
            actual_delivery_date=parcel.actual_delivery_date,
            origin_lat=parcel.origin_branch.latitude if parcel.origin_branch else None,
            origin_lng=parcel.origin_branch.longitude if parcel.origin_branch else None,
            dest_lat=parcel.dest_branch.latitude if parcel.dest_branch else None,
            dest_lng=parcel.dest_branch.longitude if parcel.dest_branch else None,
            current_lat=current_lat,
            current_lng=current_lng,
            current_location=parcel.current_location,
            driver_first_name=driver_first_name,
            vehicle_type=veh_type_str,
            live_eta_minutes=live_eta,
            stops_away=stops_away_count,
            pod_recipient_name=pod_rec.recipient_name if pod_rec else None,
            pod_delivered_at=pod_rec.delivered_at if pod_rec else None,
            pod_signature_url=pod_rec.signature_url if pod_rec else None,
            pod_photo_url=pod_rec.photo_url if pod_rec else None,
            predicted_delivery_at=pred_at,
            predicted_delivery_window_start=win_start,
            predicted_delivery_window_end=win_end,
            prediction_last_updated_at=pred_updated,
            prediction_stage_label=pred_stage_label,
            prediction_source=pred_source,
            customer_eta_message=cust_msg,
            eta_disclaimer="Estimated delivery windows are predictive guides and may shift due to transit or courier conditions.",
            milestones=milestones
        )

    @staticmethod
    def get_authenticated_tracking(
        db: Session,
        current_user: User,
        tracking_number: str
    ) -> AuthenticatedTrackingDetailResponse:
        """Full shipment tracking details for authorized staff or parcel owner customer."""
        if not tracking_number or not isinstance(tracking_number, str) or not tracking_number.strip():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number.strip()).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        # Authorization & Tenant Isolation Checks
        if current_user.role == UserRole.CUSTOMER:
            if parcel.customer_id != current_user.id and parcel.sender_email != current_user.email:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
        elif current_user.role != UserRole.SUPER_ADMIN:
            if not current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
            origin_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
            dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
            if origin_org != current_user.organization_id and dest_org != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        # Deterministic history
        history_records = (
            db.query(TrackingHistory)
            .filter(TrackingHistory.parcel_id == parcel.id)
            .order_by(TrackingHistory.created_at.asc(), TrackingHistory.id.asc())
            .all()
        )

        latest_event = (
            db.query(TrackingHistory)
            .filter(TrackingHistory.parcel_id == parcel.id)
            .order_by(TrackingHistory.created_at.desc(), TrackingHistory.id.desc())
            .first()
        )

        current_lat = latest_event.latitude if latest_event and latest_event.latitude is not None else (
            parcel.origin_branch.latitude if parcel.origin_branch else None
        )
        current_lng = latest_event.longitude if latest_event and latest_event.longitude is not None else (
            parcel.origin_branch.longitude if parcel.origin_branch else None
        )

        return AuthenticatedTrackingDetailResponse(
            tracking_number=parcel.tracking_number,
            status=parcel.delivery_status,
            version_id=parcel.version_id,
            sender_name=parcel.sender_name,
            sender_phone=parcel.sender_phone,
            sender_address=parcel.sender_address,
            sender_city=parcel.sender_city,
            sender_state=parcel.sender_state,
            sender_pincode=parcel.sender_pincode,
            receiver_name=parcel.receiver_name,
            receiver_phone=parcel.receiver_phone,
            receiver_address=parcel.receiver_address,
            receiver_city=parcel.receiver_city,
            receiver_state=parcel.receiver_state,
            receiver_pincode=parcel.receiver_pincode,
            weight_kg=float(parcel.weight_kg),
            service_type=parcel.service_type.value,
            booking_date=parcel.booking_date,
            expected_delivery_date=parcel.expected_delivery_date,
            actual_delivery_date=parcel.actual_delivery_date,
            origin_lat=parcel.origin_branch.latitude if parcel.origin_branch else None,
            origin_lng=parcel.origin_branch.longitude if parcel.origin_branch else None,
            dest_lat=parcel.dest_branch.latitude if parcel.dest_branch else None,
            dest_lng=parcel.dest_branch.longitude if parcel.dest_branch else None,
            current_lat=current_lat,
            current_lng=current_lng,
            current_location=parcel.current_location,
            history=[TrackingHistoryResponse.model_validate(h) for h in history_records]
        )

    @staticmethod
    def add_tracking_event(
        db: Session,
        current_user: User,
        tracking_number: str,
        req: TrackingUpdateRequest
    ) -> TrackingHistory:
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        if current_user.role != UserRole.SUPER_ADMIN:
            if not current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
            origin_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
            dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
            if origin_org != current_user.organization_id and dest_org != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        updated_parcel = ShipmentStateMachine.transition(
            db=db,
            current_user=current_user,
            parcel=parcel,
            to_status=req.status,
            expected_version=req.expected_version,
            remarks=req.remarks,
            location_name=req.location_name or parcel.current_location,
            branch_id=req.branch_id or current_user.branch_id,
            latitude=req.latitude,
            longitude=req.longitude,
            source="API"
        )

        # Return the newest tracking event deterministically
        latest_history = (
            db.query(TrackingHistory)
            .filter(TrackingHistory.parcel_id == updated_parcel.id)
            .order_by(TrackingHistory.created_at.desc(), TrackingHistory.id.desc())
            .first()
        )
        return latest_history
