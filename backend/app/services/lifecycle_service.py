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
    RouteStatus,
    RouteStopStatus,
    RouteStopType,
    ScanType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import CustodyHandover, OperationalException
from app.models.linehaul import LinehaulManifest, LinehaulManifestItem
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.custody import CustodyScanRequest
from app.services.assignment_service import _lock_row
from app.services.audit_service import record_audit_log
from app.services.custody_service import CustodyService
from app.services.gpfd.dispatch_service import DispatchService
from app.services.lifecycle_workflow_helpers import (
    build_operations_center_queues,
    check_direct_delivery_eligibility,
    create_stage_navigation_route,
    get_effective_dispatch_policy,
    optimize_agent_pickup_sequence,
    record_lifecycle_exception,
    resolve_next_destination_spec,
    serialize_navigation_route,
)
from app.services.identity_enrichment import format_employee_identity
from app.services.notification_service import NotificationService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.routing.local import haversine_km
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

    @staticmethod
    def _get_scoped_parcel(db: Session, current_user: User, tracking_number: str) -> Parcel:
        clean_tn = tracking_number.strip().upper()
        parcel = db.query(Parcel).filter(Parcel.tracking_number == clean_tn).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
        org_id = LifecycleService._parcel_org_id(parcel)
        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != org_id:
            if not parcel.dest_branch or parcel.dest_branch.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
        return parcel

    @staticmethod
    def _require_agent_active_assignment(
        db: Session,
        current_user: User,
        parcel: Parcel,
        *,
        assignment_types: tuple[AssignmentType, ...],
        lock: bool = False,
    ) -> Optional[DeliveryAssignment]:
        q = db.query(DeliveryAssignment).filter(
            DeliveryAssignment.parcel_id == parcel.id,
            DeliveryAssignment.assignment_type.in_(list(assignment_types)),
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
        )
        if lock:
            q = _lock_row(q, db)
        active = q.order_by(DeliveryAssignment.id.desc()).first()
        if current_user.role == UserRole.DELIVERY_AGENT:
            if not active or active.employee_id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the actively assigned delivery agent can perform this action",
                )
        return active

    @classmethod
    def get_parcel_next_action(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
    ) -> Dict[str, Any]:
        """Compute authoritative single stage-aware Next Action for the signed-in user and parcel."""
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        org_id = cls._parcel_org_id(parcel)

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
        wf_stage = (active_assign.workflow_stage if active_assign else None) or "ASSIGNED"

        action_code = "VIEW_TIMELINE"
        title = f"Parcel {parcel.tracking_number}: {st.value.replace('_', ' ').title()}"
        subtitle = parcel.current_location or "Track progress"
        primary_cta = None
        confirmation_statement = None
        nav_target = None
        next_dest_info = None
        active_route_data = None
        multi_pickup_info: Dict[str, Any] = {"additional_pending_pickups_count": 0}

        if active_assign and active_assign.active_route_id:
            r_obj = db.query(DeliveryRoute).filter(DeliveryRoute.id == active_assign.active_route_id).first()
            active_route_data = serialize_navigation_route(r_obj)

        # Resolve expected / assigned next destination metadata cleanly
        if active_assign and active_assign.next_destination_type:
            is_recv = active_assign.next_destination_type == "RECEIVER"
            next_dest_info = {
                "next_destination_type": active_assign.next_destination_type,
                "heading": "Next Destination: Receiver Location" if is_recv else "Next Destination: Origin Branch",
                "branch_id": active_assign.next_destination_branch_id,
                "branch_name": origin_branch.branch_name if (not is_recv and origin_branch) else None,
                "company_name": origin_branch.organization.name if (origin_branch and origin_branch.organization) else None,
                "label": active_assign.next_destination_label,
                "address": active_assign.next_destination_address,
                "city": parcel.receiver_city if is_recv else (origin_branch.city if origin_branch else parcel.sender_city),
                "district": (parcel.receiver_district or parcel.receiver_city) if is_recv else (origin_branch.district if origin_branch else None),
                "latitude": active_assign.next_destination_lat,
                "longitude": active_assign.next_destination_lng,
                "estimated_distance_km": active_assign.next_destination_distance_km,
                "estimated_duration_min": active_assign.next_destination_duration_min,
                "branch_receiving_available": (
                    bool(origin_branch.is_active and origin_branch.operating_status == OperatingStatus.ACTIVE)
                    if (not is_recv and origin_branch)
                    else None
                ),
            }
        elif active_assign:
            next_dest_info = resolve_next_destination_spec(
                db, parcel, active_assign, compute_route=False
            )

        if current_user.role == UserRole.DELIVERY_AGENT:
            # Multi-parcel pending pickups for this agent (Scenario 4)
            other_pickups = (
                db.query(DeliveryAssignment)
                .join(Parcel, DeliveryAssignment.parcel_id == Parcel.id)
                .filter(
                    DeliveryAssignment.employee_id == current_user.id,
                    DeliveryAssignment.assignment_type == AssignmentType.PICKUP,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                    Parcel.id != parcel.id,
                    Parcel.delivery_status.in_([ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED]),
                )
                .order_by(DeliveryAssignment.id.asc())
                .all()
            )
            multi_pickup_info = {
                "additional_pending_pickups_count": len(other_pickups),
                "next_pickup_tracking_number": other_pickups[0].parcel.tracking_number if other_pickups else None,
                "next_pickup_address": other_pickups[0].parcel.sender_address if other_pickups else None,
            }

            if active_assign and active_assign.employee_id == current_user.id:
                if active_assign.assignment_type == AssignmentType.PICKUP:
                    if st in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
                        if wf_stage in {"ASSIGNED", "ACCEPTED"}:
                            action_code = "START_NAVIGATION_TO_SENDER"
                            title = "Navigate to Sender Pickup Location"
                            subtitle = f"{parcel.sender_name} · {parcel.sender_address}, {parcel.sender_city}"
                            primary_cta = "Start Navigation to Sender"
                        elif wf_stage == "EN_ROUTE_TO_PICKUP":
                            action_code = "CONFIRM_PICKUP_ARRIVAL"
                            title = "En Route to Sender Location"
                            subtitle = f"Confirm when you arrive at {parcel.sender_address}, {parcel.sender_city}"
                            primary_cta = "I Have Reached the Pickup Location"
                        elif wf_stage == "ARRIVED_AT_PICKUP":
                            action_code = "SCAN_PICKUP_QR"
                            title = "Scan Parcel QR to Verify Collection"
                            subtitle = f"Verify physical parcel barcode/QR for {parcel.tracking_number} at sender doorstep"
                            primary_cta = "Scan Parcel QR"
                        elif wf_stage == "PICKUP_VERIFIED":
                            action_code = "CONFIRM_PICKUP_FROM_SENDER"
                            title = "Confirm Physical Parcel Pickup"
                            subtitle = f"QR verified for {parcel.tracking_number}. Acknowledge collection to receive custody."
                            primary_cta = "I Have Picked Up the Parcel"
                            confirmation_statement = (
                                "I confirm that I have physically collected this parcel from the sender and accept responsibility for its transportation."
                            )
                        else:
                            action_code = "CONFIRM_PICKUP_FROM_SENDER"
                            title = "Navigate & Collect Parcel from Sender"
                            subtitle = f"{parcel.sender_name} · {parcel.sender_address}, {parcel.sender_city}"
                            primary_cta = "I Have Picked Up the Parcel"
                            confirmation_statement = (
                                "I confirm that I have physically collected this parcel from the sender and accept responsibility for its transportation."
                            )
                        if parcel.origin_latitude is not None and parcel.origin_longitude is not None:
                            nav_target = {
                                "label": f"Sender: {parcel.sender_name}",
                                "latitude": parcel.origin_latitude,
                                "longitude": parcel.origin_longitude,
                            }
                    elif st == ParcelStatus.PICKED_UP:
                        if pending_handover and pending_handover.handover_type == "PICKUP_TO_ORIGIN_BRANCH":
                            wf_stage = "BRANCH_HANDOVER_PENDING"
                            action_code = "AWAITING_BRANCH_HANDOVER_ACK"
                            title = "Waiting for Branch Receipt Confirmation"
                            subtitle = (
                                f"Handover #{pending_handover.handover_code} sent to "
                                f"{origin_branch.branch_name if origin_branch else 'Origin Branch'}."
                            )
                        elif wf_stage in {"PICKUP_VERIFIED", "READY_FOR_TRANSPORT"} or not active_assign.transport_started_at:
                            # Scenario 4 multi-pickup check OR Scenario A/B Start Delivery CTA
                            if len(other_pickups) > 0:
                                action_code = "NAVIGATE_TO_NEXT_PICKUP"
                                title = "Additional Pickups Pending on Route"
                                subtitle = f"{len(other_pickups)} more pickup(s) scheduled ({other_pickups[0].parcel.tracking_number}) before branch drop-off."
                                primary_cta = "Navigate to Next Pickup"
                            else:
                                is_recv = next_dest_info and next_dest_info.get("next_destination_type") == "RECEIVER"
                                if is_recv:
                                    action_code = "START_DELIVERY_TO_RECEIVER"
                                    title = "Next Destination: Receiver Location"
                                    subtitle = f"Direct delivery authorized -> {parcel.receiver_name}, {parcel.receiver_address}"
                                    primary_cta = "Start Delivery to Receiver"
                                    confirmation_statement = (
                                        "I confirm that I am transporting the assigned parcel to the receiver."
                                    )
                                else:
                                    action_code = "START_DELIVERY_TO_BRANCH"
                                    title = "Next Destination: Origin Branch"
                                    subtitle = (
                                        f"Drop off at {origin_branch.branch_name if origin_branch else 'Origin Branch'} "
                                        f"({origin_branch.address if origin_branch else ''})"
                                    )
                                    primary_cta = "Start Delivery to Branch"
                                    confirmation_statement = (
                                        "I confirm that I am transporting the collected parcel to the assigned branch."
                                    )
                        elif wf_stage == "IN_TRANSIT_TO_BRANCH":
                            action_code = "CONFIRM_BRANCH_ARRIVAL"
                            title = "In Transit to Origin Branch"
                            subtitle = f"Follow live navigation to {origin_branch.branch_name if origin_branch else 'Origin Branch'}"
                            primary_cta = "I Have Reached the Branch"
                        elif wf_stage == "ARRIVED_AT_BRANCH":
                            action_code = "SCAN_BRANCH_HANDOVER_QR"
                            title = "Scan Parcel QR for Branch Handover"
                            subtitle = f"Scan QR at {origin_branch.branch_name if origin_branch else 'Origin Branch'} receiving desk"
                            primary_cta = "Hand Over Parcel to Branch"
                        else:
                            action_code = "DELIVER_TO_ORIGIN_BRANCH"
                            title = "Deliver Parcel to Origin Branch"
                            subtitle = f"Head to {origin_branch.branch_name if origin_branch else 'Origin Branch'} and initiate handover"
                            primary_cta = "Hand Over Parcel to Branch"
                        if next_dest_info and next_dest_info.get("latitude") is not None and next_dest_info.get("longitude") is not None:
                            nav_target = {
                                "label": next_dest_info.get("label") or (origin_branch.branch_name if origin_branch else "Origin Branch"),
                                "latitude": next_dest_info["latitude"],
                                "longitude": next_dest_info["longitude"],
                            }
                    elif st == ParcelStatus.OUT_FOR_DELIVERY:
                        # Scenario B Authorized Direct Delivery in progress
                        if wf_stage == "ARRIVED_AT_RECEIVER":
                            action_code = "VERIFY_RECEIVER_AND_DELIVER"
                            title = "Scan Parcel QR & Request Receiver Confirmation"
                            subtitle = f"Verify QR & send confirmation OTP/link to {parcel.receiver_name}"
                            primary_cta = "Request Receiver Confirmation"
                        elif wf_stage == "DELIVERY_VERIFICATION_PENDING":
                            action_code = "WAITING_RECEIVER_VERIFICATION"
                            title = "Waiting for QR, OTP and Signature"
                            subtitle = f"Receiver verification pending for {parcel.receiver_name}"
                        else:
                            action_code = "CONFIRM_RECEIVER_ARRIVAL"
                            title = "Out for Direct Delivery to Receiver"
                            subtitle = f"Navigate to {parcel.receiver_name} ({parcel.receiver_address}, {parcel.receiver_city})"
                            primary_cta = "I Have Reached the Receiver Location"
                        if parcel.dest_latitude is not None and parcel.dest_longitude is not None:
                            nav_target = {
                                "label": f"Receiver: {parcel.receiver_name}",
                                "latitude": parcel.dest_latitude,
                                "longitude": parcel.dest_longitude,
                            }
                elif active_assign.assignment_type == AssignmentType.LAST_MILE:
                    if st == ParcelStatus.AT_DESTINATION_BRANCH:
                        action_code = "COLLECT_AT_DESTINATION_BRANCH"
                        title = "Collect Parcel from Destination Branch"
                        subtitle = f"Scan parcel QR at {dest_branch.branch_name if dest_branch else 'Destination Branch'} to accept last-mile custody"
                        primary_cta = "Confirm Collection from Branch"
                        if dest_branch and dest_branch.latitude is not None and dest_branch.longitude is not None:
                            nav_target = {
                                "label": dest_branch.branch_name,
                                "latitude": dest_branch.latitude,
                                "longitude": dest_branch.longitude,
                            }
                    elif st == ParcelStatus.OUT_FOR_DELIVERY:
                        if wf_stage == "READY_FOR_TRANSPORT" and not active_assign.transport_started_at:
                            action_code = "START_DELIVERY_TO_RECEIVER"
                            title = "Next Destination: Receiver Location"
                            subtitle = f"Deliver to {parcel.receiver_name} ({parcel.receiver_address}, {parcel.receiver_city})"
                            primary_cta = "Start Delivery to Receiver"
                            confirmation_statement = (
                                "I confirm that I am transporting the assigned parcel to the receiver."
                            )
                        elif wf_stage == "ARRIVED_AT_RECEIVER":
                            action_code = "VERIFY_RECEIVER_AND_DELIVER"
                            title = "Scan Parcel QR & Request Receiver Confirmation"
                            subtitle = f"Delivering to {parcel.receiver_name}. Scan QR then send 6-digit OTP & confirmation portal link."
                            primary_cta = "Request Receiver Confirmation"
                        elif wf_stage == "DELIVERY_VERIFICATION_PENDING":
                            action_code = "WAITING_RECEIVER_VERIFICATION"
                            title = "Waiting for QR, OTP and Signature"
                            subtitle = f"Receiver OTP & signature verification pending for {parcel.receiver_name}"
                        else:
                            action_code = "CONFIRM_RECEIVER_ARRIVAL"
                            title = "Navigate & Complete Receiver Delivery"
                            subtitle = f"Deliver to {parcel.receiver_name} ({parcel.receiver_address}, {parcel.receiver_city})"
                            primary_cta = "I Have Reached the Receiver Location"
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
            "workflow_stage": wf_stage,
            "action_code": action_code,
            "title": title,
            "subtitle": subtitle,
            "primary_cta": primary_cta,
            "confirmation_statement": confirmation_statement,
            "navigation_target": nav_target,
            "next_destination": next_dest_info,
            "active_route": active_route_data,
            "multi_parcel_pickup": multi_pickup_info,
            "pickup_qr_verified": bool(active_assign and active_assign.pickup_qr_verified_at),
            "pickup_confirmed_at": active_assign.picked_up_at.isoformat() if (active_assign and active_assign.picked_up_at) else None,
            "transport_started_at": active_assign.transport_started_at.isoformat() if (active_assign and active_assign.transport_started_at) else None,
            "destination_arrived_at": active_assign.destination_arrived_at.isoformat() if (active_assign and active_assign.destination_arrived_at) else None,
            "parcel_info": {
                "tracking_number": parcel.tracking_number,
                "company_name": origin_branch.organization.name if (origin_branch and origin_branch.organization) else None,
                "origin_branch_name": origin_branch.branch_name if origin_branch else None,
                "origin_branch_code": origin_branch.branch_code if origin_branch else None,
                "dest_branch_name": dest_branch.branch_name if dest_branch else None,
                "sender_name": parcel.sender_name,
                "sender_address": parcel.sender_address,
                "sender_city": parcel.sender_city,
                "receiver_name": parcel.receiver_name,
                "receiver_address": parcel.receiver_address,
                "receiver_city": parcel.receiver_city,
                "parcel_type": parcel.parcel_category or "GENERAL",
                "service_type": parcel.service_type.value,
                "weight_kg": parcel.weight_kg,
                "priority": parcel.priority,
                "direct_delivery_authorized": bool(parcel.direct_delivery_authorized),
                "assigned_agent_name": format_employee_identity(active_assign.employee)["name"] if active_assign else None,
                "assigned_agent_employee_code": format_employee_identity(active_assign.employee)["employee_code"] if active_assign else None,
                "vehicle_number": active_assign.vehicle.vehicle_number if (active_assign and active_assign.vehicle) else None,
            },
            "active_assignment_id": active_assign.id if active_assign else None,
            "active_assignment_type": active_assign.assignment_type.value if active_assign else None,
            "assignment_accepted": bool(active_assign and getattr(active_assign, "accepted_at", None)),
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
                "company_name": m.organization.name if m.organization else None,
                "status": m.status.value,
                "origin_branch_name": m.origin_branch.branch_name if m.origin_branch else None,
                "origin_branch_code": m.origin_branch.branch_code if m.origin_branch else None,
                "origin_latitude": m.origin_branch.latitude if m.origin_branch else None,
                "origin_longitude": m.origin_branch.longitude if m.origin_branch else None,
                "dest_branch_name": m.dest_branch.branch_name if m.dest_branch else None,
                "dest_branch_code": m.dest_branch.branch_code if m.dest_branch else None,
                "dest_latitude": m.dest_branch.latitude if m.dest_branch else None,
                "dest_longitude": m.dest_branch.longitude if m.dest_branch else None,
                "vehicle_number": m.vehicle.vehicle_number if m.vehicle else None,
                "vehicle_type": m.vehicle.vehicle_type.value if m.vehicle and m.vehicle.vehicle_type else None,
                "driver_name": format_employee_identity(m.driver)["name"],
                "driver_employee_code": format_employee_identity(m.driver)["employee_code"],
                "driver_accepted_at": m.driver_accepted_at.isoformat() if getattr(m, "driver_accepted_at", None) else None,
                "loading_completed_at": m.loading_completed_at.isoformat() if m.loading_completed_at else None,
                "expected_parcel_count": m.expected_parcel_count,
                "loaded_verified_count": sum(1 for it in m.items if getattr(it, "loaded_verified", False)),
                "action": "DRIVE_LINEHAUL" if m.status.value == "IN_TRANSIT" else ("ACCEPT_MANIFEST" if not getattr(m, "driver_accepted_at", None) else "LOAD_AND_DEPART"),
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
    def accept_assignment(cls, db: Session, current_user: User, assignment_id: int) -> Dict[str, Any]:
        """Allow the assigned delivery agent to accept an assignment cleanly."""
        assign = _lock_row(
            db.query(DeliveryAssignment).filter(DeliveryAssignment.id == assignment_id), db
        ).first()
        if not assign:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
        if assign.employee_id != current_user.id and current_user.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned agent can accept this assignment")
        if assign.status not in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot accept assignment in '{assign.status.value}' status",
            )
        now = datetime.now(timezone.utc)
        assign.accepted_at = assign.accepted_at or now
        if assign.workflow_stage == "ASSIGNED":
            assign.workflow_stage = "ACCEPTED"
            assign.workflow_version = int(assign.workflow_version or 1) + 1
        parcel = assign.parcel
        emp_ident = format_employee_identity(current_user)
        if parcel and assign.assigned_by_id and assign.assigned_by_id != current_user.id:
            assigner = db.query(User).filter(User.id == assign.assigned_by_id).first()
            if assigner:
                NotificationService.send_in_app_to_user(
                    db,
                    assigner,
                    organization_id=cls._parcel_org_id(parcel),
                    branch_id=parcel.origin_branch_id,
                    parcel_id=parcel.id,
                    category="DISPATCH",
                    severity="INFO",
                    title=f"Assignment Accepted: {parcel.tracking_number}",
                    message_body=f"{emp_ident['display']} accepted the {assign.assignment_type.value.lower()} assignment.",
                    template_id="ASSIGNMENT_ACCEPTED",
                    action_url="/assignments",
                    dedup_key=f"asgn_acc:{assign.id}",
                )
        record_audit_log(
            db,
            action="ASSIGNMENT_ACCEPTED",
            resource_type="DELIVERY_ASSIGNMENT",
            resource_id=str(assign.id),
            actor=current_user,
            organization_id=cls._parcel_org_id(parcel) if parcel else current_user.organization_id,
            details={"parcel_id": assign.parcel_id, "agent": emp_ident["display"]},
        )
        db.commit()
        return {
            "assignment_id": assign.id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "workflow_stage": assign.workflow_stage,
            "accepted_at": assign.accepted_at.isoformat(),
        }

    @classmethod
    def decline_assignment(
        cls, db: Session, current_user: User, assignment_id: int, reason: str
    ) -> Dict[str, Any]:
        """Allow agent to decline before physical collection, returning parcel to manual queue without auto-assigning."""
        assign = _lock_row(
            db.query(DeliveryAssignment).filter(DeliveryAssignment.id == assignment_id), db
        ).first()
        if not assign:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
        if assign.employee_id != current_user.id and current_user.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned agent can decline this assignment")
        if assign.status not in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot decline assignment in '{assign.status.value}' status",
            )
        if assign.picked_up_at or assign.workflow_stage in {
            "PICKUP_VERIFIED",
            "READY_FOR_TRANSPORT",
            "IN_TRANSIT_TO_BRANCH",
            "ARRIVED_AT_BRANCH",
            "BRANCH_HANDOVER_PENDING",
            "OUT_FOR_DELIVERY",
        }:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot decline after physical parcel pickup; initiate handover recovery instead",
            )

        now = datetime.now(timezone.utc)
        clean_reason = (reason or "Unable to complete assignment").strip()
        assign.declined_at = now
        assign.decline_reason = clean_reason[:255]
        assign.status = AssignmentStatus.CANCELLED
        assign.workflow_stage = "DECLINED"
        assign.workflow_version = int(assign.workflow_version or 1) + 1

        if assign.vehicle_id:
            veh = db.query(Vehicle).filter(Vehicle.id == assign.vehicle_id).first()
            if veh and veh.status == VehicleStatus.ASSIGNED:
                veh.status = VehicleStatus.AVAILABLE

        pres = db.query(AgentPresence).filter(AgentPresence.user_id == assign.employee_id).first()
        if pres:
            pres.active_task_count = max(0, int(pres.active_task_count or 1) - 1)
            if pres.active_task_count == 0 and pres.is_online:
                pres.availability_state = "AVAILABLE"
                pres.is_available = True

        parcel = assign.parcel
        emp_ident = format_employee_identity(current_user)
        if parcel:
            if assign.assignment_type == AssignmentType.PICKUP and parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=parcel,
                    to_status=ParcelStatus.BOOKED,
                    remarks=f"Pickup assignment declined by {emp_ident['display']}: {clean_reason}. Returned to manual assignment queue.",
                    location_name=parcel.origin_branch.branch_name if parcel.origin_branch else parcel.sender_city,
                    branch_id=parcel.origin_branch_id,
                    source="AGENT_DECLINE",
                    commit=False,
                    allow_system_transition=True,
                )
            org_id = cls._parcel_org_id(parcel)
            for mgr in (
                db.query(User)
                .filter(
                    User.organization_id == org_id,
                    User.is_active == True,
                    User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
                )
                .all()
            ):
                if mgr.role == UserRole.BRANCH_MANAGER and mgr.branch_id and mgr.branch_id != parcel.origin_branch_id:
                    continue
                NotificationService.send_in_app_to_user(
                    db,
                    mgr,
                    organization_id=org_id,
                    branch_id=parcel.origin_branch_id,
                    parcel_id=parcel.id,
                    category="DISPATCH",
                    severity="WARNING",
                    title=f"Assignment Declined ({parcel.tracking_number})",
                    message_body=f"{emp_ident['display']} declined: {clean_reason}. Reassign manually from the queue.",
                    template_id="ASSIGNMENT_DECLINED_MANUAL",
                    action_url="/assignments",
                    dedup_key=f"asgn_dec:{assign.id}:{mgr.id}",
                )

        record_audit_log(
            db,
            action="ASSIGNMENT_DECLINED",
            resource_type="DELIVERY_ASSIGNMENT",
            resource_id=str(assign.id),
            actor=current_user,
            organization_id=cls._parcel_org_id(parcel) if parcel else current_user.organization_id,
            details={"reason": clean_reason, "returned_to_manual_queue": True},
        )
        db.commit()
        return {
            "assignment_id": assign.id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "status": "CANCELLED",
            "workflow_stage": "DECLINED",
            "returned_to_manual_queue": True,
        }

    @classmethod
    def get_operations_center(
        cls,
        db: Session,
        current_user: User,
        company_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
        search: Optional[str] = None,
    ) -> Dict[str, Any]:
        return build_operations_center_queues(
            db,
            current_user,
            company_id=company_id,
            branch_id=branch_id,
            district=district,
            city=city,
            search=search,
        )

    @classmethod
    def start_pickup_navigation(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Start pickup navigation from agent's current GPS to sender location."""
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        active_assign = cls._require_agent_active_assignment(
            db, current_user, parcel, assignment_types=(AssignmentType.PICKUP,), lock=True
        )
        if not active_assign:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Parcel has no active pickup assignment")
        if parcel.delivery_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Pickup navigation only valid before pickup collection (current: {parcel.delivery_status.value})",
            )

        now = datetime.now(timezone.utc)
        pres = db.query(AgentPresence).filter(AgentPresence.user_id == active_assign.employee_id).first()
        src_lat = (
            float(latitude)
            if latitude is not None
            else (float(pres.current_latitude) if pres and pres.current_latitude is not None else None)
        )
        src_lng = (
            float(longitude)
            if longitude is not None
            else (float(pres.current_longitude) if pres and pres.current_longitude is not None else None)
        )
        if (src_lat is None or src_lng is None) and parcel.origin_branch:
            src_lat = parcel.origin_branch.latitude
            src_lng = parcel.origin_branch.longitude

        dest_lat = parcel.origin_latitude if parcel.origin_latitude is not None else (
            parcel.origin_branch.latitude if parcel.origin_branch else src_lat
        )
        dest_lng = parcel.origin_longitude if parcel.origin_longitude is not None else (
            parcel.origin_branch.longitude if parcel.origin_branch else src_lng
        )

        active_assign.workflow_stage = "EN_ROUTE_TO_PICKUP"
        active_assign.pickup_nav_started_at = active_assign.pickup_nav_started_at or now
        active_assign.status = AssignmentStatus.IN_PROGRESS
        active_assign.workflow_version = int(active_assign.workflow_version or 1) + 1
        db.commit()

        # External road calculation outside DB lock
        alt_bundle = None
        route_warning = None
        if src_lat is not None and src_lng is not None and dest_lat is not None and dest_lng is not None:
            veh_type = active_assign.vehicle.vehicle_type if active_assign.vehicle else VehicleType.BIKE
            try:
                alt_bundle = compute_alternative_road_routes(
                    float(src_lat), float(src_lng), float(dest_lat), float(dest_lng), vehicle_type=veh_type, max_alternatives=3
                )
            except Exception as exc:
                route_warning = f"Route calculation delayed ({type(exc).__name__}); assignment preserved."

        route_obj = None
        if src_lat is not None and src_lng is not None and dest_lat is not None and dest_lng is not None:
            route_obj = create_stage_navigation_route(
                db,
                current_user,
                parcel=parcel,
                assignment=active_assign,
                origin_lat=float(src_lat),
                origin_lng=float(src_lng),
                dest_lat=float(dest_lat),
                dest_lng=float(dest_lng),
                dest_label=f"Sender: {parcel.sender_name}",
                dest_address=f"{parcel.sender_address}, {parcel.sender_city}",
                stop_type=RouteStopType.PICKUP,
                branch_id=parcel.origin_branch_id,
                alt_bundle=alt_bundle,
            )

        if parcel.customer_id:
            cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
            if cust_u:
                NotificationService.send_in_app_to_user(
                    db,
                    cust_u,
                    organization_id=cls._parcel_org_id(parcel),
                    branch_id=parcel.origin_branch_id,
                    parcel_id=parcel.id,
                    category="PARCEL_UPDATE",
                    severity="INFO",
                    title=f"Pickup Agent En Route: {parcel.tracking_number}",
                    message_body="Your pickup agent is on the way.",
                    template_id="CUSTOMER_AGENT_EN_ROUTE",
                    action_url=f"/tracking?number={parcel.tracking_number}",
                    dedup_key=f"pickup_nav:{active_assign.id}:{parcel.id}",
                )

        db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "workflow_stage": active_assign.workflow_stage,
            "route_warning": route_warning,
            "active_route": serialize_navigation_route(route_obj),
            "next_action": cls.get_parcel_next_action(db, current_user, parcel.tracking_number),
        }

    @classmethod
    def confirm_pickup_arrival(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        accuracy_m: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Confirm arrival at sender location. Proximity is supportive evidence only; never confirms collection."""
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        active_assign = cls._require_agent_active_assignment(
            db, current_user, parcel, assignment_types=(AssignmentType.PICKUP,), lock=True
        )
        if not active_assign:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Parcel has no active pickup assignment")
        if parcel.delivery_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot confirm sender arrival in '{parcel.delivery_status.value}' state",
            )

        now = datetime.now(timezone.utc)
        dist_m: Optional[float] = None
        if latitude is not None and longitude is not None and parcel.origin_latitude is not None and parcel.origin_longitude is not None:
            dist_m = round(
                haversine_km(float(latitude), float(longitude), float(parcel.origin_latitude), float(parcel.origin_longitude)) * 1000.0,
                1,
            )

        active_assign.workflow_stage = "ARRIVED_AT_PICKUP"
        active_assign.arrived_at_pickup_at = active_assign.arrived_at_pickup_at or now
        active_assign.pickup_arrival_lat = latitude
        active_assign.pickup_arrival_lng = longitude
        active_assign.status = AssignmentStatus.IN_PROGRESS
        active_assign.workflow_version = int(active_assign.workflow_version or 1) + 1

        if active_assign.active_route_id:
            stops = db.query(RouteStop).filter(
                RouteStop.route_id == active_assign.active_route_id,
                RouteStop.parcel_id == parcel.id,
            ).all()
            for st in stops:
                if st.status in {RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE}:
                    st.status = RouteStopStatus.ARRIVED
                    st.arrived_at = st.arrived_at or now

        if parcel.customer_id:
            cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
            if cust_u:
                NotificationService.send_in_app_to_user(
                    db,
                    cust_u,
                    organization_id=cls._parcel_org_id(parcel),
                    branch_id=parcel.origin_branch_id,
                    parcel_id=parcel.id,
                    category="PARCEL_UPDATE",
                    severity="INFO",
                    title=f"Agent Arrived at Pickup Location: {parcel.tracking_number}",
                    message_body="Your pickup agent has arrived at the pickup location. Please keep the parcel QR ready.",
                    template_id="CUSTOMER_AGENT_ARRIVED_PICKUP",
                    action_url=f"/tracking?number={parcel.tracking_number}",
                    dedup_key=f"pickup_arr:{active_assign.id}:{parcel.id}",
                )

        db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "workflow_stage": active_assign.workflow_stage,
            "arrived_at_pickup_at": active_assign.arrived_at_pickup_at.isoformat(),
            "gps_proximity_meters": dist_m,
            "accuracy_m": accuracy_m,
            "qr_scanning_enabled": True,
            "next_action": cls.get_parcel_next_action(db, current_user, parcel.tracking_number),
        }

    @classmethod
    def verify_pickup_qr(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        qr_payload: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Strictly validate parcel QR before enabling physical pickup confirmation."""
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        if parcel.delivery_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate or invalid pickup QR scan: parcel is already '{parcel.delivery_status.value}'",
            )
        active_assign = cls._require_agent_active_assignment(
            db, current_user, parcel, assignment_types=(AssignmentType.PICKUP,), lock=True
        )
        if not active_assign:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Active pickup assignment required")
        if parcel.current_custodian_id and parcel.current_custodian_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Parcel is already held by another custodian",
            )

        cls._verify_qr_for_parcel(qr_payload, parcel)
        now = datetime.now(timezone.utc)
        active_assign.pickup_qr_verified_at = active_assign.pickup_qr_verified_at or now
        active_assign.workflow_stage = "PICKUP_VERIFIED"
        active_assign.workflow_version = int(active_assign.workflow_version or 1) + 1
        db.commit()

        expected_dest = resolve_next_destination_spec(
            db, parcel, active_assign, origin_lat=latitude, origin_lng=longitude, compute_route=False
        )
        return {
            "verified": True,
            "tracking_number": parcel.tracking_number,
            "workflow_stage": active_assign.workflow_stage,
            "parcel_summary": {
                "tracking_number": parcel.tracking_number,
                "sender_name": parcel.sender_name,
                "parcel_type": parcel.parcel_category or "GENERAL",
                "pickup_location": f"{parcel.sender_address}, {parcel.sender_city}",
                "assigned_delivery_agent": active_assign.employee.full_name if active_assign.employee else current_user.full_name,
                "expected_next_destination": expected_dest.get("label"),
                "expected_next_destination_type": expected_dest.get("next_destination_type"),
            },
            "confirmation_statement": "I confirm that I have physically collected this parcel from the sender and accept responsibility for its transportation.",
            "next_action": cls.get_parcel_next_action(db, current_user, parcel.tracking_number),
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
        confirmed_acknowledgment: bool = True,
        pickup_otp_code: Optional[str] = None,
        verified_weight_kg: Optional[float] = None,
        condition_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Transactionally record physical pickup confirmation, custody scan, and PICKED_UP status,
        then resolve the next authorized destination & route outside DB lock.
        """
        if not confirmed_acknowledgment:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Explicit acknowledgment of physical collection is required",
            )

        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        parcel = _lock_row(db.query(Parcel).filter(Parcel.id == parcel.id), db).first()
        active_assign = cls._require_agent_active_assignment(
            db, current_user, parcel, assignment_types=(AssignmentType.PICKUP,), lock=True
        )

        if parcel.delivery_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate pickup confirmation rejected: parcel is already '{parcel.delivery_status.value}'",
            )

        # Require prior QR verification OR valid QR payload in this request (cannot skip QR!)
        raw_qr = (qr_payload or "").strip()
        if raw_qr:
            cls._verify_qr_for_parcel(raw_qr, parcel)
        elif not (active_assign and active_assign.pickup_qr_verified_at):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mandatory QR verification required before confirming pickup",
            )
        else:
            raw_qr = parcel.qr_code_data or parcel.tracking_number

        if pickup_otp_code or verified_weight_kg is not None or condition_notes:
            from app.services.pickup_otp_service import PickupOtpService

            if pickup_otp_code:
                PickupOtpService.verify_pickup_otp(
                    db,
                    parcel,
                    current_user,
                    pickup_otp_code,
                    verified_weight_kg=verified_weight_kg,
                    condition_notes=condition_notes,
                    commit=False,
                )
            else:
                if verified_weight_kg is not None:
                    parcel.pickup_verified_weight_kg = float(verified_weight_kg)
                if condition_notes:
                    parcel.pickup_condition_notes = condition_notes.strip()[:500]

        now = datetime.now(timezone.utc)
        scan_res = CustodyService.process_scan(
            db,
            current_user,
            CustodyScanRequest(
                tracking_number=parcel.tracking_number,
                qr_payload=raw_qr,
                scan_type=ScanType.PICKUP_VERIFICATION,
                branch_id=parcel.origin_branch_id,
                vehicle_id=active_assign.vehicle_id if active_assign else parcel.current_vehicle_id,
                scan_reference=f"PICKUP-{parcel.tracking_number}-{secrets.token_hex(4)}",
                latitude=latitude if latitude is not None else parcel.origin_latitude,
                longitude=longitude if longitude is not None else parcel.origin_longitude,
                notes=notes or "Your parcel has been collected successfully.",
                timestamp=now,
            ),
            commit=False,
        )

        parcel.current_custodian_id = active_assign.employee_id if active_assign else current_user.id
        if active_assign:
            active_assign.status = AssignmentStatus.IN_PROGRESS
            active_assign.pickup_qr_verified_at = active_assign.pickup_qr_verified_at or now
            active_assign.picked_up_at = now
            active_assign.pickup_confirmed_by_id = current_user.id
            active_assign.pickup_lat = latitude if latitude is not None else parcel.origin_latitude
            active_assign.pickup_lng = longitude if longitude is not None else parcel.origin_longitude
            active_assign.current_custody_scan_id = scan_res.id
            active_assign.workflow_stage = "READY_FOR_TRANSPORT"
            active_assign.workflow_version = int(active_assign.workflow_version or 1) + 1
            if active_assign.active_route_id:
                for st in db.query(RouteStop).filter(
                    RouteStop.route_id == active_assign.active_route_id,
                    RouteStop.parcel_id == parcel.id,
                    RouteStop.stop_type == RouteStopType.PICKUP,
                ).all():
                    st.status = RouteStopStatus.COMPLETED
                    st.completed_at = now
                    st.is_active = False

        req = db.query(PickupRequest).filter(PickupRequest.parcel_id == parcel.id).first()
        if req:
            req.status = "PICKED_UP"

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

        if parcel.customer_id:
            cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
            if cust_u:
                NotificationService.send_in_app_to_user(
                    db,
                    cust_u,
                    organization_id=cls._parcel_org_id(parcel),
                    branch_id=parcel.origin_branch_id,
                    parcel_id=parcel.id,
                    category="PARCEL_UPDATE",
                    severity="INFO",
                    title=f"Parcel Collected: {parcel.tracking_number}",
                    message_body="Your parcel has been collected successfully.",
                    template_id="CUSTOMER_PARCEL_PICKED_UP",
                    action_url=f"/tracking?number={parcel.tracking_number}",
                    dedup_key=f"picked_up:{parcel.id}:{scan_res.id}",
                )

        record_audit_log(
            db,
            action="PARCEL_PICKUP_CONFIRMED",
            resource_type="PARCEL",
            resource_id=parcel.tracking_number,
            actor=current_user,
            organization_id=cls._parcel_org_id(parcel),
            details={"assignment_id": active_assign.id if active_assign else None, "scan_id": scan_res.id},
        )
        # Commit transactional custody state BEFORE calling external OSRM routing
        db.commit()

        next_dest = resolve_next_destination_spec(
            db,
            parcel,
            active_assign,
            origin_lat=latitude if latitude is not None else parcel.origin_latitude,
            origin_lng=longitude if longitude is not None else parcel.origin_longitude,
            compute_route=True,
        )

        if active_assign:
            active_assign.next_destination_type = next_dest["next_destination_type"]
            active_assign.next_destination_branch_id = next_dest.get("branch_id")
            active_assign.next_destination_label = next_dest.get("label")
            active_assign.next_destination_address = next_dest.get("address")
            active_assign.next_destination_lat = next_dest.get("latitude")
            active_assign.next_destination_lng = next_dest.get("longitude")
            active_assign.next_destination_distance_km = next_dest.get("estimated_distance_km")
            active_assign.next_destination_duration_min = next_dest.get("estimated_duration_min")
            db.commit()

        origin_branch = parcel.origin_branch
        route_preview = (
            next_dest["route_preview"]["alternatives"][0]
            if next_dest.get("route_preview") and next_dest["route_preview"].get("alternatives")
            else None
        )
        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "workflow_stage": active_assign.workflow_stage if active_assign else "READY_FOR_TRANSPORT",
            "picked_up_at": now.isoformat(),
            "next_step": "DELIVER_TO_RECEIVER" if next_dest["next_destination_type"] == "RECEIVER" else "DELIVER_TO_ORIGIN_BRANCH",
            "next_destination": next_dest,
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
            "route_preview": route_preview,
        }

    @classmethod
    def authorize_direct_delivery(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        authorize: bool,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Manager/Admin gate to authorize or revoke direct Sender->Receiver bypass when company policy permits."""
        if current_user.role not in {UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Delivery agents cannot independently authorize bypassing the origin branch",
            )
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        org_id = cls._parcel_org_id(parcel)
        if authorize:
            pol = get_effective_dispatch_policy(db, org_id)
            if not pol or not bool(getattr(pol, "allow_direct_delivery", False)):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Direct delivery is disabled by company dispatch policy",
                )
        parcel.direct_delivery_authorized = bool(authorize)
        parcel.direct_delivery_reason = (reason or ("Authorized by operations manager" if authorize else "Mandatory branch routing")).strip()

        active_assign = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .order_by(DeliveryAssignment.id.desc())
            .first()
        )
        if active_assign and not active_assign.transport_started_at:
            spec = resolve_next_destination_spec(db, parcel, active_assign, compute_route=False)
            active_assign.next_destination_type = spec["next_destination_type"]
            active_assign.next_destination_branch_id = spec.get("branch_id")
            active_assign.next_destination_label = spec.get("label")
            active_assign.next_destination_address = spec.get("address")
            active_assign.next_destination_lat = spec.get("latitude")
            active_assign.next_destination_lng = spec.get("longitude")

        record_audit_log(
            db,
            action="PARCEL_DIRECT_DELIVERY_POLICY_UPDATED",
            resource_type="PARCEL",
            resource_id=parcel.tracking_number,
            actor=current_user,
            organization_id=org_id,
            details={"authorized": bool(authorize), "reason": parcel.direct_delivery_reason},
        )
        db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "direct_delivery_authorized": bool(parcel.direct_delivery_authorized),
            "direct_delivery_reason": parcel.direct_delivery_reason,
        }

    @classmethod
    def start_transportation(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        alternative_id: Optional[str] = None,
        confirmed_acknowledgment: bool = True,
        provider: str = "auto",
    ) -> Dict[str, Any]:
        """
        Separate explicit transportation confirmation after pickup or last-mile collection.
        Computes optimized route from current GPS -> authorized destination and launches Live Navigation.
        """
        if not confirmed_acknowledgment:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Transportation confirmation is required")

        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        active_assign = cls._require_agent_active_assignment(
            db,
            current_user,
            parcel,
            assignment_types=(AssignmentType.PICKUP, AssignmentType.LAST_MILE),
            lock=True,
        )
        if not active_assign:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Active assignment required to start transportation")

        if active_assign.assignment_type == AssignmentType.PICKUP and parcel.delivery_status != ParcelStatus.PICKED_UP:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot start transportation before physical pickup QR confirmation succeeds",
            )
        if active_assign.assignment_type == AssignmentType.LAST_MILE and parcel.delivery_status != ParcelStatus.OUT_FOR_DELIVERY:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Last-mile transportation requires branch handover completion (current: {parcel.delivery_status.value})",
            )

        now = datetime.now(timezone.utc)
        pres = db.query(AgentPresence).filter(AgentPresence.user_id == active_assign.employee_id).first()
        src_lat = (
            float(latitude)
            if latitude is not None
            else (
                float(pres.current_latitude)
                if pres and pres.current_latitude is not None
                else (
                    float(parcel.dest_branch.latitude)
                    if active_assign.assignment_type == AssignmentType.LAST_MILE and parcel.dest_branch and parcel.dest_branch.latitude
                    else parcel.origin_latitude
                )
            )
        )
        src_lng = (
            float(longitude)
            if longitude is not None
            else (
                float(pres.current_longitude)
                if pres and pres.current_longitude is not None
                else (
                    float(parcel.dest_branch.longitude)
                    if active_assign.assignment_type == AssignmentType.LAST_MILE and parcel.dest_branch and parcel.dest_branch.longitude
                    else parcel.origin_longitude
                )
            )
        )

        # Resolve authorized destination WITHOUT computing route inside lock
        spec = resolve_next_destination_spec(
            db,
            parcel,
            active_assign,
            origin_lat=src_lat,
            origin_lng=src_lng,
            compute_route=False,
        )
        dest_lat = spec.get("latitude")
        dest_lng = spec.get("longitude")
        if dest_lat is None or dest_lng is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Authorized destination coordinates unavailable")

        # Release row lock / commit state before external road routing call
        db.commit()

        alt_bundle = None
        route_warning = None
        if src_lat is not None and src_lng is not None:
            veh_type = active_assign.vehicle.vehicle_type if active_assign.vehicle else VehicleType.BIKE
            try:
                alt_bundle = compute_alternative_road_routes(
                    float(src_lat),
                    float(src_lng),
                    float(dest_lat),
                    float(dest_lng),
                    vehicle_type=veh_type,
                    provider=provider,
                    max_alternatives=3,
                )
            except Exception as exc:
                route_warning = f"Route calculation failed ({type(exc).__name__}); verified custody preserved with local route retry option."

        route_obj = create_stage_navigation_route(
            db,
            current_user,
            parcel=parcel,
            assignment=active_assign,
            origin_lat=float(src_lat if src_lat is not None else dest_lat),
            origin_lng=float(src_lng if src_lng is not None else dest_lng),
            dest_lat=float(dest_lat),
            dest_lng=float(dest_lng),
            dest_label=str(spec.get("label") or "Destination"),
            dest_address=spec.get("address"),
            stop_type=RouteStopType.DELIVERY,
            branch_id=int(spec.get("branch_id") or parcel.dest_branch_id or parcel.origin_branch_id),
            alt_bundle=alt_bundle,
            alternative_id=alternative_id,
        )

        org_id = cls._parcel_org_id(parcel)
        is_receiver_dest = spec["next_destination_type"] == "RECEIVER"

        active_assign.transport_started_at = active_assign.transport_started_at or now
        active_assign.next_destination_type = spec["next_destination_type"]
        active_assign.next_destination_branch_id = spec.get("branch_id")
        active_assign.next_destination_label = spec.get("label")
        active_assign.next_destination_address = spec.get("address")
        active_assign.next_destination_lat = float(dest_lat)
        active_assign.next_destination_lng = float(dest_lng)
        active_assign.next_destination_distance_km = float(route_obj.total_distance_km or 0.0)
        active_assign.next_destination_duration_min = float(route_obj.estimated_duration_min or 0.0)
        active_assign.workflow_version = int(active_assign.workflow_version or 1) + 1

        if is_receiver_dest:
            # Direct authorized delivery or last-mile receiver leg
            if parcel.delivery_status == ParcelStatus.PICKED_UP:
                CustodyService.process_scan(
                    db,
                    current_user,
                    CustodyScanRequest(
                        tracking_number=parcel.tracking_number,
                        qr_payload=parcel.qr_code_data or parcel.tracking_number,
                        scan_type=ScanType.OUT_FOR_DELIVERY,
                        branch_id=parcel.origin_branch_id,
                        vehicle_id=active_assign.vehicle_id,
                        scan_reference=f"DIRECT-OFD-{parcel.tracking_number}-{secrets.token_hex(4)}",
                        latitude=src_lat,
                        longitude=src_lng,
                        notes="Your parcel is on its way directly to the receiver.",
                        timestamp=now,
                    ),
                    commit=False,
                )
            active_assign.workflow_stage = "OUT_FOR_DELIVERY"
            if parcel.customer_id:
                cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
                if cust_u:
                    NotificationService.send_in_app_to_user(
                        db,
                        cust_u,
                        organization_id=org_id,
                        branch_id=parcel.dest_branch_id,
                        parcel_id=parcel.id,
                        category="PARCEL_UPDATE",
                        severity="INFO",
                        title=f"Out for Delivery: {parcel.tracking_number}",
                        message_body=(
                            "Your parcel is on its way directly to the receiver."
                            if active_assign.assignment_type == AssignmentType.PICKUP
                            else "Your parcel is out for delivery."
                        ),
                        template_id="CUSTOMER_TRANSPORT_TO_RECEIVER",
                        action_url=f"/tracking?number={parcel.tracking_number}",
                        dedup_key=f"transport_recv:{active_assign.id}:{parcel.id}",
                    )
        else:
            # Standard branch transport
            active_assign.workflow_stage = "IN_TRANSIT_TO_BRANCH"
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
            if journey:
                leg2 = (
                    db.query(ShipmentLeg)
                    .filter(ShipmentLeg.journey_id == journey.id, ShipmentLeg.leg_type == "SENDER_TO_ORIGIN_BRANCH")
                    .first()
                )
                if leg2:
                    leg2.assigned_agent_id = active_assign.employee_id
                    leg2.assigned_vehicle_id = active_assign.vehicle_id
                    leg2.status = "IN_PROGRESS"
                    leg2.started_at = leg2.started_at or now
                    journey.current_leg_sequence = leg2.sequence_order
            if parcel.customer_id:
                cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
                if cust_u:
                    NotificationService.send_in_app_to_user(
                        db,
                        cust_u,
                        organization_id=org_id,
                        branch_id=parcel.origin_branch_id,
                        parcel_id=parcel.id,
                        category="PARCEL_UPDATE",
                        severity="INFO",
                        title=f"Heading to Courier Branch: {parcel.tracking_number}",
                        message_body="Your parcel is on its way to the local courier branch.",
                        template_id="CUSTOMER_TRANSPORT_TO_BRANCH",
                        action_url=f"/tracking?number={parcel.tracking_number}",
                        dedup_key=f"transport_br:{active_assign.id}:{parcel.id}",
                    )
            branch_staff = (
                db.query(User)
                .filter(
                    User.organization_id == org_id,
                    User.is_active == True,  # noqa: E712
                    User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
                )
                .all()
            )
            for mgr in branch_staff:
                if mgr.role == UserRole.BRANCH_MANAGER and mgr.branch_id and mgr.branch_id != parcel.origin_branch_id:
                    continue
                if mgr.id == current_user.id:
                    continue
                NotificationService.send_in_app_to_user(
                    db,
                    mgr,
                    organization_id=org_id,
                    branch_id=parcel.origin_branch_id,
                    parcel_id=parcel.id,
                    category="INBOUND_DISPATCH",
                    severity="INFO",
                    title=f"Inbound Parcel En Route to Branch: {parcel.tracking_number}",
                    message_body=f"{current_user.full_name} started delivery of {parcel.tracking_number} to origin branch.",
                    template_id="BRANCH_INBOUND_ALERT",
                    action_url="/qr-scanner",
                    dedup_key=f"br_inbound:{active_assign.id}:u:{mgr.id}",
                )

        db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "workflow_stage": active_assign.workflow_stage,
            "transport_started_at": active_assign.transport_started_at.isoformat(),
            "next_destination": spec,
            "route_warning": route_warning,
            "active_route": serialize_navigation_route(route_obj),
            "next_action": cls.get_parcel_next_action(db, current_user, parcel.tracking_number),
        }

    @classmethod
    def confirm_branch_arrival(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Agent confirms physical arrival at Origin Branch counter without transferring branch custody yet."""
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        active_assign = cls._require_agent_active_assignment(
            db, current_user, parcel, assignment_types=(AssignmentType.PICKUP,), lock=True
        )
        if parcel.delivery_status != ParcelStatus.PICKED_UP:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Branch arrival confirmation requires PICKED_UP parcel (current: {parcel.delivery_status.value})",
            )
        now = datetime.now(timezone.utc)
        if active_assign:
            active_assign.destination_arrived_at = active_assign.destination_arrived_at or now
            active_assign.destination_arrival_lat = latitude
            active_assign.destination_arrival_lng = longitude
            active_assign.workflow_stage = "ARRIVED_AT_BRANCH"
            active_assign.workflow_version = int(active_assign.workflow_version or 1) + 1
            if active_assign.active_route_id:
                for st in db.query(RouteStop).filter(RouteStop.route_id == active_assign.active_route_id).all():
                    if st.status in {RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE}:
                        st.status = RouteStopStatus.ARRIVED
                        st.arrived_at = now

        org_id = cls._parcel_org_id(parcel)
        for mgr in db.query(User).filter(
            User.organization_id == org_id,
            User.is_active == True,  # noqa: E712
            User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
        ).all():
            if mgr.role == UserRole.BRANCH_MANAGER and mgr.branch_id and mgr.branch_id != parcel.origin_branch_id:
                continue
            if mgr.id == current_user.id:
                continue
            NotificationService.send_in_app_to_user(
                db,
                mgr,
                organization_id=org_id,
                branch_id=parcel.origin_branch_id,
                parcel_id=parcel.id,
                category="HANDOVER",
                severity="INFO",
                title=f"Agent Arrived at Origin Branch: {parcel.tracking_number}",
                message_body=f"{current_user.full_name} has reached {parcel.origin_branch.branch_name if parcel.origin_branch else 'Origin Branch'} for parcel handover.",
                template_id="BRANCH_AGENT_ARRIVED",
                action_url="/qr-scanner",
                dedup_key=f"br_arr:{parcel.id}:{mgr.id}",
            )

        db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "workflow_stage": "ARRIVED_AT_BRANCH",
            "destination_arrived_at": now.isoformat(),
            "next_action": cls.get_parcel_next_action(db, current_user, parcel.tracking_number),
        }

    @classmethod
    def confirm_receiver_arrival(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Agent confirms arrival at receiver location (cannot mark delivered without QR + OTP + signature)."""
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        active_assign = cls._require_agent_active_assignment(
            db, current_user, parcel, assignment_types=(AssignmentType.PICKUP, AssignmentType.LAST_MILE), lock=True
        )
        if parcel.delivery_status != ParcelStatus.OUT_FOR_DELIVERY:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Receiver arrival requires OUT_FOR_DELIVERY status (current: {parcel.delivery_status.value})",
            )
        now = datetime.now(timezone.utc)
        if active_assign:
            active_assign.destination_arrived_at = active_assign.destination_arrived_at or now
            active_assign.destination_arrival_lat = latitude
            active_assign.destination_arrival_lng = longitude
            active_assign.workflow_stage = "ARRIVED_AT_RECEIVER"
            active_assign.workflow_version = int(active_assign.workflow_version or 1) + 1
            if active_assign.active_route_id:
                for st in db.query(RouteStop).filter(RouteStop.route_id == active_assign.active_route_id).all():
                    if st.status in {RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE}:
                        st.status = RouteStopStatus.ARRIVED
                        st.arrived_at = now

        if parcel.customer_id:
            cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
            if cust_u:
                NotificationService.send_in_app_to_user(
                    db,
                    cust_u,
                    organization_id=cls._parcel_org_id(parcel),
                    branch_id=parcel.dest_branch_id,
                    parcel_id=parcel.id,
                    category="PARCEL_UPDATE",
                    severity="INFO",
                    title=f"Agent Reached Receiver Location: {parcel.tracking_number}",
                    message_body="Your parcel has arrived and is awaiting secure delivery confirmation.",
                    template_id="CUSTOMER_ARRIVED_AT_RECEIVER",
                    action_url=f"/tracking?number={parcel.tracking_number}",
                    dedup_key=f"recv_arr:{parcel.id}",
                )

        db.commit()
        return {
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
            "workflow_stage": "ARRIVED_AT_RECEIVER",
            "destination_arrived_at": now.isoformat(),
            "next_action": cls.get_parcel_next_action(db, current_user, parcel.tracking_number),
        }

    @classmethod
    def verify_delivery_qr(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        qr_payload: str,
    ) -> Dict[str, Any]:
        """Validate parcel QR at receiver doorstep prior to issuing/confirming receiver OTP portal."""
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        if parcel.delivery_status != ParcelStatus.OUT_FOR_DELIVERY:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Delivery QR scan requires OUT_FOR_DELIVERY parcel (current: {parcel.delivery_status.value})",
            )
        cls._require_agent_active_assignment(
            db, current_user, parcel, assignment_types=(AssignmentType.PICKUP, AssignmentType.LAST_MILE), lock=False
        )
        cls._verify_qr_for_parcel(qr_payload, parcel)
        return {
            "verified": True,
            "tracking_number": parcel.tracking_number,
            "parcel_status": parcel.delivery_status.value,
        }

    @classmethod
    def optimize_my_pickups(
        cls,
        db: Session,
        current_user: User,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        objective: str = "FASTEST",
    ) -> Dict[str, Any]:
        return optimize_agent_pickup_sequence(
            db, current_user, latitude=latitude, longitude=longitude, objective=objective
        )

    @classmethod
    def report_parcel_exception(
        cls,
        db: Session,
        current_user: User,
        tracking_number: str,
        exception_type: str,
        description: str,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> Dict[str, Any]:
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        return record_lifecycle_exception(
            db,
            current_user,
            parcel,
            exception_type=exception_type,
            description=description,
            latitude=latitude,
            longitude=longitude,
        )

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
        qr_payload: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        notes: Optional[str] = None,
    ) -> CustodyHandover:
        """
        Initiates a two-party physical parcel handover request. Custody DOES NOT transfer
        until a second authorized user confirms receipt with a QR scan.
        """
        parcel = cls._get_scoped_parcel(db, current_user, tracking_number)
        org_id = cls._parcel_org_id(parcel)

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

        if qr_payload and qr_payload.strip():
            cls._verify_qr_for_parcel(qr_payload, parcel)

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
            qr_verified=bool(qr_payload and qr_payload.strip()),
            latitude=latitude,
            longitude=longitude,
            notes=notes,
        )
        db.add(ho)
        db.flush()

        active_assign = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .order_by(DeliveryAssignment.id.desc())
            .first()
        )
        if active_assign and ht == "PICKUP_TO_ORIGIN_BRANCH":
            active_assign.workflow_stage = "BRANCH_HANDOVER_PENDING"
            active_assign.handover_verification_id = ho.id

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

        if (
            ho.handover_type == "PICKUP_TO_ORIGIN_BRANCH"
            and current_user.role == UserRole.BRANCH_MANAGER
            and current_user.branch_id
            and ho.branch_id
            and current_user.branch_id != ho.branch_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Parcel belongs to a different receiving branch",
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
                notes=notes or (
                    "Parcel collected for last-mile delivery."
                    if ho.handover_type == "BRANCH_TO_LAST_MILE_AGENT"
                    else "Your parcel has arrived at the courier branch."
                ),
                timestamp=now,
            ),
            commit=False,
        )

        ho.status = "CONFIRMED"
        ho.received_by_id = current_user.id
        ho.qr_verified = True
        ho.scan_id = scan_res.id
        ho.confirmed_at = now
        if notes:
            ho.notes = notes.strip()

        if ho.handover_type == "PICKUP_TO_ORIGIN_BRANCH":
            parcel.origin_received_by_id = current_user.id
            parcel.origin_received_at = now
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
                assign.workflow_stage = "RECEIVED_AT_BRANCH"
                assign.handover_verification_id = ho.id
                assign.current_custody_scan_id = scan_res.id
                assign.completed_at = now
                if assign.active_route_id:
                    r_obj = db.query(DeliveryRoute).filter(DeliveryRoute.id == assign.active_route_id).first()
                    if r_obj:
                        r_obj.status = RouteStatus.COMPLETED
                        r_obj.is_active_dispatch = False
                        r_obj.completed_at = now
                        r_obj.remaining_distance_km = 0.0
                        r_obj.remaining_duration_min = 0.0
                        for st in r_obj.stops:
                            if st.status in {RouteStopStatus.PENDING, RouteStopStatus.EN_ROUTE, RouteStopStatus.ARRIVED}:
                                st.status = RouteStopStatus.COMPLETED
                                st.completed_at = now
                                st.is_active = False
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
            if parcel.customer_id:
                cust_u = db.query(User).filter(User.id == parcel.customer_id).first()
                if cust_u:
                    NotificationService.send_in_app_to_user(
                        db,
                        cust_u,
                        organization_id=ho.organization_id,
                        branch_id=ho.branch_id,
                        parcel_id=parcel.id,
                        category="PARCEL_UPDATE",
                        severity="INFO",
                        title=f"Arrived at Origin Branch: {parcel.tracking_number}",
                        message_body="Your parcel has arrived at the courier branch.",
                        template_id="CUSTOMER_ARRIVED_AT_BRANCH",
                        action_url=f"/tracking?number={parcel.tracking_number}",
                        dedup_key=f"cust_arr_branch:{parcel.id}:{ho.id}",
                    )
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
                lm_assign.workflow_stage = "READY_FOR_TRANSPORT"
                lm_assign.handover_verification_id = ho.id
                lm_assign.current_custody_scan_id = scan_res.id
                lm_assign.next_destination_type = "RECEIVER"
                lm_assign.next_destination_label = f"Receiver: {parcel.receiver_name}"
                lm_assign.next_destination_address = parcel.receiver_address
                lm_assign.next_destination_lat = parcel.dest_latitude
                lm_assign.next_destination_lng = parcel.dest_longitude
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
            commit=False,
        )
        now = datetime.now(timezone.utc)
        parcel.sorted_by_id = current_user.id
        parcel.sorted_at = now
        db.commit()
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
