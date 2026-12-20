from datetime import datetime, timezone, timedelta
import logging
import secrets
from typing import List, Optional

logger = logging.getLogger(__name__)
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.models.parcel import Parcel
from app.models.branch import Branch
from app.models.organization import Organization
from app.models.user import User
from app.models.tracking import TrackingHistory
from app.models.enums import ParcelStatus, UserRole, PaymentStatus, ServiceType, OperatingStatus
from app.schemas.parcel import ParcelCreate, ParcelUpdate, ParcelCancelRequest, ParcelReviewRequest
from app.services.audit_service import record_audit_log
from app.services.pricing_service import PricingEngine
from app.services.state_machine import ShipmentStateMachine
from app.services.identity_enrichment import format_employee_identity
from app.utils.qr_security import generate_secure_qr_code
from app.utils.pdf_label import generate_shipping_label_pdf
from app.core.config import settings


class ParcelService:
    @staticmethod
    def generate_tracking_number(db: Session, max_retries: int = 5) -> str:
        """Generates a cryptographically random, collision-checked tracking number like LF-2026-384912."""
        year = datetime.now().year
        for _ in range(max_retries):
            random_part = secrets.randbelow(900000) + 100000  # 6-digit cryptographically strong integer
            tracking_no = f"LF-{year}-{random_part}"
            if not db.query(Parcel.id).filter(Parcel.tracking_number == tracking_no).first():
                return tracking_no
        raise HTTPException(
            status_code=500,
            detail="Failed to generate unique tracking number after maximum retry attempts. Please retry."
        )

    @staticmethod
    def create_parcel(db: Session, current_user: User, data: ParcelCreate) -> Parcel:
        # Validate branches exist
        origin_branch = db.query(Branch).filter(Branch.id == data.origin_branch_id, Branch.is_active == True).first()
        if not origin_branch:
            raise HTTPException(status_code=400, detail="Invalid origin branch")

        dest_branch = db.query(Branch).filter(Branch.id == data.dest_branch_id, Branch.is_active == True).first()
        if not dest_branch:
            raise HTTPException(status_code=400, detail="Invalid destination branch")

        # AC1: Cross-organization branch check
        # Origin and destination branches must belong to the same operating organization
        if origin_branch.organization_id != dest_branch.organization_id:
            raise HTTPException(
                status_code=400,
                detail="Origin and destination branches must belong to the same operating organization"
            )

        # Staff can only create parcels originating from their organization
        if current_user.role not in [UserRole.CUSTOMER, UserRole.SUPER_ADMIN]:
            if current_user.organization_id and (
                origin_branch.organization_id != current_user.organization_id or
                dest_branch.organization_id != current_user.organization_id
            ):
                raise HTTPException(status_code=400, detail="Branches do not belong to your organization")

        # Serviceability check: Operating status must be ACTIVE
        from app.models.enums import OperatingStatus
        if origin_branch.operating_status == OperatingStatus.INACTIVE or dest_branch.operating_status == OperatingStatus.INACTIVE:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Unserviceable route: Origin or destination hub is inactive for courier operations"
            )

        # Coordinate bounds validation
        import math
        for b in [origin_branch, dest_branch]:
            if b.latitude is not None and (math.isnan(b.latitude) or math.isinf(b.latitude) or not (-90.0 <= b.latitude <= 90.0)):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Unserviceable route: Hub '{b.branch_name}' has invalid latitude coordinates"
                )
            if b.longitude is not None and (math.isnan(b.longitude) or math.isinf(b.longitude) or not (-180.0 <= b.longitude <= 180.0)):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Unserviceable route: Hub '{b.branch_name}' has invalid longitude coordinates"
                )

        # Phase 18.1: Enforce active district polygons, org regional coverage & inter-district policy
        from app.services.regional_service import RegionalActivationService

        RegionalActivationService.validate_shipment_serviceability(
            db,
            organization_id=origin_branch.organization_id,
            origin_branch=origin_branch,
            dest_branch=dest_branch,
            sender_lat=getattr(data, "origin_latitude", None),
            sender_lng=getattr(data, "origin_longitude", None),
            receiver_lat=getattr(data, "dest_latitude", None),
            receiver_lng=getattr(data, "dest_longitude", None),
            sender_district=getattr(data, "sender_district", None),
            receiver_district=getattr(data, "receiver_district", None),
        )

        # Calculate pricing or lock server-authoritative persistent quotation
        locked_quotation = None
        if getattr(data, "quotation_id", None):
            from app.services.finance.pricing_engine import IntelligentPricingEngine

            locked_quotation = IntelligentPricingEngine.lock_quotation_for_booking(
                db, int(data.quotation_id), origin_branch.organization_id
            )

        if locked_quotation is not None:
            volumetric_weight_kg = float(locked_quotation.volumetric_weight_kg)
            base_charge = float(locked_quotation.base_charge)
            weight_charge = float(locked_quotation.weight_charge)
            service_charge = float(
                locked_quotation.distance_charge
                + locked_quotation.service_surcharge
                + locked_quotation.handling_surcharge
                + locked_quotation.cod_fee
            )
            tax_amount = float(locked_quotation.tax_amount)
            total_charge = float(locked_quotation.total_amount)
            estimated_days = int(locked_quotation.estimated_delivery_days)
            payment_pref = getattr(data, "payment_method_preference", None) or locked_quotation.payment_method_preference
            is_cod = bool(getattr(data, "is_cod", False) or locked_quotation.is_cod or payment_pref in {"COD", "CASH_ON_DELIVERY"})
            cod_amount = float(locked_quotation.cod_amount) if is_cod else 0.0
            cod_service_fee = float(locked_quotation.cod_fee)
            discount_amount = float(locked_quotation.discount_amount)
            cgst_amount = float(locked_quotation.cgst_amount)
            sgst_amount = float(locked_quotation.sgst_amount)
            igst_amount = float(locked_quotation.igst_amount)
            tariff_version_id = locked_quotation.tariff_version_id
            dispatch_held_for_payment = payment_pref in {"ONLINE", "UPI", "CARD"}
        else:
            quote = PricingEngine.calculate_quote(
                weight_kg=data.weight_kg,
                length_cm=data.length_cm,
                width_cm=data.width_cm,
                height_cm=data.height_cm,
                service_type=data.service_type
            )
            volumetric_weight_kg = quote.volumetric_weight_kg
            base_charge = quote.base_charge
            weight_charge = quote.weight_charge
            service_charge = quote.service_charge
            tax_amount = quote.tax_amount
            total_charge = quote.total_charge
            estimated_days = quote.estimated_delivery_days
            payment_pref = getattr(data, "payment_method_preference", "ONLINE") or "ONLINE"
            is_cod = bool(getattr(data, "is_cod", False) or payment_pref in {"COD", "CASH_ON_DELIVERY"})
            cod_amount = float(getattr(data, "cod_amount", 0.0) or 0.0) if is_cod else 0.0
            cod_service_fee = 0.0
            discount_amount = 0.0
            same_state = (data.sender_state or "").strip().lower() == (data.receiver_state or "").strip().lower()
            if same_state:
                cgst_amount = round(tax_amount / 2.0, 2)
                sgst_amount = round(tax_amount - cgst_amount, 2)
                igst_amount = 0.0
            else:
                cgst_amount = 0.0
                sgst_amount = 0.0
                igst_amount = tax_amount
            tariff_version_id = None
            dispatch_held_for_payment = False

        tracking_number = ParcelService.generate_tracking_number(db)
        _, qr_code_data = generate_secure_qr_code(tracking_number)

        # Policy-gated direct delivery authorization (same-city alone never bypasses branches)
        direct_auth = False
        direct_reason = "Standard branch routing active"
        if getattr(data, "direct_delivery_requested", False):
            from app.models.auto_dispatch import DispatchPolicy
            from app.services.geography_service import point_in_tamil_nadu

            pol = (
                db.query(DispatchPolicy)
                .filter(DispatchPolicy.organization_id == origin_branch.organization_id)
                .first()
                or db.query(DispatchPolicy).filter(DispatchPolicy.organization_id.is_(None)).first()
            )
            policy_allows = bool(pol and getattr(pol, "allow_direct_delivery", False))
            service_eligible = data.service_type in {ServiceType.EXPRESS, ServiceType.SAME_DAY, ServiceType.OVERNIGHT}
            coords_ok = (
                data.origin_latitude is not None
                and data.origin_longitude is not None
                and data.dest_latitude is not None
                and data.dest_longitude is not None
                and point_in_tamil_nadu(float(data.origin_latitude), float(data.origin_longitude))
                and point_in_tamil_nadu(float(data.dest_latitude), float(data.dest_longitude))
            )
            if not policy_allows:
                direct_reason = "Company delivery policy mandates origin branch consolidation"
            elif not service_eligible:
                direct_reason = "Direct delivery requires EXPRESS, SAME_DAY, or OVERNIGHT plan"
            elif not coords_ok:
                direct_reason = "Verified Tamil Nadu pickup & drop coordinates required for direct delivery"
            elif data.weight_kg > 25.0:
                direct_reason = "Weight exceeds direct delivery threshold (25 kg); branch linehaul required"
            else:
                direct_auth = True
                direct_reason = f"Authorized direct delivery via {data.service_type.value} plan"

        now = datetime.now(timezone.utc)
        expected_delivery = now + timedelta(days=estimated_days)

        customer_id = current_user.id if current_user.role == UserRole.CUSTOMER else None

        parcel = Parcel(
            tracking_number=tracking_number,
            customer_id=customer_id,
            origin_branch_id=data.origin_branch_id,
            dest_branch_id=data.dest_branch_id,
            booking_organization_id=origin_branch.organization_id,
            current_owner_organization_id=origin_branch.organization_id,
            sender_name=data.sender_name,
            sender_phone=data.sender_phone,
            sender_email=data.sender_email,
            sender_address=data.sender_address,
            sender_city=data.sender_city,
            sender_state=data.sender_state,
            sender_pincode=data.sender_pincode,
            receiver_name=data.receiver_name,
            receiver_phone=data.receiver_phone,
            receiver_email=data.receiver_email,
            receiver_address=data.receiver_address,
            receiver_city=data.receiver_city,
            receiver_state=data.receiver_state,
            receiver_pincode=data.receiver_pincode,
            origin_latitude=data.origin_latitude,
            origin_longitude=data.origin_longitude,
            dest_latitude=data.dest_latitude,
            dest_longitude=data.dest_longitude,
            location_confirmed=bool(data.location_confirmed),
            direct_delivery_authorized=direct_auth,
            direct_delivery_reason=direct_reason,
            pickup_window_start=data.pickup_window_start,
            pickup_window_end=data.pickup_window_end,
            weight_kg=data.weight_kg,
            length_cm=data.length_cm,
            width_cm=data.width_cm,
            height_cm=data.height_cm,
            volumetric_weight_kg=volumetric_weight_kg,
            service_type=data.service_type,
            base_charge=base_charge,
            weight_charge=weight_charge,
            service_charge=service_charge,
            tax_amount=tax_amount,
            total_charge=total_charge,
            quotation_id=locked_quotation.id if locked_quotation else None,
            tariff_version_id=tariff_version_id,
            payment_method_preference=payment_pref,
            is_cod=is_cod,
            cod_amount=cod_amount,
            cod_service_fee=cod_service_fee,
            discount_amount=discount_amount,
            cgst_amount=cgst_amount,
            sgst_amount=sgst_amount,
            igst_amount=igst_amount,
            dispatch_held_for_payment=dispatch_held_for_payment,
            payment_status=PaymentStatus.PENDING,
            delivery_status=ParcelStatus.BOOKED,
            review_status="PENDING_REVIEW",
            shipment_plan_confirmed=False,
            current_location=f"{origin_branch.city} Hub",
            qr_code_data=qr_code_data,
            notes=data.notes,
            booking_date=now,
            expected_delivery_date=expected_delivery
        )
        db.add(parcel)
        db.flush()

        if locked_quotation is not None:
            locked_quotation.status = "ACCEPTED"
            locked_quotation.accepted_at = now
            locked_quotation.parcel_id = parcel.id

        # Add initial tracking history record
        tracking_event = TrackingHistory(
            parcel_id=parcel.id,
            from_status=None,
            status=ParcelStatus.BOOKED,
            source="BOOKING",
            branch_id=origin_branch.id,
            employee_id=current_user.id if current_user.role != UserRole.CUSTOMER else None,
            location_name=f"{origin_branch.branch_name}, {origin_branch.city}",
            latitude=origin_branch.latitude,
            longitude=origin_branch.longitude,
            remarks=f"Shipment booked successfully with {data.service_type.value} service."
        )
        db.add(tracking_event)

        from app.services.hub_orchestration_service import HubOrchestrationService
        from app.services.journey_service import JourneyService
        from app.services.pickup_otp_service import PickupOtpService

        HubOrchestrationService.allocate_origin_and_dest_hubs(db, parcel)
        PickupOtpService.issue_pickup_otp(db, parcel, recipient_user=current_user, commit=False)
        JourneyService.create_journey_for_parcel(db, parcel, commit=False)

        from app.services.gpfd.dispatch_service import DispatchService
        from app.services.notification_service import NotificationService
        from app.services.platform_worker import PlatformWorker

        pol = DispatchService.get_effective_policy(db, origin_branch.organization_id)
        auto_enabled = bool(pol and pol.auto_dispatch_enabled) or (
            not settings.is_manual_mode and settings.AUTO_PICKUP_ASSIGNMENT_ENABLED
        )
        worker_ready_for_dispatch = PlatformWorker.is_dispatch_worker_ready(db) if auto_enabled else False
        if auto_enabled and worker_ready_for_dispatch and not parcel.dispatch_held_for_payment:
            DispatchService.enqueue_for_parcel(
                db=db,
                parcel=parcel,
                idempotency_key=f"parcel:{parcel.id}:PICKUP",
                commit=False,
            )
        else:
            if auto_enabled and not worker_ready_for_dispatch:
                logger.warning(
                    "Auto-dispatch deferred to manual manager review for parcel %s (worker mode=%s not continuous/active)",
                    parcel.tracking_number,
                    settings.BACKGROUND_WORKER_MODE,
                )
                parcel.review_notes = (
                    (parcel.review_notes + " | ") if parcel.review_notes else ""
                ) + "Auto-dispatch deferred to manual review (no continuous dispatch worker active)."
            # Manual-first mode: notify org/branch managers for booking review without auto-assigning
            org_obj = db.query(Organization).filter(Organization.id == origin_branch.organization_id).first()
            comp_label = org_obj.name if org_obj else origin_branch.branch_name
            mgrs = (
                db.query(User)
                .filter(
                    User.is_active == True,
                    User.organization_id == origin_branch.organization_id,
                    User.role.in_([UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER]),
                )
                .limit(10)
                .all()
            )
            for m in mgrs:
                if m.role == UserRole.BRANCH_MANAGER and m.branch_id and m.branch_id != origin_branch.id:
                    continue
                NotificationService.send_in_app_to_user(
                    db,
                    m,
                    organization_id=origin_branch.organization_id,
                    branch_id=origin_branch.id,
                    parcel_id=parcel.id,
                    category="BOOKING",
                    severity="INFO",
                    title="New Parcel Booking Pending Review",
                    message_body=(
                        f"{comp_label}: Consignment {parcel.tracking_number} ({parcel.sender_city} -> "
                        f"{parcel.receiver_city}, {parcel.weight_kg:.1f} kg) awaits manual review and pickup assignment."
                    ),
                    template_id="BOOKING_PENDING_REVIEW",
                    action_url=f"/parcels/{parcel.tracking_number}",
                    dedup_key=f"bk_rev:{parcel.id}:{m.id}",
                )

        from app.services.outbox_service import OutboxService

        OutboxService.enqueue(
            db,
            event_type="PARCEL_BOOKED",
            aggregate_type="PARCEL",
            aggregate_id=str(parcel.id),
            organization_id=origin_branch.organization_id,
            branch_id=origin_branch.id,
            tracking_number=parcel.tracking_number,
            actor_user_id=current_user.id,
            idempotency_key=f"parcel_booked:{parcel.id}",
            payload={
                "tracking_number": parcel.tracking_number,
                "sender_city": parcel.sender_city,
                "receiver_city": parcel.receiver_city,
                "service_type": parcel.service_type.value,
                "eta_at": parcel.expected_delivery_date.isoformat() if parcel.expected_delivery_date else None,
            },
            enqueue_notification_job=True,
        )

        db.commit()
        db.refresh(parcel)
        if auto_enabled and not parcel.dispatch_held_for_payment:
            DispatchService.publish_pending_outbox(db)
        from app.ml.lifecycle_hooks import safe_handle_parcel_ml_event

        safe_handle_parcel_ml_event(db, parcel, trigger_event="BOOKING_CREATED", force_recalculate=True)
        return parcel

    @staticmethod
    def list_parcels(
        db: Session,
        current_user: User,
        status: Optional[ParcelStatus] = None,
        branch_id: Optional[int] = None,
        search: Optional[str] = None,
        scoped_org_id: Optional[int] = None,
    ) -> List[Parcel]:
        query = db.query(Parcel)

        # Role-based & selected-company scoping
        if current_user.role == UserRole.CUSTOMER:
            query = query.filter(Parcel.customer_id == current_user.id)
        elif current_user.role == UserRole.BRANCH_MANAGER:
            query = query.filter(
                (Parcel.origin_branch_id == current_user.branch_id) |
                (Parcel.dest_branch_id == current_user.branch_id)
            )
        else:
            effective_org_id = (
                scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
            )
            if effective_org_id:
                org_branch_ids = [
                    b.id for b in db.query(Branch.id).filter(Branch.organization_id == effective_org_id).all()
                ]
                if org_branch_ids:
                    query = query.filter(
                        (Parcel.origin_branch_id.in_(org_branch_ids)) |
                        (Parcel.dest_branch_id.in_(org_branch_ids))
                    )
                else:
                    return []

        if branch_id:
            query = query.filter(
                (Parcel.origin_branch_id == branch_id) |
                (Parcel.dest_branch_id == branch_id)
            )
        if status:
            query = query.filter(Parcel.delivery_status == status)
        if search:
            query = query.filter(
                (Parcel.tracking_number.ilike(f"%{search}%")) |
                (Parcel.receiver_name.ilike(f"%{search}%")) |
                (Parcel.receiver_city.ilike(f"%{search}%")) |
                (Parcel.sender_name.ilike(f"%{search}%"))
            )

        return query.order_by(Parcel.created_at.desc()).all()

    @staticmethod
    def get_parcel_by_tracking(db: Session, tracking_number: str, current_user: Optional[User] = None) -> Parcel:
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found")
        if current_user:
            if current_user.role == UserRole.CUSTOMER:
                if parcel.customer_id != current_user.id:
                    raise HTTPException(status_code=404, detail="Parcel not found")
            elif current_user.role != UserRole.SUPER_ADMIN:
                if not current_user.organization_id:
                    raise HTTPException(status_code=404, detail="Parcel not found")
                origin_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
                dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
                if origin_org != current_user.organization_id and dest_org != current_user.organization_id:
                    raise HTTPException(status_code=404, detail="Parcel not found")
                if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
                    if current_user.branch_id not in [parcel.origin_branch_id, parcel.dest_branch_id]:
                        raise HTTPException(status_code=404, detail="Parcel not found")
        return parcel

    @staticmethod
    def update_parcel(
        db: Session,
        current_user: User,
        tracking_number: str,
        data: ParcelUpdate,
    ) -> Parcel:
        parcel = ParcelService.get_parcel_by_tracking(db, tracking_number, current_user=current_user)
        if parcel.delivery_status not in (ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Cannot edit parcel in '{parcel.delivery_status.value}' status. "
                    f"Only pre-pickup orders (BOOKED / PICKUP_SCHEDULED) may be edited directly."
                ),
            )
        updates = data.model_dump(exclude_unset=True)
        if current_user.role == UserRole.CUSTOMER and "dest_branch_id" in updates:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customers cannot reassign operational destination branch hubs",
            )
        for key, value in updates.items():
            setattr(parcel, key, value.strip() if isinstance(value, str) else value)

        record_audit_log(
            db,
            action="PARCEL_UPDATED",
            resource_type="PARCEL",
            resource_id=parcel.tracking_number,
            actor=current_user,
            organization_id=parcel.origin_branch.organization_id if parcel.origin_branch else None,
            details={"fields": sorted(updates.keys()), "status": parcel.delivery_status.value},
        )
        db.commit()
        db.refresh(parcel)
        return parcel

    @staticmethod
    def cancel_parcel(db: Session, current_user: User, tracking_number: str, req: ParcelCancelRequest) -> Parcel:
        parcel = ParcelService.get_parcel_by_tracking(db, tracking_number, current_user=current_user)
        if parcel.delivery_status == ParcelStatus.PICKED_UP:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot cancel parcel in '{parcel.delivery_status.value}' state; physical custody recovery is required.",
            )

        updated_parcel = ShipmentStateMachine.transition(
            db=db,
            current_user=current_user,
            parcel=parcel,
            to_status=ParcelStatus.CANCELLED,
            remarks=f"Booking cancelled: {req.cancellation_reason}",
            cancellation_reason=req.cancellation_reason,
            source="API"
        )

        # Update payment status accordingly
        if updated_parcel.payment_status == PaymentStatus.PAID:
            updated_parcel.payment_status = PaymentStatus.REFUNDED
        else:
            updated_parcel.payment_status = PaymentStatus.CANCELLED

        from app.services.gpfd.dispatch_service import DispatchService
        DispatchService.cancel_dispatch_for_parcel(
            db=db,
            parcel=updated_parcel,
            actor=current_user,
            reason=req.cancellation_reason,
            commit=False,
        )

        db.commit()
        db.refresh(updated_parcel)
        DispatchService.publish_pending_outbox(db)
        return updated_parcel

    @staticmethod
    def get_shipping_label_pdf(
        db: Session,
        tracking_number: str,
        current_user: Optional[User] = None,
        label_format: str = "a4",
    ) -> bytes:
        parcel = ParcelService.get_parcel_by_tracking(db, tracking_number, current_user=current_user)
        origin_br = db.query(Branch).filter(Branch.id == parcel.origin_branch_id).first() if parcel.origin_branch_id else None
        dest_br = db.query(Branch).filter(Branch.id == parcel.dest_branch_id).first() if parcel.dest_branch_id else None
        parcel_dict = {
            "tracking_number": parcel.tracking_number,
            "service_type": parcel.service_type.value,
            "origin_branch_code": origin_br.branch_code if origin_br else parcel.sender_city,
            "dest_branch_code": dest_br.branch_code if dest_br else parcel.receiver_city,
            "is_fragile": ("FRAGILE" in (parcel.parcel_category or "").upper() or "FRAGILE" in (parcel.special_instructions or "").upper()),
            "handling_instructions": parcel.special_instructions,
            "is_cod": bool(parcel.is_cod),
            "cod_amount": float(parcel.cod_amount or 0),
            "sender_name": parcel.sender_name,
            "sender_address": parcel.sender_address,
            "sender_city": parcel.sender_city,
            "sender_state": parcel.sender_state,
            "sender_pincode": parcel.sender_pincode,
            "sender_phone": parcel.sender_phone,
            "receiver_name": parcel.receiver_name,
            "receiver_address": parcel.receiver_address,
            "receiver_city": parcel.receiver_city,
            "receiver_state": parcel.receiver_state,
            "receiver_pincode": parcel.receiver_pincode,
            "receiver_phone": parcel.receiver_phone,
            "weight_kg": parcel.weight_kg,
            "length_cm": parcel.length_cm,
            "width_cm": parcel.width_cm,
            "height_cm": parcel.height_cm,
            "volumetric_weight_kg": parcel.volumetric_weight_kg,
            "payment_status": parcel.payment_status.value,
            "booking_date": str(parcel.booking_date),
            "qr_public_payload": parcel.tracking_number,
        }
        return generate_shipping_label_pdf(parcel_dict, label_format=label_format)

    @staticmethod
    def get_branch_recommendations(db: Session, current_user: User, tracking_number: str) -> dict:
        """Compute verified company-scoped branch/hub recommendations without auto-committing in manual mode."""
        from app.services.geography_service import haversine_km

        parcel = ParcelService.get_parcel_by_tracking(db, tracking_number, current_user=current_user)
        org_id = parcel.booking_organization_id or (parcel.origin_branch.organization_id if parcel.origin_branch else None)
        branches = (
            db.query(Branch)
            .filter(
                Branch.organization_id == org_id,
                Branch.is_active == True,
                Branch.operating_status == OperatingStatus.ACTIVE,
            )
            .all()
        )

        def _rank(lat: Optional[float], lng: Optional[float], city: str) -> list:
            scored = []
            for b in branches:
                dist = (
                    round(haversine_km(lat, lng, b.latitude, b.longitude), 2)
                    if lat is not None and lng is not None and b.latitude is not None and b.longitude is not None
                    else None
                )
                city_match = bool(city and b.city and city.strip().lower() == b.city.strip().lower())
                scored.append(
                    {
                        "id": b.id,
                        "branch_code": b.branch_code,
                        "branch_name": b.branch_name,
                        "city": b.city,
                        "district": b.district,
                        "is_hub": bool(getattr(b, "is_hub", False)),
                        "hub_type": getattr(b, "hub_type", None),
                        "distance_km": dist,
                        "city_match": city_match,
                    }
                )
            scored.sort(key=lambda x: (0 if x["city_match"] else 1, x["distance_km"] if x["distance_km"] is not None else 99999.0, x["id"]))
            return scored[:10]

        return {
            "tracking_number": parcel.tracking_number,
            "organization_id": org_id,
            "manual_confirmation_required": settings.is_manual_mode,
            "recommended_origin_branches": _rank(parcel.origin_latitude, parcel.origin_longitude, parcel.sender_city),
            "recommended_dest_branches": _rank(parcel.dest_latitude, parcel.dest_longitude, parcel.receiver_city),
            "available_hubs": [
                {
                    "id": b.id,
                    "branch_code": b.branch_code,
                    "branch_name": b.branch_name,
                    "city": b.city,
                    "district": b.district,
                    "hub_type": getattr(b, "hub_type", None),
                }
                for b in branches
                if getattr(b, "is_hub", False)
            ],
        }

    @staticmethod
    def review_parcel(
        db: Session,
        current_user: User,
        tracking_number: str,
        req: ParcelReviewRequest,
    ) -> Parcel:
        """Manually review, approve, request correction, or reject a booked parcel and confirm its branch plan."""
        from app.services.notification_service import NotificationService

        if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Authorized manager role required to review bookings")

        parcel = ParcelService.get_parcel_by_tracking(db, tracking_number, current_user=current_user)
        if parcel.delivery_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.PICKUP_FAILED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel '{parcel.tracking_number}' in '{parcel.delivery_status.value}' cannot be re-reviewed",
            )

        now = datetime.now(timezone.utc)
        actor_ident = format_employee_identity(current_user)
        action = req.action.strip().upper()

        new_orig_id = req.origin_branch_id or parcel.origin_branch_id
        new_dest_id = req.dest_branch_id or parcel.dest_branch_id
        orig_b = db.query(Branch).filter(Branch.id == new_orig_id).first()
        dest_b = db.query(Branch).filter(Branch.id == new_dest_id).first()
        if not orig_b or not dest_b or not orig_b.is_active or not dest_b.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selected origin and destination branches must exist and be active")
        if orig_b.organization_id != dest_b.organization_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Origin and destination branches must belong to the same operating company")
        if current_user.role != UserRole.SUPER_ADMIN and orig_b.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company branch selection is prohibited")

        for hub_id in (req.origin_hub_id, req.dest_hub_id):
            if hub_id is not None:
                hub = db.query(Branch).filter(Branch.id == hub_id, Branch.organization_id == orig_b.organization_id).first()
                if not hub:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selected hub does not belong to operating company")

        parcel.origin_branch_id = orig_b.id
        parcel.dest_branch_id = dest_b.id
        if req.origin_hub_id is not None:
            parcel.origin_hub_id = req.origin_hub_id
        if req.dest_hub_id is not None:
            parcel.dest_hub_id = req.dest_hub_id
        parcel.reviewed_by_id = current_user.id
        parcel.reviewed_at = now
        parcel.review_notes = (req.notes or "").strip() or None

        if action == "APPROVE":
            if not (parcel.sender_address and parcel.receiver_address and parcel.sender_city and parcel.receiver_city):
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Mandatory sender/receiver booking fields are incomplete")
            parcel.review_status = "APPROVED"
            parcel.approved_by_id = current_user.id
            parcel.approved_at = now
            parcel.shipment_plan_confirmed = bool(req.confirm_shipment_plan)
            org_obj = db.query(Organization).filter(Organization.id == orig_b.organization_id).first()
            comp_label = org_obj.name if org_obj else orig_b.branch_name
            remark = (
                f"Booking reviewed and approved by {actor_ident['display']} ({comp_label}). "
                f"Plan: {orig_b.branch_name} -> {dest_b.branch_name}."
            )
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    from_status=parcel.delivery_status,
                    status=parcel.delivery_status,
                    source="BOOKING_REVIEW",
                    branch_id=orig_b.id,
                    employee_id=current_user.id,
                    location_name=f"{orig_b.branch_name}, {orig_b.city}",
                    latitude=orig_b.latitude,
                    longitude=orig_b.longitude,
                    remarks=remark,
                )
            )
            if parcel.customer_id:
                cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
                if cust_u:
                    NotificationService.send_in_app_to_user(
                        db,
                        cust_u,
                        organization_id=orig_b.organization_id,
                        branch_id=orig_b.id,
                        parcel_id=parcel.id,
                        category="BOOKING",
                        severity="INFO",
                        title="Booking Approved for Pickup",
                        message_body=(
                            f"{comp_label}: Your parcel {parcel.tracking_number} has been approved by {actor_ident['display']} "
                            f"and scheduled via {orig_b.branch_name}."
                        ),
                        template_id="BOOKING_APPROVED",
                        action_url=f"/tracking?number={parcel.tracking_number}",
                        dedup_key=f"bk_app:{parcel.id}",
                    )
        elif action == "REQUEST_CORRECTION":
            parcel.review_status = "CORRECTION_REQUIRED"
            parcel.shipment_plan_confirmed = False
            if parcel.customer_id:
                cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
                if cust_u:
                    NotificationService.send_in_app_to_user(
                        db,
                        cust_u,
                        organization_id=orig_b.organization_id,
                        branch_id=orig_b.id,
                        parcel_id=parcel.id,
                        category="BOOKING",
                        severity="WARNING",
                        title="Booking Correction Required",
                        message_body=f"Parcel {parcel.tracking_number} requires correction: {parcel.review_notes or 'Please verify addresses and details.'}",
                        template_id="BOOKING_CORRECTION_REQUIRED",
                        action_url=f"/parcels/{parcel.tracking_number}",
                        dedup_key=f"bk_corr:{parcel.id}:{int(now.timestamp())}",
                    )
        elif action == "REJECT":
            parcel.review_status = "REJECTED"
            parcel.shipment_plan_confirmed = False
            ShipmentStateMachine.transition(
                db=db,
                current_user=current_user,
                parcel=parcel,
                to_status=ParcelStatus.CANCELLED,
                remarks=f"Booking rejected by {actor_ident['display']}: {parcel.review_notes or 'Not serviceable'}",
                cancellation_reason=parcel.review_notes or "Rejected during manual review",
                source="BOOKING_REVIEW",
                commit=False,
            )

        record_audit_log(
            db,
            action=f"PARCEL_REVIEW_{action}",
            resource_type="PARCEL",
            resource_id=parcel.tracking_number,
            actor=current_user,
            organization_id=orig_b.organization_id,
            details={
                "review_status": parcel.review_status,
                "origin_branch_id": orig_b.id,
                "dest_branch_id": dest_b.id,
                "actor": actor_ident["display"],
            },
        )
        db.commit()
        db.refresh(parcel)
        return parcel

