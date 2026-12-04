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
            if actor.role != UserRole.SUPER_ADMIN:
                origin_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
                dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
                if origin_org != actor.organization_id and dest_org != actor.organization_id:
                    raise HTTPException(status_code=404, detail="Parcel not found")

            # 3. Branch Manager Boundary Check
            if actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
                if actor.branch_id not in [parcel.origin_branch_id, parcel.dest_branch_id]:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Branch manager can only assign parcels originating from or destined to their branch",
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
            if actor.role != UserRole.SUPER_ADMIN and employee.organization_id != actor.organization_id:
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
                if actor.role != UserRole.SUPER_ADMIN and vehicle.organization_id != actor.organization_id:
                    raise HTTPException(status_code=404, detail="Vehicle not found")
            elif not allow_cross_company and parcel_org_id and vehicle.organization_id != parcel_org_id:
                raise HTTPException(status_code=403, detail="Vehicle does not belong to parcel organization")

            if vehicle.status != VehicleStatus.AVAILABLE:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Vehicle {vehicle.vehicle_number} is unavailable (Status: {vehicle.status.value})",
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
        assignment = DeliveryAssignment(
            parcel_id=parcel.id,
            employee_id=employee.id,
            vehicle_id=vehicle.id if vehicle else None,
            assignment_type=assignment_type,
            assignment_source=assignment_source,
            dispatch_request_id=dispatch_request_id,
            status=AssignmentStatus.ASSIGNED,
            notes=notes,
            assigned_at=datetime.now(timezone.utc),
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
        if commit:
            db.commit()
            db.refresh(assignment)
        else:
            db.flush()
        return assignment

    @staticmethod
    def create_assignment(db: Session, current_user: User, data: AssignmentCreate) -> DeliveryAssignment:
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
            commit=True,
        )

    @staticmethod
    def list_assignments(
        db: Session,
        current_user: User,
        employee_id: Optional[int] = None,
        status: Optional[AssignmentStatus] = None
    ) -> List[AssignmentResponse]:
        query = db.query(DeliveryAssignment)

        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id:
            query = query.join(User, DeliveryAssignment.employee_id == User.id).filter(
                User.organization_id == current_user.organization_id
            )

        if current_user.role == UserRole.DELIVERY_AGENT:
            query = query.filter(DeliveryAssignment.employee_id == current_user.id)
        elif employee_id:
            query = query.filter(DeliveryAssignment.employee_id == employee_id)

        if status:
            query = query.filter(DeliveryAssignment.status == status)

        assignments = query.order_by(DeliveryAssignment.assigned_at.desc()).all()

        responses = []
        for a in assignments:
            resp = AssignmentResponse(
                id=a.id,
                parcel_id=a.parcel_id,
                employee_id=a.employee_id,
                vehicle_id=a.vehicle_id,
                assignment_type=a.assignment_type,
                status=a.status,
                notes=a.notes,
                assigned_at=a.assigned_at,
                completed_at=a.completed_at,
                created_at=a.created_at,
                employee_name=a.employee.full_name if a.employee else None,
                tracking_number=a.parcel.tracking_number if a.parcel else None,
                vehicle_number=a.vehicle.vehicle_number if a.vehicle else None
            )
            responses.append(resp)
        return responses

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
                    source="ASSIGNMENT"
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
                    source="ASSIGNMENT"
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
                    source="ASSIGNMENT"
                )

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

        assignment.status = AssignmentStatus.CANCELLED
        assignment.completed_at = datetime.now(timezone.utc)
        assignment.notes = cancellation_reason

        # Restore vehicle to AVAILABLE
        if assignment.vehicle:
            assignment.vehicle.status = VehicleStatus.AVAILABLE

        # Revert parcel state
        parcel = assignment.parcel
        if parcel and parcel.delivery_status == ParcelStatus.OUT_FOR_DELIVERY:
            target_status = ParcelStatus.AT_DESTINATION_BRANCH if assignment.assignment_type == AssignmentType.LAST_MILE else ParcelStatus.BOOKED
            ShipmentStateMachine.transition(
                db=db,
                current_user=current_user,
                parcel=parcel,
                to_status=target_status,
                remarks=f"Assignment cancelled: {cancellation_reason}. Restored to hub queue.",
                location_name="Hub Inventory",
                branch_id=current_user.branch_id,
                source="ASSIGNMENT_CANCELLATION"
            )

        db.commit()
        db.refresh(assignment)
        return assignment

    @staticmethod
    def get_dispatch_suggestions(
        db: Session,
        current_user: User,
        parcel_id: int
    ):
        from app.models.branch import Branch
        from app.schemas.assignment import (
            DispatchSuggestionsResponse,
            EmployeeSuggestion,
            VehicleSuggestion
        )

        parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

        # Determine relevant branch
        branch_id = parcel.dest_branch_id if parcel.delivery_status in [
            ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.OUT_FOR_DELIVERY
        ] else parcel.origin_branch_id

        branch = db.query(Branch).filter(Branch.id == branch_id).first()
        if not branch:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relevant branch not found")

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
            branch_id=branch.id,
            branch_name=branch.branch_name,
            suggested_employees=emp_suggestions,
            suggested_vehicles=veh_suggestions,
            summary_recommendation=summary
        )
