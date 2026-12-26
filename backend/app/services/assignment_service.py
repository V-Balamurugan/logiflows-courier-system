from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.models.assignment import DeliveryAssignment
from app.models.parcel import Parcel
from app.models.linehaul import LinehaulManifestItem
from app.models.route import RouteStop
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.enums import AssignmentStatus, AssignmentType, ParcelStatus, VehicleStatus, UserRole
from app.schemas.assignment import AssignmentCreate, AssignmentStatusUpdate, AssignmentResponse
from app.services.audit_service import record_audit_log
from app.services.state_machine import ShipmentStateMachine


def _lock_row(query, db: Session):
    """Apply SELECT FOR UPDATE row lock on databases supporting it (PostgreSQL)."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        return query.with_for_update()
    return query


class AssignmentService:
    MAX_AGENT_CONCURRENT_ASSIGNMENTS = 10

    @staticmethod
    def recommend_assignment_type(parcel: Parcel) -> AssignmentType:
        if parcel.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_FAILED, ParcelStatus.PICKUP_SCHEDULED}:
            return AssignmentType.PICKUP
        if parcel.delivery_status in {ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.AT_ORIGIN_HUB, ParcelStatus.SORTED}:
            if parcel.origin_branch_id and parcel.dest_branch_id and parcel.origin_branch_id != parcel.dest_branch_id:
                return AssignmentType.TRANSFER
            return AssignmentType.LAST_MILE
        return AssignmentType.LAST_MILE

    @staticmethod
    def _sync_manual_with_gpfd_and_presence(
        db: Session,
        parcel: Parcel,
        assignment: DeliveryAssignment,
        employee: User,
        actor: Optional[User],
        now: datetime,
    ) -> None:
        """
        Synchronizes manual parcel assignment with any parallel GPFD DispatchRequest/offers
        and updates agent availability/workload counters cleanly inside the same transaction.
        """
        from app.models.auto_dispatch import AgentDispatchStatistics, DispatchJob, DispatchOffer, DispatchRequest
        from app.models.dispatch_network import AgentPresence
        from app.services.gpfd.dispatch_service import DispatchService
        from app.services.gpfd.presence_service import AgentPresenceService

        if assignment.assignment_source == "MANUAL_ASSIGNMENT":
            active_req = _lock_row(
                db.query(DispatchRequest).filter(
                    DispatchRequest.parcel_id == parcel.id,
                    DispatchRequest.dispatch_status.in_(
                        [
                            "PENDING",
                            "SCHEDULED",
                            "SEARCHING",
                            "OFFERING",
                            "COLLECTING_RESPONSES",
                            "FINALIZING",
                            "RETRY_PENDING",
                            "MANUAL_ASSIGNMENT_REQUIRED",
                        ]
                    ),
                ),
                db,
            ).first()
            if active_req:
                open_offers = (
                    db.query(DispatchOffer)
                    .filter(
                        DispatchOffer.dispatch_request_id == active_req.id,
                        DispatchOffer.offer_status.in_(["PENDING", "ACCEPTED_PENDING_CONFIRMATION"]),
                    )
                    .all()
                )
                actor_name = actor.full_name if actor else "Dispatcher"
                for off in open_offers:
                    off.offer_status = "REVOKED"
                    off.closure_reason = f"Assigned manually via Dispatch Console by {actor_name}"
                    DispatchService._emit_outbox(
                        db,
                        organization_id=active_req.organization_id,
                        target_user_id=off.agent_user_id,
                        dispatch_request_id=active_req.id,
                        offer_id=off.id,
                        event_type="dispatch.offer.revoked",
                        payload={
                            "offer_id": off.id,
                            "dispatch_request_id": active_req.id,
                            "reason": off.closure_reason,
                        },
                    )
                for q_job in (
                    db.query(DispatchJob)
                    .filter(DispatchJob.dispatch_request_id == active_req.id, DispatchJob.status == "QUEUED")
                    .all()
                ):
                    q_job.status = "CANCELLED"

                active_req.dispatch_status = "ASSIGNED"
                active_req.winning_agent_id = employee.id
                active_req.confirmed_assignment_id = assignment.id
                active_req.finalized_at = now
                active_req.decision_summary = f"Manual assignment ({assignment.assignment_type.value}) by {actor_name}"
                active_req.version_number = int(active_req.version_number or 1) + 1
                record_audit_log(
                    db,
                    action="DISPATCH_MANUAL_ASSIGNED",
                    resource_type="DISPATCH_REQUEST",
                    resource_id=str(active_req.id),
                    actor=actor,
                    organization_id=active_req.organization_id,
                    details={
                        "parcel_id": parcel.id,
                        "assignment_id": assignment.id,
                        "agent_id": employee.id,
                        "assignment_type": assignment.assignment_type.value,
                    },
                )
                DispatchService._emit_outbox(
                    db,
                    organization_id=active_req.organization_id,
                    target_user_id=employee.id,
                    dispatch_request_id=active_req.id,
                    event_type="dispatch.assignment.confirmed",
                    payload={
                        "dispatch_request_id": active_req.id,
                        "assignment_id": assignment.id,
                        "tracking_number": parcel.tracking_number,
                        "sender_address": parcel.sender_address,
                        "sender_phone": parcel.sender_phone,
                        "message": "Manual pickup assignment confirmed.",
                    },
                )

            pres = db.query(AgentPresence).filter(AgentPresence.user_id == employee.id).first()
            stats = db.query(AgentDispatchStatistics).filter(AgentDispatchStatistics.agent_user_id == employee.id).first()
            if pres:
                if stats:
                    AgentPresenceService._accrue_waiting_time(db, pres, stats, now)
                pres.availability_state = "ON_TRIP"
                pres.is_available = False
                pres.available_since_at = None
                pres.active_task_count = int(pres.active_task_count or 0) + 1
            if stats:
                stats.current_workload = int(stats.current_workload or 0) + 1
            employee.availability_status = "ON_TRIP"

    @staticmethod
    def _release_agent_presence_if_idle(db: Session, employee_id: int) -> None:
        from app.models.auto_dispatch import AgentDispatchStatistics
        from app.models.dispatch_network import AgentPresence

        remaining = (
            db.query(DeliveryAssignment.id)
            .filter(
                DeliveryAssignment.employee_id == employee_id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .count()
        )
        pres = db.query(AgentPresence).filter(AgentPresence.user_id == employee_id).first()
        stats = db.query(AgentDispatchStatistics).filter(AgentDispatchStatistics.agent_user_id == employee_id).first()
        emp = db.query(User).filter(User.id == employee_id).first()
        now = datetime.now(timezone.utc)
        if pres:
            pres.active_task_count = remaining
            if remaining == 0 and pres.is_online and pres.availability_state == "ON_TRIP":
                pres.availability_state = "AVAILABLE"
                pres.is_available = True
                pres.available_since_at = now
                if emp:
                    emp.availability_status = "AVAILABLE"
        elif emp and remaining == 0 and emp.availability_status == "ON_TRIP":
            emp.availability_status = "AVAILABLE"
        if stats:
            stats.current_workload = remaining

    @staticmethod
    def assign_parcel_internal(
        db: Session,
        actor: Optional[User],
        parcel_id: int,
        employee_id: int,
        vehicle_id: Optional[int] = None,
        assignment_type: AssignmentType = AssignmentType.LAST_MILE,
        assignment_source: str = "MANUAL_ASSIGNMENT",
        dispatch_request_id: Optional[int] = None,
        notes: Optional[str] = None,
        bypass_actor_check: bool = False,
        allow_cross_branch: bool = False,
        allow_cross_company: bool = False,
        max_concurrent_workload: Optional[int] = None,
        scoped_org_id: Optional[int] = None,
        defer_status_transition: bool = False,
        commit: bool = True,
    ) -> DeliveryAssignment:
        """
        Shared transactional assignment core used by both human dispatchers (MANUAL_ASSIGNMENT)
        and the GPFD auto-dispatch finalization worker (AUTO_DISPATCH).
        Applies consistent lock ordering: Parcel -> Employee -> Vehicle.
        """
        # 1. Human Actor Role Authorization
        if not bypass_actor_check:
            if actor is None or actor.role in [UserRole.DELIVERY_AGENT, UserRole.CUSTOMER]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Forbidden: Delivery agents and customers cannot create assignments",
                )

        # 2. Lock and Lookup Parcel + Tenant Check
        parcel = _lock_row(db.query(Parcel).filter(Parcel.id == parcel_id), db).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found")

        if parcel.delivery_status in {ParcelStatus.CANCELLED, ParcelStatus.DELIVERED}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot assign parcel in '{parcel.delivery_status.value}' state",
            )

        if not bypass_actor_check and actor is not None:
            effective_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
            if effective_org is not None:
                origin_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
                dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
                if origin_org != effective_org and dest_org != effective_org:
                    raise HTTPException(status_code=404, detail="Parcel not found")

            # 3. Branch Manager Boundary Check
            if actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
                if actor.branch_id not in [parcel.origin_branch_id, parcel.dest_branch_id]:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Branch manager can only assign parcels originating from or destined to their branch",
                    )

        # Helpful validation if caller picks LAST_MILE on a parcel still awaiting initial sender pickup
        if (
            parcel.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_FAILED}
            and assignment_type == AssignmentType.LAST_MILE
            and parcel.origin_branch_id != parcel.dest_branch_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Parcel is still awaiting sender pickup. Select PICKUP for doorstep collection first.",
            )

        # 4. Active Assignment, Linehaul Manifest, and RouteStop Conflict Checks
        active_existing = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.parcel_id == parcel_id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .first()
        )
        if active_existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel is already actively assigned (Assignment #{active_existing.id})",
            )

        active_manifest_item = (
            db.query(LinehaulManifestItem)
            .filter(
                LinehaulManifestItem.parcel_id == parcel_id,
                LinehaulManifestItem.is_active == True,
            )
            .first()
        )
        if active_manifest_item:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel is currently locked on active Linehaul Manifest #{active_manifest_item.manifest_id}",
            )

        active_route_stop = (
            db.query(RouteStop)
            .filter(
                RouteStop.parcel_id == parcel_id,
                RouteStop.is_active == True,
            )
            .first()
        )
        if active_route_stop:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Parcel is already scheduled on active Delivery Route #{active_route_stop.route_id}",
            )

        # 5. Lock and Validate Employee + Org/Branch + Concurrent Workload
        employee = _lock_row(
            db.query(User).filter(User.id == employee_id, User.is_active == True), db
        ).first()
        if not employee or employee.role not in [UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER]:
            raise HTTPException(status_code=400, detail="Invalid delivery employee")

        from app.services.workforce_support_service import (
            is_employee_on_approved_leave,
            is_vehicle_under_maintenance,
        )

        if is_employee_on_approved_leave(db, employee.id) and not (notes and "OVERRIDE:" in notes.upper()):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Employee {employee.full_name} is currently on approved leave and ineligible for assignment.",
            )

        parcel_org_id = parcel.booking_organization_id or (
            parcel.origin_branch.organization_id if parcel.origin_branch else None
        )
        if not allow_cross_company and parcel_org_id and employee.organization_id != parcel_org_id:
            if not bypass_actor_check and actor is not None and actor.role != UserRole.SUPER_ADMIN:
                raise HTTPException(status_code=404, detail="Delivery employee not found")
            if bypass_actor_check:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Employee does not belong to parcel operating organization",
                )

        if not bypass_actor_check and actor is not None:
            effective_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
            if effective_org is not None and employee.organization_id != effective_org:
                raise HTTPException(status_code=404, detail="Delivery employee not found")
            if actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
                if employee.branch_id != actor.branch_id:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Branch manager can only assign employees belonging to their branch",
                    )
        elif not allow_cross_branch and not allow_cross_company and parcel.origin_branch_id and assignment_type == AssignmentType.PICKUP:
            if employee.branch_id != parcel.origin_branch_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Employee does not belong to parcel origin branch",
                )

        effective_cap = max_concurrent_workload or AssignmentService.MAX_AGENT_CONCURRENT_ASSIGNMENTS
        active_emp_count = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.employee_id == employee.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .count()
        )
        if active_emp_count >= effective_cap:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Agent {employee.full_name} has reached maximum concurrent workload capacity ({active_emp_count}/{effective_cap})",
            )

        # 6. Lock and Validate Vehicle, Double-Booking, and Capacity
        vehicle = None
        if vehicle_id:
            vehicle = _lock_row(
                db.query(Vehicle).filter(Vehicle.id == vehicle_id, Vehicle.is_active == True), db
            ).first()
            if not vehicle:
                raise HTTPException(status_code=400, detail="Vehicle not found or inactive")
            if not bypass_actor_check and actor is not None:
                effective_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
                if effective_org is not None and vehicle.organization_id != effective_org:
                    raise HTTPException(status_code=404, detail="Vehicle not found")
            elif not allow_cross_company and parcel_org_id and vehicle.organization_id != parcel_org_id:
                raise HTTPException(status_code=403, detail="Vehicle does not belong to parcel organization")

            if vehicle.status != VehicleStatus.AVAILABLE or is_vehicle_under_maintenance(db, vehicle.id):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vehicle {vehicle.vehicle_number} is unavailable or under maintenance (Status: {vehicle.status.value})",
                )

            active_veh_assign = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.vehicle_id == vehicle.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .first()
            )
            if active_veh_assign:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vehicle {vehicle.vehicle_number} is already actively assigned (Assignment #{active_veh_assign.id})",
                )

            d_parcel_weight = Decimal(str(parcel.weight_kg))
            d_veh_capacity = Decimal(str(vehicle.max_weight_kg))
            if d_parcel_weight > d_veh_capacity:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Vehicle capacity exceeded: required parcel weight {parcel.weight_kg:.2f} kg exceeds vehicle maximum capacity {vehicle.max_weight_kg:.2f} kg",
                )

            if vehicle.max_volume_cbm:
                parcel_volume_cbm = (
                    Decimal(str(parcel.length_cm)) * Decimal(str(parcel.width_cm)) * Decimal(str(parcel.height_cm))
                ) / Decimal("1000000.0")
                if parcel_volume_cbm > Decimal(str(vehicle.max_volume_cbm)):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Vehicle volumetric capacity exceeded: required volume {float(parcel_volume_cbm):.3f} cbm exceeds vehicle maximum capacity {vehicle.max_volume_cbm:.3f} cbm",
                    )

        # 7. Atomic Assignment Creation & State Synchronization
        now = datetime.now(timezone.utc)
        assignment = DeliveryAssignment(
            parcel_id=parcel.id,
            employee_id=employee.id,
            vehicle_id=vehicle.id if vehicle else None,
            assignment_type=assignment_type,
            assignment_source=assignment_source,
            dispatch_request_id=dispatch_request_id,
            status=AssignmentStatus.ASSIGNED,
            workflow_stage="ASSIGNED",
            workflow_version=1,
            assigned_by_id=actor.id if actor else None,
            notes=notes,
            assigned_at=now,
        )
        db.add(assignment)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Parcel already has an active assignment (enforced by unique active assignment constraint).",
            )

        if vehicle:
            vehicle.status = VehicleStatus.ASSIGNED

        new_status = (
            ParcelStatus.OUT_FOR_DELIVERY
            if assignment_type == AssignmentType.LAST_MILE
            else ParcelStatus.PICKUP_SCHEDULED
        )
        if assignment_type == AssignmentType.TRANSFER:
            new_status = ParcelStatus.IN_TRANSIT

        # Direct intra-branch same-branch BOOKED->LAST_MILE convenience only if explicitly booked locally
        if (
            parcel.delivery_status == ParcelStatus.BOOKED
            and assignment_type == AssignmentType.LAST_MILE
            and parcel.origin_branch_id == parcel.dest_branch_id
        ):
            ShipmentStateMachine.transition(
                db=db,
                current_user=actor,
                parcel=parcel,
                to_status=ParcelStatus.AT_ORIGIN_BRANCH,
                remarks="Checked in at local branch for immediate direct delivery dispatch",
                location_name=parcel.origin_branch.branch_name if parcel.origin_branch else "Origin Branch",
                branch_id=parcel.origin_branch_id,
                source=assignment_source if bypass_actor_check else "ASSIGNMENT",
                commit=False,
                allow_system_transition=bypass_actor_check,
            )

        if not defer_status_transition and parcel.delivery_status != new_status:
            ShipmentStateMachine.transition(
                db=db,
                current_user=actor,
                parcel=parcel,
                to_status=new_status,
                remarks=f"Assigned ({assignment_source}) for {assignment_type.value}. Delivery agent: {employee.full_name} ({employee.phone or 'N/A'})",
                location_name=f"Assigned to {employee.full_name}",
                branch_id=employee.branch_id,
                source=assignment_source if bypass_actor_check else "ASSIGNMENT",
                commit=False,
                allow_system_transition=bypass_actor_check,
            )

        AssignmentService._sync_manual_with_gpfd_and_presence(
            db=db, parcel=parcel, assignment=assignment, employee=employee, actor=actor, now=now
        )

        # Notify assigned agent and sender cleanly (deduplicated per assignment + recipient)
        try:
            from app.services.notification_service import NotificationService

            NotificationService.send_in_app_to_user(
                db,
                employee,
                organization_id=parcel.booking_organization_id or employee.organization_id,
                branch_id=parcel.origin_branch_id if assignment_type == AssignmentType.PICKUP else parcel.dest_branch_id,
                parcel_id=parcel.id,
                category="DISPATCH_ASSIGNMENT",
                severity="INFO",
                title=f"New {assignment_type.value} Task: {parcel.tracking_number}",
                message_body=f"Assigned parcel {parcel.tracking_number} ({parcel.sender_city} -> {parcel.receiver_city}). Open Driver Desk to start navigation.",
                template_id="AGENT_TASK_ASSIGNED",
                action_url="/driver",
                dedup_key=f"assign:{assignment.id}:agent:{employee.id}",
            )
            if assignment_type == AssignmentType.PICKUP and parcel.customer_id:
                cust_user = db.query(User).filter(User.id == parcel.customer_id).first()
                if cust_user:
                    NotificationService.send_in_app_to_user(
                        db,
                        cust_user,
                        organization_id=parcel.booking_organization_id or employee.organization_id,
                        branch_id=parcel.origin_branch_id,
                        parcel_id=parcel.id,
                        category="PARCEL_UPDATE",
                        severity="INFO",
                        title=f"Pickup Agent Assigned: {parcel.tracking_number}",
                        message_body="Your pickup agent has been assigned.",
                        template_id="CUSTOMER_AGENT_ASSIGNED",
                        action_url=f"/tracking?number={parcel.tracking_number}",
                        dedup_key=f"assign:{assignment.id}:cust:{cust_user.id}",
                    )
        except Exception:
            pass

        if commit:
            db.commit()
            db.refresh(assignment)
            if assignment_source == "MANUAL_ASSIGNMENT":
                from app.services.gpfd.dispatch_service import DispatchService
                DispatchService.publish_pending_outbox(db)
        else:
            db.flush()
        return assignment

    @staticmethod
    def create_assignment(
        db: Session, current_user: User, data: AssignmentCreate, scoped_org_id: Optional[int] = None
    ) -> DeliveryAssignment:
        return AssignmentService.assign_parcel_internal(
            db=db,
            actor=current_user,
            parcel_id=data.parcel_id,
            employee_id=data.employee_id,
            vehicle_id=data.vehicle_id,
            assignment_type=data.assignment_type,
            assignment_source="MANUAL_ASSIGNMENT",
            notes=data.notes,
            bypass_actor_check=False,
            scoped_org_id=scoped_org_id,
            commit=True,
        )

    @staticmethod
    def list_assignments(
        db: Session,
        current_user: User,
        employee_id: Optional[int] = None,
        status: Optional[AssignmentStatus] = None,
        scoped_org_id: Optional[int] = None,
    ) -> List[AssignmentResponse]:
        query = db.query(DeliveryAssignment)

        effective_org = scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
        if effective_org is not None:
            query = query.join(User, DeliveryAssignment.employee_id == User.id).filter(
                User.organization_id == effective_org
            )

        if current_user.role == UserRole.DELIVERY_AGENT:
            query = query.filter(DeliveryAssignment.employee_id == current_user.id)
        elif current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id and not employee_id:
            if effective_org is None:
                query = query.join(User, DeliveryAssignment.employee_id == User.id)
            query = query.filter(User.branch_id == current_user.branch_id)
        elif employee_id:
            query = query.filter(DeliveryAssignment.employee_id == employee_id)

        if status:
            query = query.filter(DeliveryAssignment.status == status)

        assignments = query.order_by(DeliveryAssignment.assigned_at.desc()).all()
        return [AssignmentService.serialize_assignment(db, a) for a in assignments]

    @staticmethod
    def serialize_assignment(db: Session, a: DeliveryAssignment) -> AssignmentResponse:
        from app.models.branch import Branch
        from app.models.organization import Organization
        from app.services.identity_enrichment import format_employee_identity

        emp = a.employee or (db.query(User).filter(User.id == a.employee_id).first() if a.employee_id else None)
        emp_ident = format_employee_identity(emp)
        assigner = (
            db.query(User).filter(User.id == a.assigned_by_id).first()
            if getattr(a, "assigned_by_id", None)
            else None
        )
        assigner_ident = format_employee_identity(assigner)
        branch = db.query(Branch).filter(Branch.id == emp.branch_id).first() if (emp and emp.branch_id) else None
        org_id = (emp.organization_id if emp else None) or (branch.organization_id if branch else None)
        org = db.query(Organization).filter(Organization.id == org_id).first() if org_id else None

        return AssignmentResponse(
            id=a.id,
            parcel_id=a.parcel_id,
            employee_id=a.employee_id,
            vehicle_id=a.vehicle_id,
            assignment_type=a.assignment_type,
            assignment_source=a.assignment_source or "MANUAL_ASSIGNMENT",
            status=a.status,
            notes=a.notes,
            assigned_at=a.assigned_at,
            completed_at=a.completed_at,
            created_at=a.created_at,
            employee_name=emp_ident["name"],
            employee_code=emp_ident["employee_code"],
            employee_availability=emp.availability_status if emp else None,
            company_name=org.name if org else None,
            branch_name=branch.branch_name if branch else None,
            branch_code=branch.branch_code if branch else None,
            assigned_by_id=assigner_ident["id"],
            assigned_by_name=assigner_ident["name"],
            assigned_by_employee_code=assigner_ident["employee_code"],
            workflow_stage=getattr(a, "workflow_stage", None),
            accepted_at=getattr(a, "accepted_at", None),
            declined_at=getattr(a, "declined_at", None),
            decline_reason=getattr(a, "decline_reason", None),
            tracking_number=a.parcel.tracking_number if a.parcel else None,
            parcel_status=a.parcel.delivery_status.value if (a.parcel and a.parcel.delivery_status) else None,
            vehicle_number=a.vehicle.vehicle_number if a.vehicle else None,
            vehicle_type=a.vehicle.vehicle_type.value if (a.vehicle and a.vehicle.vehicle_type) else None,
        )

    @staticmethod
    def update_assignment_status(
        db: Session,
        current_user: User,
        assignment_id: int,
        req: AssignmentStatusUpdate
    ) -> DeliveryAssignment:
        assignment = db.query(DeliveryAssignment).filter(DeliveryAssignment.id == assignment_id).first()
        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found")

        # Tenant isolation
        if current_user.role != UserRole.SUPER_ADMIN:
            if not current_user.organization_id:
                raise HTTPException(status_code=404, detail="Assignment not found")
            emp_org = assignment.employee.organization_id if assignment.employee else None
            if emp_org != current_user.organization_id:
                raise HTTPException(status_code=404, detail="Assignment not found")

        if current_user.role == UserRole.DELIVERY_AGENT and assignment.employee_id != current_user.id:
            raise HTTPException(status_code=404, detail="Assignment not found")

        assignment.status = req.status
        if req.notes:
            assignment.notes = req.notes

        now = datetime.now(timezone.utc)
        if req.status in [AssignmentStatus.COMPLETED, AssignmentStatus.CANCELLED, AssignmentStatus.FAILED]:
            assignment.completed_at = now
            if assignment.vehicle:
                assignment.vehicle.status = VehicleStatus.AVAILABLE

        # Synchronize Parcel State based on assignment outcome
        if req.status == AssignmentStatus.COMPLETED:
            if assignment.assignment_type == AssignmentType.LAST_MILE and assignment.parcel.delivery_status != ParcelStatus.DELIVERED:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=assignment.parcel,
                    to_status=ParcelStatus.DELIVERED,
                    remarks="Delivered successfully. Proof of Delivery confirmed.",
                    location_name=f"Delivered to {assignment.parcel.receiver_name}",
                    branch_id=current_user.branch_id,
                    source="ASSIGNMENT",
                    commit=False,
                )
            elif assignment.assignment_type == AssignmentType.PICKUP and assignment.parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=assignment.parcel,
                    to_status=ParcelStatus.PICKED_UP,
                    remarks="Doorstep pickup completed by delivery agent.",
                    location_name=f"Picked up from {assignment.parcel.sender_name}",
                    branch_id=current_user.branch_id,
                    source="ASSIGNMENT",
                    commit=False,
                )
        elif req.status == AssignmentStatus.FAILED:
            if assignment.parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=assignment.parcel,
                    to_status=ParcelStatus.DELIVERY_FAILED,
                    remarks=f"Delivery attempt failed: {req.notes or 'Consignee unavailable'}",
                    location_name=f"Delivery attempted by {assignment.employee.full_name}",
                    branch_id=current_user.branch_id,
                    source="ASSIGNMENT",
                    commit=False,
                )
            elif assignment.parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=assignment.parcel,
                    to_status=ParcelStatus.PICKUP_FAILED,
                    remarks=f"Pickup attempt failed: {req.notes or 'Sender unavailable'}",
                    location_name=f"Pickup attempted by {assignment.employee.full_name}",
                    branch_id=current_user.branch_id,
                    source="ASSIGNMENT",
                    commit=False,
                )
        elif req.status == AssignmentStatus.CANCELLED:
            if assignment.parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=assignment.parcel,
                    to_status=ParcelStatus.AT_DESTINATION_BRANCH,
                    remarks=f"Delivery assignment cancelled: {req.notes or 'Reassigned or returned'}",
                    location_name="Returned to destination hub",
                    branch_id=current_user.branch_id,
                    source="ASSIGNMENT",
                    commit=False,
                )
            elif assignment.parcel.delivery_status == ParcelStatus.PICKUP_SCHEDULED:
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=assignment.parcel,
                    to_status=ParcelStatus.BOOKED,
                    remarks=f"Pickup assignment cancelled: {req.notes or 'Reassigned'}",
                    location_name="Returned to pickup queue",
                    branch_id=current_user.branch_id,
                    source="ASSIGNMENT",
                    commit=False,
                )

        if req.status in [AssignmentStatus.COMPLETED, AssignmentStatus.CANCELLED, AssignmentStatus.FAILED]:
            db.flush()
            AssignmentService._release_agent_presence_if_idle(db, assignment.employee_id)

        db.commit()
        db.refresh(assignment)
        return assignment

    @staticmethod
    def get_assignment(db: Session, current_user: User, assignment_id: int) -> DeliveryAssignment:
        assignment = db.query(DeliveryAssignment).filter(DeliveryAssignment.id == assignment_id).first()
        if not assignment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

        if current_user.role != UserRole.SUPER_ADMIN:
            if not current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
            emp_org = assignment.employee.organization_id if assignment.employee else None
            if emp_org != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

        if current_user.role == UserRole.DELIVERY_AGENT and assignment.employee_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

        return assignment

    @staticmethod
    def cancel_assignment(
        db: Session,
        current_user: User,
        assignment_id: int,
        cancellation_reason: str
    ) -> DeliveryAssignment:
        """
        Cancels an active delivery assignment, restores resources (vehicle, employee slot),
        and records state-machine history.
        """
        assignment = AssignmentService.get_assignment(db, current_user, assignment_id)

        if current_user.role in [UserRole.DELIVERY_AGENT, UserRole.CUSTOMER]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Only managers or admins can cancel assignments"
            )

        if assignment.status in [AssignmentStatus.COMPLETED, AssignmentStatus.CANCELLED]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot cancel assignment with status '{assignment.status.value}'"
            )

        parcel = assignment.parcel
        if parcel and parcel.delivery_status == ParcelStatus.PICKED_UP:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Parcel is already picked up in physical custody; use branch handover or authorized custody recovery instead of cancelling.",
            )

        assignment.status = AssignmentStatus.CANCELLED
        assignment.completed_at = datetime.now(timezone.utc)
        assignment.notes = cancellation_reason

        # Restore vehicle to AVAILABLE
        if assignment.vehicle:
            assignment.vehicle.status = VehicleStatus.AVAILABLE

        # Revert parcel state cleanly on cancellation
        if parcel and parcel.delivery_status in {ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.PICKUP_SCHEDULED}:
            target_status = (
                ParcelStatus.AT_DESTINATION_BRANCH
                if parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY
                else ParcelStatus.BOOKED
            )
            ShipmentStateMachine.transition(
                db=db,
                current_user=current_user,
                parcel=parcel,
                to_status=target_status,
                remarks=f"Assignment cancelled: {cancellation_reason}. Restored to hub queue.",
                location_name="Hub Inventory",
                branch_id=current_user.branch_id,
                source="ASSIGNMENT_CANCELLATION",
                commit=False,
            )

        db.flush()
        AssignmentService._release_agent_presence_if_idle(db, assignment.employee_id)

        db.commit()
        db.refresh(assignment)
        return assignment

    @staticmethod
    def get_dispatch_suggestions(
        db: Session,
        current_user: User,
        parcel_id: int,
        scoped_org_id: Optional[int] = None,
    ):
        from app.models.auto_dispatch import DispatchRequest
        from app.models.branch import Branch
        from app.schemas.assignment import (
            DispatchSuggestionsResponse,
            EmployeeSuggestion,
            VehicleSuggestion
        )

        parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        effective_org = scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
        if effective_org is not None:
            origin_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
            dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
            if origin_org != effective_org and dest_org != effective_org:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        # Determine relevant branch
        branch_id = parcel.dest_branch_id if parcel.delivery_status in [
            ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERY_FAILED
        ] else parcel.origin_branch_id

        branch = db.query(Branch).filter(Branch.id == branch_id).first()
        if not branch:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relevant branch not found")

        recommended_type = AssignmentService.recommend_assignment_type(parcel)
        active_dr = (
            db.query(DispatchRequest)
            .filter(DispatchRequest.parcel_id == parcel.id)
            .order_by(DispatchRequest.id.desc())
            .first()
        )

        parcel_weight = Decimal(str(parcel.weight_kg))
        parcel_vol = (Decimal(str(parcel.length_cm)) * Decimal(str(parcel.width_cm)) * Decimal(str(parcel.height_cm))) / Decimal("1000000.0")

        # 1. Suggested Employees (sorted by lowest active queue)
        employees = db.query(User).filter(
            User.branch_id == branch.id,
            User.role == UserRole.DELIVERY_AGENT,
            User.is_active == True
        ).all()

        emp_suggestions: List[EmployeeSuggestion] = []
        for emp in employees:
            active_count = db.query(DeliveryAssignment).filter(
                DeliveryAssignment.employee_id == emp.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS])
            ).count()
            utilization = round((active_count / 10.0) * 100, 1)
            available = active_count < AssignmentService.MAX_AGENT_CONCURRENT_ASSIGNMENTS
            score = max(0.0, 100.0 - (active_count * 10.0))
            emp_suggestions.append(EmployeeSuggestion(
                employee_id=emp.id,
                full_name=emp.full_name,
                active_assignments=active_count,
                max_capacity=10,
                workload_utilization_pct=utilization,
                is_available=available,
                score=score,
                explanation=f"Agent {emp.full_name} has {active_count}/10 active tasks ({utilization}% workload)"
            ))
        emp_suggestions.sort(key=lambda x: x.score, reverse=True)

        # 2. Suggested Vehicles (filtered by capacity and sorted by optimal match)
        vehicles = db.query(Vehicle).filter(
            Vehicle.branch_id == branch.id,
            Vehicle.is_active == True,
            Vehicle.status == VehicleStatus.AVAILABLE
        ).all()

        veh_suggestions: List[VehicleSuggestion] = []
        for veh in vehicles:
            max_wt = Decimal(str(veh.max_weight_kg))
            fits_wt = parcel_weight <= max_wt
            fits_vol = True
            if veh.max_volume_cbm:
                fits_vol = parcel_vol <= Decimal(str(veh.max_volume_cbm))

            fits_both = fits_wt and fits_vol
            util_pct = round(float((parcel_weight / max_wt) * 100), 2) if max_wt > 0 else 0.0
            score = round(100.0 - abs(50.0 - util_pct), 1) if fits_both else 0.0

            veh_suggestions.append(VehicleSuggestion(
                vehicle_id=veh.id,
                vehicle_number=veh.vehicle_number,
                vehicle_type=veh.vehicle_type.value,
                max_weight_kg=float(max_wt),
                max_volume_cbm=float(veh.max_volume_cbm) if veh.max_volume_cbm else None,
                parcel_weight_kg=float(parcel_weight),
                weight_utilization_pct=util_pct,
                fits_capacity=fits_both,
                score=score,
                explanation=f"Capacity: {float(max_wt)}kg. Required: {float(parcel_weight)}kg ({util_pct}% utilization). Fits: {'Yes' if fits_both else 'Exceeded'}"
            ))
        veh_suggestions.sort(key=lambda x: x.score, reverse=True)

        top_agent = emp_suggestions[0].full_name if emp_suggestions else "None available"
        top_veh = veh_suggestions[0].vehicle_number if veh_suggestions else "None available"
        summary = f"Optimal match: Agent {top_agent} with Vehicle {top_veh} based on lowest active queue and payload fit for {float(parcel_weight)}kg consignment."

        return DispatchSuggestionsResponse(
            parcel_id=parcel.id,
            tracking_number=parcel.tracking_number,
            parcel_weight_kg=float(parcel_weight),
            parcel_volume_cbm=round(float(parcel_vol), 4),
            parcel_status=parcel.delivery_status.value,
            recommended_assignment_type=recommended_type,
            active_dispatch_status=active_dr.dispatch_status if active_dr else None,
            branch_id=branch.id,
            branch_name=branch.branch_name,
            suggested_employees=emp_suggestions,
            suggested_vehicles=veh_suggestions,
            summary_recommendation=summary
        )

    @staticmethod
    def list_eligible_agents(
        db: Session,
        current_user: User,
        parcel_id: Optional[int] = None,
        company_id: Optional[int] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
        branch_id: Optional[int] = None,
        role: Optional[str] = None,
        availability: Optional[str] = None,
        vehicle_type: Optional[str] = None,
        max_distance_km: Optional[float] = None,
        search: Optional[str] = None,
        scoped_org_id: Optional[int] = None,
    ) -> dict:
        """List eligible delivery agents with full company, branch, vehicle, workload, and sender proximity metadata."""
        from app.models.branch import Branch
        from app.models.dispatch_network import AgentPresence
        from app.models.organization import Organization
        from app.services.geography_service import haversine_km
        from app.services.identity_enrichment import format_employee_identity

        parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first() if parcel_id else None
        eff_org = scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
        if company_id is not None and (current_user.role == UserRole.SUPER_ADMIN or company_id == current_user.organization_id):
            eff_org = company_id
        if parcel and parcel.booking_organization_id and eff_org is None:
            eff_org = parcel.booking_organization_id

        q = db.query(User).filter(
            User.is_active == True,
            User.role.in_([UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER]),
        )
        if eff_org is not None:
            q = q.filter(User.organization_id == eff_org)
        if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
            q = q.filter(User.branch_id == current_user.branch_id)
        elif branch_id is not None:
            q = q.filter(User.branch_id == branch_id)
        if role:
            try:
                q = q.filter(User.role == UserRole(role.strip().upper()))
            except ValueError:
                pass
        if availability:
            q = q.filter(User.availability_status == availability.strip().upper())
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter((User.full_name.ilike(pat)) | (User.employee_code.ilike(pat)) | (User.email.ilike(pat)))

        employees = q.order_by(User.id.asc()).limit(150).all()
        emp_ids = [e.id for e in employees]

        pres_map = (
            {p.user_id: p for p in db.query(AgentPresence).filter(AgentPresence.user_id.in_(emp_ids)).all()}
            if emp_ids
            else {}
        )
        active_counts: dict[int, int] = {}
        if emp_ids:
            for row_eid, in (
                db.query(DeliveryAssignment.employee_id)
                .filter(
                    DeliveryAssignment.employee_id.in_(emp_ids),
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .all()
            ):
                active_counts[row_eid] = active_counts.get(row_eid, 0) + 1

        veh_map: dict[int, Vehicle] = {}
        if emp_ids:
            for v in db.query(Vehicle).filter(Vehicle.assigned_employee_id.in_(emp_ids), Vehicle.is_active == True).all():
                if v.assigned_employee_id:
                    veh_map[v.assigned_employee_id] = v

        branch_ids = {e.branch_id for e in employees if e.branch_id}
        branch_map = {b.id: b for b in db.query(Branch).filter(Branch.id.in_(list(branch_ids))).all()} if branch_ids else {}
        org_ids = {e.organization_id for e in employees if e.organization_id}
        org_map = {o.id: o for o in db.query(Organization).filter(Organization.id.in_(list(org_ids))).all()} if org_ids else {}

        items = []
        for e in employees:
            b = branch_map.get(e.branch_id) if e.branch_id else None
            o = org_map.get(e.organization_id) if e.organization_id else None
            if district and (not b or not b.district or district.strip().lower() not in b.district.lower()):
                continue
            if city and (not b or not b.city or city.strip().lower() not in b.city.lower()):
                continue
            pres = pres_map.get(e.id)
            veh = (
                db.query(Vehicle).filter(Vehicle.id == pres.vehicle_id).first()
                if pres and pres.vehicle_id
                else veh_map.get(e.id)
            )
            if vehicle_type and (not veh or not veh.vehicle_type or veh.vehicle_type.value != vehicle_type.strip().upper()):
                continue

            ident = format_employee_identity(e)
            dist_km = None
            eta_min = None
            ref_lat = pres.current_latitude if pres and pres.current_latitude is not None else (b.latitude if b else None)
            ref_lng = pres.current_longitude if pres and pres.current_longitude is not None else (b.longitude if b else None)
            if parcel and parcel.origin_latitude is not None and parcel.origin_longitude is not None and ref_lat is not None and ref_lng is not None:
                dist_km = round(haversine_km(ref_lat, ref_lng, parcel.origin_latitude, parcel.origin_longitude), 2)
                if max_distance_km is not None and dist_km > max_distance_km:
                    continue
                eta_min = round(max(2.0, (dist_km / 28.0) * 60.0), 1)

            items.append(
                {
                    "employee_id": e.id,
                    "full_name": ident["name"],
                    "employee_code": ident["employee_code"],
                    "display_label": ident["display"],
                    "profile_incomplete": ident["profile_incomplete"],
                    "role": e.role.value,
                    "organization_id": e.organization_id,
                    "company_name": o.name if o else None,
                    "branch_id": e.branch_id,
                    "branch_name": b.branch_name if b else None,
                    "branch_code": b.branch_code if b else None,
                    "city": b.city if b else None,
                    "district": b.district if b else None,
                    "availability_status": pres.availability_state if pres else (e.availability_status or "AVAILABLE"),
                    "gps_status": (
                        "LIVE_GPS"
                        if pres and pres.current_latitude is not None and pres.current_longitude is not None
                        else "BRANCH_ANCHOR"
                    ),
                    "active_workload": active_counts.get(e.id, 0),
                    "vehicle_id": veh.id if veh else None,
                    "vehicle_number": veh.vehicle_number if veh else None,
                    "vehicle_type": veh.vehicle_type.value if (veh and veh.vehicle_type) else None,
                    "distance_to_sender_km": dist_km,
                    "est_duration_min": eta_min,
                }
            )

        if parcel is not None and items:
            try:
                from app.ml.recommendations import rank_eligible_agents_with_ml

                items = rank_eligible_agents_with_ml(parcel, items)
            except Exception:
                items.sort(key=lambda x: (x["active_workload"], x["distance_to_sender_km"] if x["distance_to_sender_km"] is not None else 9999.0, x["employee_id"]))
        else:
            items.sort(key=lambda x: (x["active_workload"], x["distance_to_sender_km"] if x["distance_to_sender_km"] is not None else 9999.0, x["employee_id"]))
        return {"count": len(items), "agents": items}
