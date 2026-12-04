"""End-to-end automated lifecycle orchestration: stage-aware tasks, two-party handovers, sorting, manifest loading, and exceptions."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import secrets
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence, PickupRequest, ShipmentJourney, ShipmentLeg
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    OperatingStatus,
    ParcelStatus,
    ScanType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import CustodyHandover, OperationalException
from app.models.linehaul import LinehaulManifest, LinehaulManifestItem
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.custody import CustodyScanRequest
from app.services.audit_service import record_audit_log
from app.services.custody_service import CustodyService
from app.services.gpfd.dispatch_service import DispatchService
from app.services.notification_service import NotificationService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.state_machine import ShipmentStateMachine
from app.utils.qr_security import verify_secure_qr_payload

LINEHAUL_VEHICLE_TYPES = {
    VehicleType.VAN,
    VehicleType.LIGHT_COMMERCIAL,
    VehicleType.MINI_TRUCK,
    VehicleType.MEDIUM_TRUCK,
    VehicleType.TRUCK,
    VehicleType.HEAVY_TRUCK,
    VehicleType.CONTAINER_TRUCK,
}


class LifecycleService:
    """Orchestrates clean transitions across pickup, branch handover, sorting, linehaul, and last-mile."""

    @staticmethod
    def _parcel_org_id(parcel: Parcel) -> int:
        return int(
            parcel.current_owner_organization_id
            or parcel.booking_organization_id
            or (parcel.origin_branch.organization_id if parcel.origin_branch else None)
            or (parcel.dest_branch.organization_id if parcel.dest_branch else 1)
        )

    @staticmethod
    def _verify_qr_for_parcel(qr_payload: Optional[str], parcel: Parcel) -> str:
        raw = (qr_payload or "").strip()
        if not raw:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Parcel QR scan payload is required")
        try:
            decoded = verify_secure_qr_payload(raw)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid parcel QR: {exc}")
        if decoded["tracking_number"] != parcel.tracking_number:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Scanned QR belongs to {decoded['tracking_number']}, expected {parcel.tracking_number}",
            )
        return raw

    @classmethod
    def get_parcel_next_action(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
    ) -> Dict[str, Any]:
        """Compute authoritative single stage-aware Next Action for the signed-in user and parcel."""
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        org_id = cls._parcel_org_id(parcel)
        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != org_id:
            if not parcel.dest_branch or parcel.dest_branch.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        active_assign = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .order_by(DeliveryAssignment.id.desc())
            .first()
        )
        pending_handover = (
            db.query(CustodyHandover)
            .filter(
                CustodyHandover.parcel_id == parcel.id,
                CustodyHandover.status == "INITIATED",
            )
            .order_by(CustodyHandover.id.desc())
            .first()
        )
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()

        st = parcel.delivery_status
        origin_branch = parcel.origin_branch
        dest_branch = parcel.dest_branch
        action_code = "VIEW_TIMELINE"
        title = f"Parcel {parcel.tracking_number}: {st.value.replace('_', ' ').title()}"
        subtitle = parcel.current_location or "Track progress"
        primary_cta = None
        nav_target = None

        if current_user.role == UserRole.DELIVERY_AGENT:
            if active_assign and active_assign.employee_id == current_user.id:
                if active_assign.assignment_type == AssignmentType.PICKUP:
                    if st in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
                        action_code = "CONFIRM_PICKUP_FROM_SENDER"
                        title = "Navigate & Collect Parcel from Sender"
                        subtitle = f"{parcel.sender_name} · {parcel.sender_address}, {parcel.sender_city}"
                        primary_cta = "Scan QR & Confirm Pickup"
                        if parcel.origin_latitude is not None and parcel.origin_longitude is not None:
                            nav_target = {
                                "label": f"Sender: {parcel.sender_name}",
                                "latitude": parcel.origin_latitude,
                                "longitude": parcel.origin_longitude,
                            }
                    elif st == ParcelStatus.PICKED_UP:
                        if pending_handover and pending_handover.handover_type == "PICKUP_TO_ORIGIN_BRANCH":
                            action_code = "AWAITING_BRANCH_HANDOVER_ACK"
                            title = "Waiting for Origin Branch QR Receipt"
                            subtitle = (
                                f"Handover #{pending_handover.handover_code} sent to "
                                f"{origin_branch.branch_name if origin_branch else 'Origin Branch'}."
                            )
                        else:
                            action_code = "DELIVER_TO_ORIGIN_BRANCH"
                            title = "Deliver Parcel to Origin Branch"
                            subtitle = f"Head to {origin_branch.branch_name if origin_branch else 'Origin Branch'} and initiate handover"
                            primary_cta = "Handover to Origin Branch"
                        if origin_branch and origin_branch.latitude is not None and origin_branch.longitude is not None:
                            nav_target = {
                                "label": origin_branch.branch_name,
                                "latitude": origin_branch.latitude,
                                "longitude": origin_branch.longitude,
                            }
                elif active_assign.assignment_type == AssignmentType.LAST_MILE:
                    if st == ParcelStatus.AT_DESTINATION_BRANCH:
                        action_code = "COLLECT_AT_DESTINATION_BRANCH"
                        title = "Collect Parcel from Destination Branch"
                        subtitle = f"Scan parcel QR at {dest_branch.branch_name if dest_branch else 'Destination Branch'} to begin last-mile delivery"
                        primary_cta = "Confirm Collection & Go Out For Delivery"
                        if dest_branch and dest_branch.latitude is not None and dest_branch.longitude is not None:
                            nav_target = {
                                "label": dest_branch.branch_name,
                                "latitude": dest_branch.latitude,
                                "longitude": dest_branch.longitude,
                            }
                    elif st == ParcelStatus.OUT_FOR_DELIVERY:
                        action_code = "VERIFY_RECEIVER_AND_DELIVER"
                        title = "Navigate & Complete Receiver Delivery"
                        subtitle = f"Deliver to {parcel.receiver_name} ({parcel.receiver_address}, {parcel.receiver_city})"
                        primary_cta = "Send Delivery OTP & Capture Signature"
                        if parcel.dest_latitude is not None and parcel.dest_longitude is not None:
                            nav_target = {
                                "label": f"Receiver: {parcel.receiver_name}",
                                "latitude": parcel.dest_latitude,
                                "longitude": parcel.dest_longitude,
                            }
        else:
            # Branch / Admin role guidance
            if pending_handover and pending_handover.handover_type == "PICKUP_TO_ORIGIN_BRANCH":
                action_code = "CONFIRM_INWARD_HANDOVER"
                title = "Confirm Physical Parcel Receipt at Origin Branch"
                subtitle = f"Pending handover {pending_handover.handover_code} from pickup agent"
                primary_cta = "Scan QR & Confirm Branch Receipt"
            elif st == ParcelStatus.AT_ORIGIN_BRANCH:
                action_code = "SORT_PARCEL"
                title = "Sort Parcel for Destination Corridor"
                subtitle = f"Destination: {dest_branch.branch_name if dest_branch else parcel.receiver_city}"
                primary_cta = "Confirm Destination Sorting"
            elif st == ParcelStatus.SORTED:
                action_code = "ALLOCATE_OR_LOAD_MANIFEST"
                title = "Ready for Linehaul Vehicle Allocation & Loading"
                subtitle = f"Sorted for {dest_branch.branch_name if dest_branch else parcel.receiver_city}"
                primary_cta = "Auto-Allocate to Linehaul Manifest"
            elif st == ParcelStatus.AT_DESTINATION_BRANCH and not active_assign:
                action_code = "DISPATCH_LAST_MILE"
                title = "Assign or Auto-Dispatch Last-Mile Agent"
                subtitle = f"Parcel received at {dest_branch.branch_name if dest_branch else 'Destination Branch'}"
                primary_cta = "Dispatch Last-Mile Agent"

        return {
            "tracking_number": parcel.tracking_number,
            "parcel_id": parcel.id,
            "parcel_status": st.value,
            "action_code": action_code,
            "title": title,
            "subtitle": subtitle,
            "primary_cta": primary_cta,
            "navigation_target": nav_target,
            "active_assignment_id": active_assign.id if active_assign else None,
            "active_assignment_type": active_assign.assignment_type.value if active_assign else None,
            "pending_handover": (
                {
                    "id": pending_handover.id,
                    "handover_code": pending_handover.handover_code,
                    "handover_type": pending_handover.handover_type,
                    "status": pending_handover.status,
                    "initiated_by_id": pending_handover.initiated_by_id,
                    "can_confirm": pending_handover.initiated_by_id != current_user.id,
                }
                if pending_handover
                else None
            ),
            "current_leg_sequence": journey.current_leg_sequence if journey else None,
            "journey_status": journey.journey_status if journey else None,
        }

    @classmethod
    def get_agent_workflow_tasks(cls, db: Session, current_user: User) -> Dict[str, Any]:
        """Unified active workflow tasks for signed-in Delivery Agent / Driver across pickup, dropoff, linehaul & last-mile."""
        assigns = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.employee_id == current_user.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .order_by(DeliveryAssignment.id.desc())
            .all()
        )
        tasks: List[Dict[str, Any]] = []
        for a in assigns:
            if not a.parcel:
                continue
            tasks.append(cls.get_parcel_next_action(db, current_user, a.parcel.tracking_number))

        manifests = (
            db.query(LinehaulManifest)
            .filter(
                LinehaulManifest.driver_id == current_user.id,
                LinehaulManifest.status.in_(["DRAFT", "SEALED", "IN_TRANSIT", "ARRIVED"]),
            )
            .order_by(LinehaulManifest.id.desc())
            .all()
        )
        manifest_tasks = [
            {
                "manifest_id": m.id,
                "manifest_number": m.manifest_number,
                "status": m.status.value,
                "origin_branch_name": m.origin_branch.branch_name if m.origin_branch else None,
                "dest_branch_name": m.dest_branch.branch_name if m.dest_branch else None,
                "expected_parcel_count": m.expected_parcel_count,
                "loaded_verified_count": sum(1 for it in m.items if getattr(it, "loaded_verified", False)),
                "action": "DRIVE_LINEHAUL" if m.status.value == "IN_TRANSIT" else "LOAD_AND_DEPART",
            }
            for m in manifests
        ]
        return {
            "agent_id": current_user.id,
            "parcel_tasks": tasks,
            "linehaul_tasks": manifest_tasks,
            "total_active": len(tasks) + len(manifest_tasks),
        }

    @classmethod
    def confirm_pickup_from_sender(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        qr_payload: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Agent verifies QR & confirms pickup from sender cleanly (no duplicate CustodyScan)
        and auto-transitions dashboard guidance to 'Deliver Parcel to Origin Branch'.
        """
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        org_id = cls._parcel_org_id(parcel)
        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != org_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        if current_user.role == UserRole.DELIVERY_AGENT:
            active_assign = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.employee_id == current_user.id,
                    DeliveryAssignment.assignment_type == AssignmentType.PICKUP,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .first()
            )
            if not active_assign:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the assigned pickup agent can confirm pickup",
                )
        else:
            active_assign = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.assignment_type == AssignmentType.PICKUP,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .first()
            )

        now = datetime.now(timezone.utc)
        if parcel.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
            payload_to_verify = qr_payload or parcel.qr_code_data or parcel.tracking_number
            cls._verify_qr_for_parcel(payload_to_verify, parcel)
            CustodyService.process_scan(
                db,
                current_user,
                CustodyScanRequest(
                    tracking_number=parcel.tracking_number,
                    qr_payload=payload_to_verify,
                    scan_type=ScanType.PICKUP_VERIFICATION,
                    branch_id=parcel.origin_branch_id,
                    vehicle_id=active_assign.vehicle_id if active_assign else parcel.current_vehicle_id,
                    scan_reference=f"PICKUP-{parcel.tracking_number}-{secrets.token_hex(4)}",
                    latitude=latitude if latitude is not None else parcel.origin_latitude,
                    longitude=longitude if longitude is not None else parcel.origin_longitude,
                    notes=notes or "Pickup verified at sender doorstep",
                    timestamp=now,
                ),
                commit=False,
            )
        elif parcel.delivery_status != ParcelStatus.PICKED_UP:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot confirm pickup when parcel is '{parcel.delivery_status.value}'",
            )

        if active_assign:
            active_assign.status = AssignmentStatus.IN_PROGRESS

        req = db.query(PickupRequest).filter(PickupRequest.parcel_id == parcel.id).first()
        if req:
            req.status = "PICKED_UP"

        origin_branch = parcel.origin_branch
        branch_route_info = None
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        if journey:
            leg1 = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "PICKUP_TO_SENDER")
                .first()
            )
            if leg1:
                leg1.status = "COMPLETED"
                leg1.completed_at = leg1.completed_at or now
            leg2 = (
                db.query(ShipmentLeg)
                .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "SENDER_TO_ORIGIN_BRANCH")
                .first()
            )
            if leg2:
                leg2.assigned_agent_id = active_assign.employee_id if active_assign else current_user.id
                leg2.assigned_vehicle_id = active_assign.vehicle_id if active_assign else None
                leg2.status = "IN_PROGRESS"
                leg2.started_at = leg2.started_at or now
                journey.current_leg_sequence = leg2.sequence_order
                if (
                    origin_branch
                    and origin_branch.latitude is not None
                    and origin_branch.longitude is not None
                    and (latitude is not None or parcel.origin_latitude is not None)
                ):
                    try:
                        s_lat = latitude if latitude is not None else float(parcel.origin_latitude)
                        s_lng = longitude if longitude is not None else float(parcel.origin_longitude)
                        alts = compute_alternative_road_routes(
                            s_lat, s_lng, float(origin_branch.latitude), float(origin_branch.longitude), max_alternatives=3
                        )
                        leg2.alternatives_json = json.dumps(alts["alternatives"])
                        leg2.selected_alternative_id = alts["selected_alternative_id"]
                        branch_route_info = alts["alternatives"][0] if alts["alternatives"] else None
                    except Exception:
                        pass

        db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "next_step": "DELIVER_TO_ORIGIN_BRANCH",
            "origin_branch": (
                {
                    "id": origin_branch.id,
                    "branch_name": origin_branch.branch_name,
                    "address": origin_branch.address,
                    "latitude": origin_branch.latitude,
                    "longitude": origin_branch.longitude,
                }
                if origin_branch
                else None
            ),
            "route_preview": branch_route_info,
        }

    @classmethod
    def initiate_handover(
        cls,
        db: Session,
        current_user: User,
        *,
        tracking_number: str,
        handover_type: str = "PICKUP_TO_ORIGIN_BRANCH",
        branch_id: Optional[int] = None,
        manifest_id: Optional[int] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        notes: Optional[str] = None,
    ) -> CustodyHandover:
        """
        Initiates a two-party physical parcel handover request. Custody DOES NOT transfer
        until a second authorized user confirms receipt with a QR scan.
        """
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        org_id = cls._parcel_org_id(parcel)
        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != org_id:
            if not parcel.dest_branch or parcel.dest_branch.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        ht = handover_type.strip().upper()
        if ht == "PICKUP_TO_ORIGIN_BRANCH" and parcel.delivery_status != ParcelStatus.PICKED_UP:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel must be PICKED_UP to initiate origin branch handover (current: {parcel.delivery_status.value})",
            )
        if ht == "BRANCH_TO_LAST_MILE_AGENT" and parcel.delivery_status != ParcelStatus.AT_DESTINATION_BRANCH:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel must be AT_DESTINATION_BRANCH to initiate last-mile handover (current: {parcel.delivery_status.value})",
            )

        existing = (
            db.query(CustodyHandover)
            .filter(
                CustodyHandover.parcel_id == parcel.id,
                CustodyHandover.handover_type == ht,
                CustodyHandover.status == "INITIATED",
            )
            .first()
        )
        if existing:
            return existing

        target_branch_id = branch_id or (
            parcel.dest_branch_id if ht == "BRANCH_TO_LAST_MILE_AGENT" else parcel.origin_branch_id
        )
        ho = CustodyHandover(
            organization_id=org_id,
            parcel_id=parcel.id,
            branch_id=target_branch_id,
            vehicle_id=parcel.current_vehicle_id,
            manifest_id=manifest_id,
            handover_type=ht,
            status="INITIATED",
            handover_code=f"HO-{parcel.id}-{secrets.token_hex(4).upper()}",
            initiated_by_id=current_user.id,
            latitude=latitude,
            longitude=longitude,
            notes=notes,
        )
        db.add(ho)
        db.flush()

        # Notify receiving staff or agent
        if ht == "PICKUP_TO_ORIGIN_BRANCH":
            branch_staff = (
                db.query(User)
                .filter(
                    User.organization_id == org_id,
                    User.is_active == True,
                    User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
                )
                .all()
            )
            for mgr in branch_staff:
                if mgr.role == UserRole.BRANCH_MANAGER and mgr.branch_id and target_branch_id and mgr.branch_id != target_branch_id:
                    continue
                if mgr.id == current_user.id:
                    continue
                NotificationService.send_in_app_to_user(
                    db,
                    mgr,
                    organization_id=org_id,
                    branch_id=target_branch_id,
                    parcel_id=parcel.id,
                    category="HANDOVER",
                    severity="INFO",
                    title=f"Incoming Origin Branch Handover: {parcel.tracking_number}",
                    message_body=f"{current_user.full_name} arrived with {parcel.tracking_number}. Scan QR to acknowledge receipt.",
                    template_id="HANDOVER_INWARD_PENDING",
                    action_url="/qr-scanner",
                    dedup_key=f"ho:{ho.id}:user:{mgr.id}",
                )

        db.commit()
        db.refresh(ho)
        return ho

    @classmethod
    def confirm_handover(
        cls,
        db: Session,
        current_user: User,
        *,
        handover_id: int,
        qr_payload: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Second-party verification confirming physical receipt of parcel via QR scan.
        Strictly prohibits self-confirmation (initiated_by_id != current_user.id).
        """
        ho = db.query(CustodyHandover).filter(CustodyHandover.id == handover_id).first()
        if not ho:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Handover record not found")
        if ho.status != "INITIATED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Handover #{ho.handover_code} is already '{ho.status}'",
            )
        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != ho.organization_id:
            parcel_tmp = ho.parcel
            if not parcel_tmp or not parcel_tmp.dest_branch or parcel_tmp.dest_branch.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Handover record not found")

        if ho.initiated_by_id == current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Two-party custody verification failed: initiator cannot self-confirm receipt",
            )

        parcel = ho.parcel
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
        cls._verify_qr_for_parcel(qr_payload, parcel)

        now = datetime.now(timezone.utc)
        scan_type = (
            ScanType.OUT_FOR_DELIVERY
            if ho.handover_type == "BRANCH_TO_LAST_MILE_AGENT"
            else ScanType.ORIGIN_INWARD
        )
        scan_res = CustodyService.process_scan(
            db,
            current_user,
            CustodyScanRequest(
                tracking_number=parcel.tracking_number,
                qr_payload=qr_payload,
                scan_type=scan_type,
                branch_id=ho.branch_id or parcel.origin_branch_id,
                vehicle_id=ho.vehicle_id,
                scan_reference=f"HO-{ho.id}-{secrets.token_hex(4)}",
                latitude=latitude,
                longitude=longitude,
                notes=notes or f"Two-party handover {ho.handover_code} confirmed by {current_user.full_name}",
                timestamp=now,
            ),
            commit=False,
        )

        ho.status = "CONFIRMED"
        ho.received_by_id = current_user.id
        ho.qr_verified = True
        ho.scan_id = scan_res.id
        ho.confirmed_at = now

        if ho.handover_type == "PICKUP_TO_ORIGIN_BRANCH":
            active_pickups = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.assignment_type == AssignmentType.PICKUP,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .all()
            )
            for assign in active_pickups:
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
                if assign.vehicle_id:
                    veh = db.query(Vehicle).filter(Vehicle.id == assign.vehicle_id).first()
                    if veh and veh.status == VehicleStatus.ASSIGNED:
                        veh.status = VehicleStatus.AVAILABLE
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
            if journey:
                leg2 = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "SENDER_TO_ORIGIN_BRANCH")
                    .first()
                )
                if leg2:
                    leg2.status = "COMPLETED"
                    leg2.completed_at = now
        elif ho.handover_type == "BRANCH_TO_LAST_MILE_AGENT":
            lm_assign = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.assignment_type == AssignmentType.LAST_MILE,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .order_by(DeliveryAssignment.id.desc())
                .first()
            )
            if lm_assign:
                lm_assign.status = AssignmentStatus.IN_PROGRESS
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
            if journey:
                last_leg = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "DEST_BRANCH_TO_CONSIGNEE")
                    .first()
                )
                if last_leg:
                    last_leg.status = "IN_PROGRESS"
                    last_leg.started_at = last_leg.started_at or now
                    journey.current_leg_sequence = last_leg.sequence_order
            NotificationService.notify_out_for_delivery(
                db=db,
                organization_id=ho.organization_id,
                recipient_phone=parcel.receiver_phone,
                tracking_number=parcel.tracking_number,
                driver_name=current_user.full_name,
                eta_minutes=30.0,
                parcel_id=parcel.id,
                target_user_id=parcel.customer_id,
            )

        record_audit_log(
            db,
            action=f"HANDOVER_CONFIRMED_{ho.handover_type}",
            resource_type="PARCEL",
            resource_id=parcel.tracking_number,
            actor=current_user,
            organization_id=ho.organization_id,
            details={"handover_id": ho.id, "initiated_by": ho.initiated_by_id, "received_by": current_user.id},
        )
        db.commit()
        db.refresh(ho)
        return {
            "handover_id": ho.id,
            "handover_code": ho.handover_code,
            "handover_type": ho.handover_type,
            "status": ho.status,
            "tracking_number": parcel.tracking_number,
            "new_parcel_status": parcel.delivery_status.value,
            "confirmed_at": ho.confirmed_at.isoformat() if ho.confirmed_at else None,
        }

    @classmethod
    def get_sorting_queue(
        cls,
        db: Session,
        current_user: User,
        branch_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Group origin-branch parcels by destination branch/district for sorting & linehaul allocation."""
        q = db.query(Parcel).filter(Parcel.delivery_status.in_([ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED]))
        if current_user.role != UserRole.SUPER_ADMIN:
            q = q.filter(Parcel.origin_branch.has(Branch.organization_id == current_user.organization_id))
            if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
                q = q.filter(Parcel.origin_branch_id == current_user.branch_id)
        if branch_id is not None:
            q = q.filter(Parcel.origin_branch_id == branch_id)

        parcels = q.order_by(Parcel.created_at.asc()).all()
        # Exclude parcels already placed onto active manifest items
        active_manifest_pids = {
            row[0]
            for row in db.query(LinehaulManifestItem.parcel_id)
            .filter(LinehaulManifestItem.is_active == True)  # noqa: E712
            .all()
        }

        groups: Dict[int, Dict[str, Any]] = {}
        for p in parcels:
            if p.id in active_manifest_pids:
                continue
            dest = p.dest_branch
            key = p.dest_branch_id
            if key not in groups:
                groups[key] = {
                    "dest_branch_id": key,
                    "dest_branch_name": dest.branch_name if dest else p.receiver_city,
                    "dest_district": dest.district if dest else p.receiver_district,
                    "dest_hub_id": dest.parent_hub_id if dest else None,
                    "total_count": 0,
                    "sorted_count": 0,
                    "awaiting_sorting_count": 0,
                    "total_weight_kg": 0.0,
                    "parcels": [],
                }
            g = groups[key]
            g["total_count"] += 1
            if p.delivery_status == ParcelStatus.SORTED:
                g["sorted_count"] += 1
            else:
                g["awaiting_sorting_count"] += 1
            g["total_weight_kg"] = round(g["total_weight_kg"] + float(p.weight_kg or 0.0), 2)
            g["parcels"].append(
                {
                    "id": p.id,
                    "tracking_number": p.tracking_number,
                    "weight_kg": p.weight_kg,
                    "status": p.delivery_status.value,
                    "origin_branch_id": p.origin_branch_id,
                    "receiver_city": p.receiver_city,
                }
            )

        return {
            "group_count": len(groups),
            "groups": list(groups.values()),
        }

    @classmethod
    def sort_parcel_to_destination(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        qr_payload: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Confirm parcel sorting by QR scan -> transitions AT_ORIGIN_BRANCH -> SORTED."""
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
        payload_to_verify = qr_payload or parcel.qr_code_data or parcel.tracking_number
        cls._verify_qr_for_parcel(payload_to_verify, parcel)
        if parcel.delivery_status == ParcelStatus.SORTED:
            return {"tracking_number": parcel.tracking_number, "status": "SORTED", "already_sorted": True}

        scan_res = CustodyService.process_scan(
            db,
            current_user,
            CustodyScanRequest(
                tracking_number=parcel.tracking_number,
                qr_payload=payload_to_verify,
                scan_type=ScanType.SORTING,
                branch_id=parcel.origin_branch_id,
                scan_reference=f"SORT-{parcel.tracking_number}-{secrets.token_hex(4)}",
                notes=f"Sorted for destination {parcel.dest_branch.branch_name if parcel.dest_branch else parcel.receiver_city}",
            ),
            commit=True,
        )
        return {"tracking_number": parcel.tracking_number, "status": scan_res.new_parcel_status.value, "scan_id": scan_res.id}

    @classmethod
    def auto_allocate_manifests(
        cls,
        db: Session,
        current_user: User,
        origin_branch_id: int,
    ) -> Dict[str, Any]:
        """
        Intelligently allocate unassigned SORTED/AT_ORIGIN_BRANCH parcels at origin_branch_id
        into destination-grouped DRAFT LinehaulManifests using capacity-aware Best-Fit Decreasing packing.
        """
        from app.services.linehaul_service import LinehaulService

        origin = db.query(Branch).filter(Branch.id == origin_branch_id).first()
        if not origin:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Origin branch not found")
        if current_user.role != UserRole.SUPER_ADMIN and origin.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company manifest allocation denied")

        active_pids = {
            row[0]
            for row in db.query(LinehaulManifestItem.parcel_id)
            .filter(LinehaulManifestItem.is_active == True)  # noqa: E712
            .all()
        }
        eligible = (
            db.query(Parcel)
            .filter(
                Parcel.origin_branch_id == origin_branch_id,
                Parcel.dest_branch_id != origin_branch_id,
                Parcel.delivery_status.in_([ParcelStatus.SORTED, ParcelStatus.AT_ORIGIN_BRANCH]),
            )
            .order_by(Parcel.weight_kg.desc(), Parcel.created_at.asc())
            .all()
        )
        unassigned = [p for p in eligible if p.id not in active_pids]
        if not unassigned:
            return {"created_manifests": [], "message": "No unassigned origin-branch parcels waiting for allocation"}

        avail_vehicles = (
            db.query(Vehicle)
            .filter(
                Vehicle.organization_id == origin.organization_id,
                Vehicle.is_active == True,
                Vehicle.status == VehicleStatus.AVAILABLE,
                Vehicle.vehicle_type.in_(list(LINEHAUL_VEHICLE_TYPES)),
            )
            .order_by(Vehicle.max_weight_kg.desc())
            .all()
        )
        used_veh_ids = {
            m.vehicle_id
            for m in db.query(LinehaulManifest)
            .filter(
                LinehaulManifest.organization_id == origin.organization_id,
                LinehaulManifest.vehicle_id.isnot(None),
                LinehaulManifest.status.in_(["DRAFT", "SEALED", "IN_TRANSIT"]),
            )
            .all()
        }
        free_vehicles = [v for v in avail_vehicles if v.id not in used_veh_ids]

        by_dest: Dict[int, List[Parcel]] = {}
        for p in unassigned:
            by_dest.setdefault(p.dest_branch_id, []).append(p)

        created_manifests: List[Dict[str, Any]] = []
        for dest_id, dest_parcels in by_dest.items():
            total_w = sum(float(p.weight_kg or 0.0) for p in dest_parcels)
            # Pick smallest vehicle whose max_weight_kg fits total_w, else largest available vehicle
            fitting = [v for v in free_vehicles if float(v.max_weight_kg or 0.0) >= total_w]
            chosen_veh = min(fitting, key=lambda v: float(v.max_weight_kg or 0.0)) if fitting else (
                free_vehicles[0] if free_vehicles else None
            )
            if chosen_veh:
                free_vehicles.remove(chosen_veh)

            max_cap = float(chosen_veh.max_weight_kg) if chosen_veh else 5000.0
            # Partition parcels into capacity-safe manifest batches
            batches: List[List[Parcel]] = []
            cur_batch: List[Parcel] = []
            cur_w = 0.0
            for p in dest_parcels:
                pw = float(p.weight_kg or 0.0)
                if cur_batch and cur_w + pw > max_cap:
                    batches.append(cur_batch)
                    cur_batch = [p]
                    cur_w = pw
                else:
                    cur_batch.append(p)
                    cur_w += pw
            if cur_batch:
                batches.append(cur_batch)

            for idx, batch in enumerate(batches):
                m_veh_id = chosen_veh.id if (idx == 0 and chosen_veh) else None
                m = LinehaulManifest(
                    organization_id=origin.organization_id,
                    manifest_number=LinehaulService._generate_unique_code(db, LinehaulManifest, LinehaulManifest.manifest_number, "LM"),
                    origin_branch_id=origin_branch_id,
                    dest_branch_id=dest_id,
                    vehicle_id=m_veh_id,
                    driver_id=chosen_veh.assigned_employee_id if (idx == 0 and chosen_veh) else None,
                    expected_parcel_count=len(batch),
                    total_weight_kg=round(sum(float(x.weight_kg or 0.0) for x in batch), 2),
                    notes="Auto-allocated via destination sorting engine",
                    created_by_id=current_user.id,
                )
                db.add(m)
                db.flush()
                for p in batch:
                    db.add(
                        LinehaulManifestItem(
                            manifest_id=m.id,
                            parcel_id=p.id,
                            is_active=True,
                        )
                    )
                created_manifests.append(
                    {
                        "manifest_id": m.id,
                        "manifest_number": m.manifest_number,
                        "dest_branch_id": dest_id,
                        "vehicle_id": m.vehicle_id,
                        "parcel_count": len(batch),
                        "total_weight_kg": m.total_weight_kg,
                    }
                )

        db.commit()
        return {
            "allocated_manifest_count": len(created_manifests),
            "created_manifests": created_manifests,
        }

    @classmethod
    def verify_manifest_item_load(
        cls,
        db: Session,
        current_user: User,
        manifest_id: int,
        qr_payload: str,
    ) -> Dict[str, Any]:
        """Itemized per-parcel QR loading verification — scanning a manifest header QR never marks items loaded."""
        manifest = db.query(LinehaulManifest).filter(LinehaulManifest.id == manifest_id).first()
        if not manifest:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linehaul manifest not found")
        if current_user.role != UserRole.SUPER_ADMIN and manifest.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linehaul manifest not found")

        try:
            decoded = verify_secure_qr_payload(qr_payload.strip())
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid parcel QR: {exc}")

        tn = decoded["tracking_number"]
        item = (
            db.query(LinehaulManifestItem)
            .join(Parcel, LinehaulManifestItem.parcel_id == Parcel.id)
            .filter(
                LinehaulManifestItem.manifest_id == manifest.id,
                LinehaulManifestItem.is_active == True,
                Parcel.tracking_number == tn,
            )
            .first()
        )
        if not item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Parcel '{tn}' is not an active expected item on manifest {manifest.manifest_number}",
            )

        now = datetime.now(timezone.utc)
        item.loaded_verified = True
        item.loaded_by_id = current_user.id
        item.scanned_out_at = item.scanned_out_at or now
        db.flush()

        all_items = db.query(LinehaulManifestItem).filter(LinehaulManifestItem.manifest_id == manifest.id, LinehaulManifestItem.is_active == True).all()
        verified_count = sum(1 for it in all_items if it.loaded_verified)
        if all_items and verified_count == len(all_items):
            manifest.loading_completed_at = now
        db.commit()

        return {
            "manifest_id": manifest.id,
            "manifest_number": manifest.manifest_number,
            "tracking_number": tn,
            "loaded_verified": True,
            "verified_count": verified_count,
            "total_expected": len(all_items),
            "all_items_loaded": verified_count == len(all_items),
        }

    @classmethod
    def list_exceptions(
        cls,
        db: Session,
        current_user: User,
        status_filter: Optional[str] = None,
    ) -> Dict[str, Any]:
        q = db.query(OperationalException)
        if current_user.role != UserRole.SUPER_ADMIN:
            q = q.filter(OperationalException.organization_id == current_user.organization_id)
            if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
                q = q.filter(
                    (OperationalException.branch_id.is_(None))
                    | (OperationalException.branch_id == current_user.branch_id)
                )
        if status_filter:
            q = q.filter(OperationalException.status == status_filter.strip().upper())

        rows = q.order_by(OperationalException.created_at.desc()).limit(100).all()
        return {
            "count": len(rows),
            "exceptions": [
                {
                    "id": e.id,
                    "organization_id": e.organization_id,
                    "branch_id": e.branch_id,
                    "parcel_id": e.parcel_id,
                    "tracking_number": e.parcel.tracking_number if e.parcel else None,
                    "dispatch_request_id": e.dispatch_request_id,
                    "exception_type": e.exception_type,
                    "severity": e.severity,
                    "status": e.status,
                    "title": e.title,
                    "description": e.description,
                    "resolution_notes": e.resolution_notes,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                    "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None,
                }
                for e in rows
            ],
        }

    @classmethod
    def resolve_exception(
        cls,
        db: Session,
        current_user: User,
        exception_id: int,
        resolution_notes: str,
        target_status: str = "RESOLVED",
    ) -> Dict[str, Any]:
        if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized to resolve exceptions")
        exc = db.query(OperationalException).filter(OperationalException.id == exception_id).first()
        if not exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Operational exception not found")
        if current_user.role != UserRole.SUPER_ADMIN and exc.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Operational exception not found")

        now = datetime.now(timezone.utc)
        exc.status = target_status.strip().upper()
        exc.resolved_by_id = current_user.id
        exc.resolution_notes = resolution_notes.strip()
        exc.resolved_at = now
        db.commit()
        return {
            "id": exc.id,
            "status": exc.status,
            "resolution_notes": exc.resolution_notes,
            "resolved_at": exc.resolved_at.isoformat(),
        }
