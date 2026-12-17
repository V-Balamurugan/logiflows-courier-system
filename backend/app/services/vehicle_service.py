from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.models.vehicle import Vehicle
from app.models.user import User
from app.models.assignment import DeliveryAssignment
from app.models.linehaul import LinehaulManifest
from app.models.route import DeliveryRoute
from app.models.enums import UserRole, VehicleStatus, AssignmentStatus, ManifestStatus, RouteStatus
from app.schemas.vehicle import VehicleCreate, VehicleResponse, VehicleUpdate, normalize_reg_number
from app.services.audit_service import record_audit_log


def serialize_vehicle(db: Session, vehicle: Vehicle) -> VehicleResponse:
    """Enrich a Vehicle ORM record with driver name, home branch name, and active route link."""
    return serialize_vehicles_batch(db, [vehicle])[0]


def serialize_vehicles_batch(db: Session, vehicles: List[Vehicle]) -> List[VehicleResponse]:
    """Batch-enrich Vehicle ORM records without N+1 queries on remote PostgreSQL."""
    if not vehicles:
        return []
    vehicle_ids = [v.id for v in vehicles]
    driver_ids = {v.assigned_employee_id for v in vehicles if v.assigned_employee_id}
    branch_ids = {v.branch_id for v in vehicles if v.branch_id}

    active_routes_map: Dict[int, DeliveryRoute] = {}
    for rt in (
        db.query(DeliveryRoute)
        .filter(
            DeliveryRoute.vehicle_id.in_(vehicle_ids),
            DeliveryRoute.status.in_([RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS]),
        )
        .all()
    ):
        if rt.vehicle_id not in active_routes_map:
            active_routes_map[rt.vehicle_id] = rt

    drivers_map: Dict[int, str] = {}
    if driver_ids:
        for uid, fname in db.query(User.id, User.full_name).filter(User.id.in_(driver_ids)).all():
            drivers_map[uid] = fname

    branches_map: Dict[int, str] = {}
    if branch_ids:
        from app.models.branch import Branch

        for bid, bname in db.query(Branch.id, Branch.branch_name).filter(Branch.id.in_(branch_ids)).all():
            branches_map[bid] = bname

    out: List[VehicleResponse] = []
    for vehicle in vehicles:
        active_route = active_routes_map.get(vehicle.id)
        resp = VehicleResponse.model_validate(vehicle)
        resp.assigned_driver_name = drivers_map.get(vehicle.assigned_employee_id) if vehicle.assigned_employee_id else None
        resp.branch_name = branches_map.get(vehicle.branch_id) if vehicle.branch_id else None
        resp.active_route_id = active_route.id if active_route else None
        resp.active_route_code = active_route.route_code if active_route else None
        out.append(resp)
    return out


class VehicleService:
    @staticmethod
    def create_vehicle(
        db: Session,
        current_user: User,
        data: VehicleCreate,
        scoped_org_id: Optional[int] = None,
    ) -> Vehicle:
        org_id = (
            (scoped_org_id or data.organization_id or 1)
            if current_user.role == UserRole.SUPER_ADMIN
            else current_user.organization_id
        )
        normalized_number = normalize_reg_number(data.vehicle_number)

        existing = db.query(Vehicle).filter(Vehicle.vehicle_number == normalized_number).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Vehicle with registration number '{normalized_number}' already exists",
            )

        vehicle = Vehicle(
            organization_id=org_id,
            branch_id=data.branch_id or current_user.branch_id,
            vehicle_number=normalized_number,
            vehicle_type=data.vehicle_type,
            model=data.model,
            max_weight_kg=data.max_weight_kg,
            max_volume_cbm=data.max_volume_cbm,
            status=data.status,
            assigned_employee_id=data.assigned_employee_id,
            is_active=data.is_active,
            source_type=data.source_type,
            source_reference=data.source_reference,
            verification_status=data.verification_status,
            is_demo=data.is_demo,
        )
        db.add(vehicle)
        db.flush()
        record_audit_log(
            db,
            action="VEHICLE_CREATED",
            resource_type="VEHICLE",
            resource_id=str(vehicle.id),
            actor=current_user,
            organization_id=vehicle.organization_id,
            details={"vehicle_number": vehicle.vehicle_number, "vehicle_type": vehicle.vehicle_type.value},
        )
        db.commit()
        db.refresh(vehicle)
        return vehicle

    @staticmethod
    def list_vehicles(
        db: Session,
        current_user: User,
        branch_id: Optional[int] = None,
        status: Optional[VehicleStatus] = None,
        scoped_org_id: Optional[int] = None,
    ) -> List[Vehicle]:
        query = db.query(Vehicle)

        if current_user.role == UserRole.SUPER_ADMIN:
            if scoped_org_id:
                query = query.filter(Vehicle.organization_id == scoped_org_id)
        elif current_user.organization_id:
            query = query.filter(Vehicle.organization_id == current_user.organization_id)

        if current_user.role == UserRole.BRANCH_MANAGER:
            query = query.filter(Vehicle.branch_id == current_user.branch_id)
        elif branch_id:
            query = query.filter(Vehicle.branch_id == branch_id)

        if status:
            query = query.filter(Vehicle.status == status)

        return query.order_by(Vehicle.vehicle_number.asc()).limit(100).all()

    @staticmethod
    def get_vehicle(db: Session, vehicle_id: int, current_user: Optional[User] = None) -> Vehicle:
        vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
        if not vehicle:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
        if current_user and current_user.role != UserRole.SUPER_ADMIN:
            if not current_user.organization_id or vehicle.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
            if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
                if vehicle.branch_id and vehicle.branch_id != current_user.branch_id:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")
        return vehicle

    @staticmethod
    def update_vehicle(db: Session, vehicle_id: int, data: VehicleUpdate, current_user: Optional[User] = None) -> Vehicle:
        vehicle = VehicleService.get_vehicle(db, vehicle_id, current_user=current_user)
        updates = data.model_dump(exclude_unset=True)
        if current_user and current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
            if "branch_id" in updates and updates["branch_id"] != current_user.branch_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Branch Managers cannot transfer vehicles to another branch",
                )
        for key, value in updates.items():
            setattr(vehicle, key, value)
        if current_user:
            record_audit_log(
                db,
                action="VEHICLE_UPDATED",
                resource_type="VEHICLE",
                resource_id=str(vehicle.id),
                actor=current_user,
                organization_id=vehicle.organization_id,
                details={"vehicle_number": vehicle.vehicle_number, "status": vehicle.status.value, "is_active": vehicle.is_active},
            )
        db.commit()
        db.refresh(vehicle)
        return vehicle

    @staticmethod
    def assign_driver(
        db: Session,
        vehicle_id: int,
        employee_id: Optional[int],
        current_user: User,
    ) -> Vehicle:
        """Assign or unassign an intra-company driver while enforcing availability and active-duty uniqueness."""
        vehicle = VehicleService.get_vehicle(db, vehicle_id, current_user=current_user)

        if vehicle.status in (VehicleStatus.MAINTENANCE, VehicleStatus.RETIRED):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot assign driver: vehicle {vehicle.vehicle_number} is {vehicle.status.value}",
            )

        if employee_id is None:
            vehicle.assigned_employee_id = None
            db.commit()
            db.refresh(vehicle)
            return vehicle

        driver = (
            db.query(User)
            .filter(User.id == employee_id, User.role != UserRole.CUSTOMER, User.is_active == True)
            .first()
        )
        if not driver or driver.organization_id != vehicle.organization_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Driver not found within vehicle's authorized company",
            )

        if (driver.availability_status or "AVAILABLE").upper() in ("OFF_DUTY", "ON_LEAVE"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Driver {driver.full_name} is currently marked {driver.availability_status}",
            )

        from app.services.ecosystem_service import validate_driver_vehicle_eligibility
        validate_driver_vehicle_eligibility(driver, vehicle)

        # Prevent duplicate active driver assignment across other vehicles
        other_vehicle = (
            db.query(Vehicle)
            .filter(
                Vehicle.id != vehicle.id,
                Vehicle.assigned_employee_id == driver.id,
                Vehicle.is_active == True,
                Vehicle.status.in_([VehicleStatus.ASSIGNED, VehicleStatus.IN_TRANSIT]),
            )
            .first()
        )
        if other_vehicle:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Driver {driver.full_name} is already actively assigned to vehicle {other_vehicle.vehicle_number}",
            )

        active_route = (
            db.query(DeliveryRoute)
            .filter(
                DeliveryRoute.driver_id == driver.id,
                DeliveryRoute.status.in_([RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS]),
                DeliveryRoute.vehicle_id != vehicle.id,
            )
            .first()
        )
        if active_route:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Driver {driver.full_name} is already operating active route {active_route.route_code}",
            )

        vehicle.assigned_employee_id = driver.id
        db.commit()
        db.refresh(vehicle)
        return vehicle

    @staticmethod
    def set_maintenance_status(
        db: Session,
        vehicle_id: int,
        is_in_maintenance: bool,
        notes: Optional[str] = None,
        current_user: Optional[User] = None,
    ) -> Vehicle:
        vehicle = VehicleService.get_vehicle(db, vehicle_id, current_user=current_user)

        if is_in_maintenance:
            active_assignment = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.vehicle_id == vehicle.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .first()
            )
            if active_assignment:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot place vehicle into maintenance: actively dispatched on Assignment #{active_assignment.id}",
                )

            active_manifest = (
                db.query(LinehaulManifest)
                .filter(
                    LinehaulManifest.vehicle_id == vehicle.id,
                    LinehaulManifest.status.in_([ManifestStatus.SEALED, ManifestStatus.IN_TRANSIT]),
                )
                .first()
            )
            if active_manifest:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot place vehicle into maintenance: actively assigned to Linehaul Manifest {active_manifest.manifest_number}",
                )

            active_route = (
                db.query(DeliveryRoute)
                .filter(
                    DeliveryRoute.vehicle_id == vehicle.id,
                    DeliveryRoute.status.in_([RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS]),
                )
                .first()
            )
            if active_route:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot place vehicle into maintenance: actively dispatched on Route {active_route.route_code}",
                )

            vehicle.status = VehicleStatus.MAINTENANCE
        else:
            if vehicle.status == VehicleStatus.MAINTENANCE:
                vehicle.status = VehicleStatus.AVAILABLE

        db.commit()
        db.refresh(vehicle)
        return vehicle

    @staticmethod
    def _ensure_no_active_dispatch(db: Session, vehicle: Vehicle, action_label: str) -> None:
        active_assignment = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.vehicle_id == vehicle.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .first()
        )
        if active_assignment:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot {action_label}: actively dispatched on Assignment #{active_assignment.id}",
            )
        active_manifest = (
            db.query(LinehaulManifest)
            .filter(
                LinehaulManifest.vehicle_id == vehicle.id,
                LinehaulManifest.status.in_([ManifestStatus.DRAFT, ManifestStatus.SEALED, ManifestStatus.IN_TRANSIT]),
            )
            .first()
        )
        if active_manifest:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot {action_label}: actively assigned to Linehaul Manifest {active_manifest.manifest_number}",
            )
        active_route = (
            db.query(DeliveryRoute)
            .filter(
                DeliveryRoute.vehicle_id == vehicle.id,
                DeliveryRoute.status.in_([RouteStatus.PLANNED, RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS]),
            )
            .first()
        )
        if active_route:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot {action_label}: assigned to active route {active_route.route_code}",
            )

    @staticmethod
    def set_vehicle_active(db: Session, vehicle_id: int, is_active: bool, current_user: User) -> Vehicle:
        vehicle = VehicleService.get_vehicle(db, vehicle_id, current_user=current_user)
        if not is_active:
            VehicleService._ensure_no_active_dispatch(db, vehicle, "deactivate vehicle")
            vehicle.is_active = False
            vehicle.status = VehicleStatus.RETIRED
        else:
            vehicle.is_active = True
            if vehicle.status == VehicleStatus.RETIRED:
                vehicle.status = VehicleStatus.AVAILABLE
        record_audit_log(
            db,
            action="VEHICLE_ACTIVATED" if is_active else "VEHICLE_DEACTIVATED",
            resource_type="VEHICLE",
            resource_id=str(vehicle.id),
            actor=current_user,
            organization_id=vehicle.organization_id,
            details={"vehicle_number": vehicle.vehicle_number, "is_active": vehicle.is_active},
        )
        db.commit()
        db.refresh(vehicle)
        return vehicle

    @staticmethod
    def delete_vehicle(db: Session, vehicle_id: int, current_user: User) -> Dict[str, Any]:
        vehicle = VehicleService.get_vehicle(db, vehicle_id, current_user=current_user)
        VehicleService._ensure_no_active_dispatch(db, vehicle, "delete vehicle")

        hist_assignments = db.query(DeliveryAssignment.id).filter(DeliveryAssignment.vehicle_id == vehicle.id).count()
        hist_manifests = db.query(LinehaulManifest.id).filter(LinehaulManifest.vehicle_id == vehicle.id).count()
        hist_routes = db.query(DeliveryRoute.id).filter(DeliveryRoute.vehicle_id == vehicle.id).count()
        if any([hist_assignments, hist_manifests, hist_routes]):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Cannot hard-delete vehicle with trip history "
                    f"({hist_routes} routes, {hist_assignments} assignments, {hist_manifests} manifests). "
                    f"Deactivate the vehicle instead to preserve history."
                ),
            )
        vid, vnum, org_id = vehicle.id, vehicle.vehicle_number, vehicle.organization_id
        db.delete(vehicle)
        record_audit_log(
            db,
            action="VEHICLE_DELETED",
            resource_type="VEHICLE",
            resource_id=str(vid),
            actor=current_user,
            organization_id=org_id,
            details={"vehicle_number": vnum},
        )
        db.commit()
        return {"id": vid, "deleted": True, "message": f"Vehicle {vnum} deleted cleanly."}
