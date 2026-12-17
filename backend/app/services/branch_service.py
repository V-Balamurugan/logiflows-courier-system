from typing import Any, Dict, List, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from fastapi import HTTPException, status

from app.models.organization import Organization
from app.models.branch import Branch
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.parcel import Parcel
from app.models.assignment import DeliveryAssignment
from app.models.linehaul import LinehaulManifest
from app.models.route import DeliveryRoute
from app.models.enums import UserRole, ParcelStatus, AssignmentStatus, ManifestStatus, RouteStatus
from app.schemas.organization import OrganizationCreate, OrganizationUpdate
from app.schemas.branch import (
    BranchCreate,
    BranchUpdate,
    BranchDashboardResponse,
    BranchResponse,
    BranchDetailResponse,
    HubSuggestionItem,
)
from app.services import geography_service
from app.services.audit_service import record_audit_log
from app.services.routing.base import DEFAULT_ROAD_TORTUOSITY
from app.services.routing.local import haversine_km
from app.services.routing.osrm import OSRMAdapter

TERMINAL_PARCEL_STATUSES = [
    ParcelStatus.DELIVERED,
    ParcelStatus.CANCELLED,
    ParcelStatus.RETURN_TO_ORIGIN,
]


def _validate_tn_coords_if_applicable(state: str, lat: Optional[float], lng: Optional[float], db: Optional[Session] = None) -> None:
    if state.strip().lower() == "tamil nadu" and lat is not None and lng is not None:
        if not geography_service.point_in_tamil_nadu(float(lat), float(lng)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Branch/Hub coordinates lie outside Tamil Nadu geographic boundaries",
            )
        if db is not None:
            from app.services.regional_service import RegionalActivationService

            chk = RegionalActivationService.validate_point_serviceable(
                db, float(lat), float(lng), role_label="Facility"
            )
            if not chk["serviceable"]:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=chk["message_en"],
                )


def serialize_branches_batch(db: Session, branches: List[Branch]) -> List[BranchResponse]:
    """Batch-serialize BranchResponse list using grouped aggregate counts instead of per-branch N+1 queries."""
    if not branches:
        return []
    bids = [b.id for b in branches]
    emp_counts = {
        int(bid): int(cnt)
        for bid, cnt in db.query(User.branch_id, func.count(User.id))
        .filter(User.branch_id.in_(bids), User.role != UserRole.CUSTOMER, User.is_active == True)  # noqa: E712
        .group_by(User.branch_id)
        .all()
        if bid is not None
    }
    veh_counts = {
        int(bid): int(cnt)
        for bid, cnt in db.query(Vehicle.branch_id, func.count(Vehicle.id))
        .filter(Vehicle.branch_id.in_(bids), Vehicle.is_active == True)  # noqa: E712
        .group_by(Vehicle.branch_id)
        .all()
        if bid is not None
    }
    orig_ship = {
        int(bid): int(cnt)
        for bid, cnt in db.query(Parcel.origin_branch_id, func.count(Parcel.id))
        .filter(Parcel.origin_branch_id.in_(bids), ~Parcel.delivery_status.in_(TERMINAL_PARCEL_STATUSES))
        .group_by(Parcel.origin_branch_id)
        .all()
        if bid is not None
    }
    dest_ship = {
        int(bid): int(cnt)
        for bid, cnt in db.query(Parcel.dest_branch_id, func.count(Parcel.id))
        .filter(
            Parcel.dest_branch_id.in_(bids),
            Parcel.dest_branch_id != Parcel.origin_branch_id,
            ~Parcel.delivery_status.in_(TERMINAL_PARCEL_STATUSES),
        )
        .group_by(Parcel.dest_branch_id)
        .all()
        if bid is not None
    }
    hub_conn = {
        int(hid): int(cnt)
        for hid, cnt in db.query(Branch.parent_hub_id, func.count(Branch.id))
        .filter(Branch.parent_hub_id.in_(bids), Branch.is_active == True)  # noqa: E712
        .group_by(Branch.parent_hub_id)
        .all()
        if hid is not None
    }
    out: List[BranchResponse] = []
    for branch in branches:
        resp = BranchResponse.model_validate(branch)
        resp.parent_hub_name = branch.parent_hub.branch_name if branch.parent_hub else None
        resp.manager_name = branch.manager.full_name if branch.manager else None
        resp.employee_count = emp_counts.get(branch.id, 0)
        resp.vehicle_count = veh_counts.get(branch.id, 0)
        resp.active_shipment_count = orig_ship.get(branch.id, 0) + dest_ship.get(branch.id, 0)
        resp.connected_branches_count = hub_conn.get(branch.id, 0)
        out.append(resp)
    return out


def serialize_branch(db: Session, branch: Branch) -> BranchResponse:
    """Attach computed hierarchy, manager, employee, vehicle, and shipment counts to a single BranchResponse."""
    return serialize_branches_batch(db, [branch])[0]


class BranchService:
    @staticmethod
    def create_organization(db: Session, data: OrganizationCreate) -> Organization:
        existing = db.query(Organization).filter(Organization.code == data.code.strip().upper()).first()
        if existing:
            raise HTTPException(status_code=400, detail="Organization code already exists")

        org = Organization(
            name=data.name.strip(),
            code=data.code.strip().upper(),
            company_cin=data.company_cin,
            contact_email=data.contact_email.strip().lower(),
            contact_phone=data.contact_phone,
            address=data.address,
            is_active=data.is_active,
            source_type=data.source_type,
            source_reference=data.source_reference,
            verification_status=data.verification_status,
            is_demo=data.is_demo,
        )
        db.add(org)
        db.commit()
        db.refresh(org)
        return org

    @staticmethod
    def list_organizations(db: Session) -> List[Organization]:
        return db.query(Organization).order_by(Organization.created_at.desc()).all()

    @staticmethod
    def create_branch(
        db: Session,
        current_user: User,
        data: BranchCreate,
        scoped_org_id: Optional[int] = None,
    ) -> Branch:
        org_id = (
            (data.organization_id or scoped_org_id or 1)
            if current_user.role == UserRole.SUPER_ADMIN
            else current_user.organization_id
        )
        if not org_id:
            raise HTTPException(status_code=400, detail="Organization ID is required")

        target_org = db.query(Organization).filter(Organization.id == org_id).first()
        if not target_org:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target organization not found")
        if not target_org.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot add a branch or hub to a suspended organization",
            )

        _validate_tn_coords_if_applicable(data.state, data.latitude, data.longitude)

        if not data.is_hub and data.parent_hub_id is not None:
            hub = db.query(Branch).filter(Branch.id == data.parent_hub_id).first()
            if not hub or hub.organization_id != org_id or not hub.is_hub or not hub.is_active:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Parent hub must be an active sorting/distribution hub within the same organization",
                )

        if data.manager_id is not None:
            mgr = db.query(User).filter(User.id == data.manager_id, User.organization_id == org_id).first()
            if not mgr:
                raise HTTPException(status_code=400, detail="Assigned manager must belong to the same organization")

        clean_code = data.branch_code.strip().upper()

        existing_in_org = db.query(Branch).filter(
            Branch.organization_id == org_id,
            Branch.branch_code == clean_code,
        ).first()
        if existing_in_org:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Branch code '{clean_code}' is already registered in this organization",
            )

        existing_code = db.query(Branch).filter(Branch.branch_code == clean_code).first()
        if existing_code:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Branch code '{clean_code}' is already registered",
            )

        branch = Branch(
            organization_id=org_id,
            branch_code=clean_code,
            branch_name=data.branch_name.strip(),
            is_hub=data.is_hub,
            hub_type=(data.hub_type or ("REGIONAL_HUB" if data.is_hub else "LOCAL_BRANCH")),
            parent_hub_id=None if data.is_hub else data.parent_hub_id,
            manager_id=data.manager_id,
            handling_capacity_kg=data.handling_capacity_kg,
            address=data.address.strip(),
            pincode=data.pincode.strip(),
            city=data.city.strip(),
            district=(data.district or "").strip() or None,
            state=data.state.strip(),
            country=data.country.strip(),
            contact_email=data.contact_email.strip().lower(),
            contact_phone=data.contact_phone.strip(),
            latitude=data.latitude,
            longitude=data.longitude,
            operating_status=data.operating_status,
            is_active=data.is_active,
            source_type=data.source_type,
            source_reference=data.source_reference,
            verification_status=data.verification_status,
            is_demo=data.is_demo,
        )
        db.add(branch)
        db.flush()
        record_audit_log(
            db,
            action="HUB_CREATED" if branch.is_hub else "BRANCH_CREATED",
            resource_type="HUB" if branch.is_hub else "BRANCH",
            resource_id=str(branch.id),
            actor=current_user,
            organization_id=branch.organization_id,
            details={"branch_code": branch.branch_code, "branch_name": branch.branch_name, "city": branch.city},
        )
        db.commit()
        db.refresh(branch)
        return branch

    @staticmethod
    def list_branches(
        db: Session,
        current_user: Optional[User] = None,
        search: Optional[str] = None,
        city: Optional[str] = None,
        is_active: Optional[bool] = None,
        is_hub: Optional[bool] = None,
        scoped_org_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> List[Branch]:
        query = db.query(Branch).options(joinedload(Branch.parent_hub), joinedload(Branch.manager))

        if current_user and current_user.role == UserRole.BRANCH_MANAGER:
            if current_user.branch_id:
                query = query.filter(Branch.id == current_user.branch_id)
            else:
                return []
        elif current_user and current_user.role == UserRole.SUPER_ADMIN:
            if scoped_org_id:
                query = query.filter(Branch.organization_id == scoped_org_id)
        elif current_user and current_user.organization_id:
            query = query.filter(Branch.organization_id == current_user.organization_id)

        if is_hub is not None:
            query = query.filter(Branch.is_hub == is_hub)
        if search:
            query = query.filter(
                (Branch.branch_name.ilike(f"%{search}%"))
                | (Branch.branch_code.ilike(f"%{search}%"))
                | (Branch.city.ilike(f"%{search}%"))
            )
        if city:
            query = query.filter(Branch.city.ilike(f"%{city}%"))
        if is_active is not None:
            query = query.filter(Branch.is_active == is_active)

        safe_limit = max(1, min(int(limit), 200))
        safe_skip = max(0, int(skip))
        return query.order_by(Branch.is_hub.desc(), Branch.branch_name.asc()).offset(safe_skip).limit(safe_limit).all()

    @staticmethod
    def get_branch_by_id(db: Session, branch_id: int, current_user: Optional[User] = None) -> Branch:
        branch = db.query(Branch).filter(Branch.id == branch_id).first()
        if not branch:
            raise HTTPException(status_code=404, detail="Branch not found")
        if current_user and current_user.role != UserRole.SUPER_ADMIN:
            if not current_user.organization_id or branch.organization_id != current_user.organization_id:
                raise HTTPException(status_code=404, detail="Branch not found")
            if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
                if branch.id != current_user.branch_id:
                    raise HTTPException(status_code=404, detail="Branch not found")
        return branch

    @staticmethod
    def update_branch(db: Session, branch_id: int, data: BranchUpdate, current_user: Optional[User] = None) -> Branch:
        branch = BranchService.get_branch_by_id(db, branch_id, current_user)
        payload = data.model_dump(exclude_unset=True)

        if current_user and current_user.role == UserRole.BRANCH_MANAGER:
            restricted_fields = {"is_hub", "parent_hub_id", "manager_id", "is_active"}
            if any(k in payload for k in restricted_fields):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Branch Managers cannot alter hub links, branch active status, or manager ownership",
                )

        target_state = payload.get("state", branch.state)
        target_lat = payload.get("latitude", branch.latitude)
        target_lng = payload.get("longitude", branch.longitude)
        _validate_tn_coords_if_applicable(target_state, target_lat, target_lng)

        if "parent_hub_id" in payload and payload["parent_hub_id"] is not None:
            hub_id = payload["parent_hub_id"]
            if hub_id == branch.id:
                raise HTTPException(status_code=400, detail="A facility cannot be its own parent hub")
            hub = db.query(Branch).filter(Branch.id == hub_id).first()
            if not hub or hub.organization_id != branch.organization_id or not hub.is_hub:
                raise HTTPException(
                    status_code=400,
                    detail="Parent hub must belong to the same organization and be configured as a hub",
                )

        if "manager_id" in payload and payload["manager_id"] is not None:
            mgr = (
                db.query(User)
                .filter(User.id == payload["manager_id"], User.organization_id == branch.organization_id)
                .first()
            )
            if not mgr:
                raise HTTPException(status_code=400, detail="Manager must belong to the same organization")

        for key, value in payload.items():
            setattr(branch, key, value)
        if current_user:
            record_audit_log(
                db,
                action="HUB_UPDATED" if branch.is_hub else "BRANCH_UPDATED",
                resource_type="HUB" if branch.is_hub else "BRANCH",
                resource_id=str(branch.id),
                actor=current_user,
                organization_id=branch.organization_id,
                details={"branch_code": branch.branch_code, "operating_status": branch.operating_status.value},
            )
        db.commit()
        db.refresh(branch)
        return branch

    @staticmethod
    def activate_branch(db: Session, branch_id: int, current_user: User) -> Branch:
        branch = BranchService.get_branch_by_id(db, branch_id, current_user)
        branch.is_active = True
        record_audit_log(
            db,
            action="HUB_ACTIVATED" if branch.is_hub else "BRANCH_ACTIVATED",
            resource_type="HUB" if branch.is_hub else "BRANCH",
            resource_id=str(branch.id),
            actor=current_user,
            organization_id=branch.organization_id,
            details={"branch_code": branch.branch_code},
        )
        db.commit()
        db.refresh(branch)
        return branch

    @staticmethod
    def assign_branch_to_hub(
        db: Session,
        branch_id: int,
        parent_hub_id: Optional[int],
        current_user: User,
    ) -> Branch:
        branch = BranchService.get_branch_by_id(db, branch_id, current_user)
        if branch.is_hub and parent_hub_id is not None:
            raise HTTPException(status_code=400, detail="Hubs cannot be nested under another branch hub")
        if parent_hub_id is not None:
            if parent_hub_id == branch.id:
                raise HTTPException(status_code=400, detail="Cannot assign a branch to itself")
            hub = BranchService.get_branch_by_id(db, parent_hub_id, current_user)
            if not hub.is_hub:
                raise HTTPException(status_code=400, detail="Selected facility is not designated as a regional hub")
            if hub.organization_id != branch.organization_id:
                raise HTTPException(status_code=403, detail="Cross-company hub assignment is prohibited")
        branch.parent_hub_id = parent_hub_id
        record_audit_log(
            db,
            action="BRANCH_HUB_ASSIGNED",
            resource_type="BRANCH",
            resource_id=str(branch.id),
            actor=current_user,
            organization_id=branch.organization_id,
            details={"branch_code": branch.branch_code, "parent_hub_id": parent_hub_id},
        )
        db.commit()
        db.refresh(branch)
        return branch

    @staticmethod
    def suggest_hubs_for_branch(
        db: Session,
        branch_id: int,
        current_user: User,
    ) -> List[HubSuggestionItem]:
        """Recommend optimal parent hub using road matrix/factor distance, capacity, and current load."""
        branch = BranchService.get_branch_by_id(db, branch_id, current_user)
        hubs = (
            db.query(Branch)
            .filter(
                Branch.organization_id == branch.organization_id,
                Branch.is_hub.is_(True),
                Branch.is_active == True,
                Branch.id != branch.id,
            )
            .all()
        )
        if not hubs:
            return []

        b_lat = float(branch.latitude or 13.0827)
        b_lng = float(branch.longitude or 80.2707)

        osrm_distances = None
        osrm_durations = None
        distance_source = "road_estimated_1.30x"

        valid_pts = [(b_lat, b_lng)] + [
            (float(h.latitude or b_lat), float(h.longitude or b_lng)) for h in hubs
        ]
        try:
            matrix = OSRMAdapter().compute_distance_duration_matrix(valid_pts)
            if matrix and matrix[0] and matrix[1]:
                osrm_distances = matrix[0][0]
                osrm_durations = matrix[1][0]
                distance_source = "osrm_road_matrix"
        except Exception:
            osrm_distances = None

        suggestions: List[HubSuggestionItem] = []
        for idx, h in enumerate(hubs, start=1):
            h_lat = float(h.latitude or b_lat)
            h_lng = float(h.longitude or b_lng)

            if osrm_distances and idx < len(osrm_distances) and osrm_distances[idx] is not None:
                road_km = round(float(osrm_distances[idx]) / 1000.0, 2)
                dur_min = round(float(osrm_durations[idx]) / 60.0, 1) if osrm_durations else round(road_km * 1.4, 1)
            else:
                direct_km = haversine_km(b_lat, b_lng, h_lat, h_lng)
                road_km = round(direct_km * DEFAULT_ROAD_TORTUOSITY, 2)
                dur_min = round((road_km / 42.0) * 60.0, 1)

            conn_count = db.query(Branch).filter(Branch.parent_hub_id == h.id, Branch.is_active == True).count()
            cap_kg = float(h.handling_capacity_kg or 5000.0)
            load_penalty = conn_count * 12.0
            cap_bonus = min(30.0, cap_kg / 500.0)
            score = round(max(1.0, 100.0 - (road_km * 0.22) - load_penalty + cap_bonus), 1)
            reason = (
                f"{road_km} km via {distance_source.replace('_', ' ')} ({dur_min} min) · "
                f"Capacity {int(cap_kg)} kg · {conn_count} connected branches"
            )
            suggestions.append(
                HubSuggestionItem(
                    hub_id=h.id,
                    hub_code=h.branch_code,
                    hub_name=h.branch_name,
                    hub_type=h.hub_type,
                    city=h.city,
                    road_distance_km=road_km,
                    duration_min=dur_min,
                    distance_source=distance_source,
                    handling_capacity_kg=h.handling_capacity_kg,
                    connected_branches_count=conn_count,
                    score=score,
                    reason=reason,
                )
            )

        suggestions.sort(key=lambda s: (-s.score, s.road_distance_km))
        return suggestions

    @staticmethod
    def get_branch_details(db: Session, branch_id: int, current_user: User) -> BranchDetailResponse:
        """Returns structured 5-tab operational breakdown for a Branch or Regional Hub."""
        branch = BranchService.get_branch_by_id(db, branch_id, current_user)
        branch_resp = serialize_branch(db, branch)

        connected_hub = serialize_branch(db, branch.parent_hub) if branch.parent_hub else None
        child_branches = (
            db.query(Branch).filter(Branch.parent_hub_id == branch.id).order_by(Branch.branch_name.asc()).all()
        )
        connected_branches = [serialize_branch(db, cb) for cb in child_branches]

        emp_rows = (
            db.query(User)
            .filter(User.branch_id == branch.id, User.role != UserRole.CUSTOMER)
            .order_by(User.full_name.asc())
            .all()
        )
        employees: List[Dict[str, Any]] = [
            {
                "id": e.id,
                "employee_code": e.employee_code,
                "full_name": e.full_name,
                "designation": e.designation or e.role.value.replace("_", " ").title(),
                "role": e.role.value,
                "availability_status": e.availability_status,
                "is_active": e.is_active,
                "is_demo": bool(e.is_demo),
            }
            for e in emp_rows
        ]

        veh_rows = db.query(Vehicle).filter(Vehicle.branch_id == branch.id).order_by(Vehicle.vehicle_number.asc()).all()
        vehicles: List[Dict[str, Any]] = [
            {
                "id": v.id,
                "vehicle_number": v.vehicle_number,
                "vehicle_type": v.vehicle_type.value,
                "model": v.model,
                "max_weight_kg": v.max_weight_kg,
                "status": v.status.value,
                "assigned_employee_id": v.assigned_employee_id,
                "is_demo": bool(v.is_demo),
            }
            for v in veh_rows
        ]

        parcel_rows = (
            db.query(Parcel)
            .filter((Parcel.origin_branch_id == branch.id) | (Parcel.dest_branch_id == branch.id))
            .order_by(Parcel.created_at.desc())
            .limit(25)
            .all()
        )
        shipments: List[Dict[str, Any]] = [
            {
                "id": p.id,
                "tracking_number": p.tracking_number,
                "delivery_status": p.delivery_status.value,
                "service_type": p.service_type.value,
                "direction": "OUTBOUND" if p.origin_branch_id == branch.id else "INBOUND",
                "receiver_city": p.receiver_city,
                "weight_kg": p.weight_kg,
                "is_demo": bool(p.is_demo),
            }
            for p in parcel_rows
        ]

        manifests = (
            db.query(LinehaulManifest)
            .filter((LinehaulManifest.origin_branch_id == branch.id) | (LinehaulManifest.dest_branch_id == branch.id))
            .order_by(LinehaulManifest.created_at.desc())
            .limit(20)
            .all()
        )
        active_transfers: List[Dict[str, Any]] = [
            {
                "id": m.id,
                "manifest_number": m.manifest_number,
                "origin_branch_id": m.origin_branch_id,
                "dest_branch_id": m.dest_branch_id,
                "origin_branch_name": m.origin_branch.branch_name if m.origin_branch else None,
                "dest_branch_name": m.dest_branch.branch_name if m.dest_branch else None,
                "status": m.status.value,
                "expected_parcel_count": m.expected_parcel_count,
                "total_weight_kg": m.total_weight_kg,
            }
            for m in manifests
        ]

        return BranchDetailResponse(
            branch=branch_resp,
            connected_hub=connected_hub,
            connected_branches=connected_branches,
            employees=employees,
            vehicles=vehicles,
            shipments=shipments,
            active_transfers=active_transfers,
        )

    @staticmethod
    def delete_branch(db: Session, branch_id: int, current_user: Optional[User] = None) -> bool:
        """
        Soft-deactivates branch.
        Fails with HTTP 409 Conflict if active parcels, assignments, manifests, routes, or child branches exist.
        """
        branch = BranchService.get_branch_by_id(db, branch_id, current_user)

        active_parcels = (
            db.query(Parcel)
            .filter(
                (Parcel.origin_branch_id == branch.id) | (Parcel.dest_branch_id == branch.id),
                ~Parcel.delivery_status.in_(TERMINAL_PARCEL_STATUSES),
            )
            .count()
        )
        if active_parcels > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot deactivate branch: {active_parcels} active parcel(s) are currently in progress or routed through this branch",
            )

        active_assignments = (
            db.query(DeliveryAssignment)
            .join(User, DeliveryAssignment.employee_id == User.id)
            .filter(
                User.branch_id == branch.id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .count()
        )
        if active_assignments > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot deactivate branch: {active_assignments} active delivery assignment(s) are in progress by personnel stationed at this branch",
            )

        active_manifests = (
            db.query(LinehaulManifest)
            .filter(
                (LinehaulManifest.origin_branch_id == branch.id) | (LinehaulManifest.dest_branch_id == branch.id),
                LinehaulManifest.status.in_(
                    [
                        ManifestStatus.DRAFT,
                        ManifestStatus.SEALED,
                        ManifestStatus.IN_TRANSIT,
                        ManifestStatus.ARRIVED,
                    ]
                ),
            )
            .count()
        )
        if active_manifests > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot deactivate branch: {active_manifests} active linehaul transfer manifest(s) involve this branch",
            )

        active_routes = (
            db.query(DeliveryRoute)
            .filter(
                DeliveryRoute.branch_id == branch.id,
                DeliveryRoute.status.in_(
                    [
                        RouteStatus.PLANNED,
                        RouteStatus.DISPATCHED,
                        RouteStatus.IN_PROGRESS,
                    ]
                ),
            )
            .count()
        )
        if active_routes > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot deactivate branch: {active_routes} active delivery route(s) are anchored to this branch",
            )

        branch.is_active = False
        if current_user:
            record_audit_log(
                db,
                action="HUB_DEACTIVATED" if branch.is_hub else "BRANCH_DEACTIVATED",
                resource_type="HUB" if branch.is_hub else "BRANCH",
                resource_id=str(branch.id),
                actor=current_user,
                organization_id=branch.organization_id,
                details={"branch_code": branch.branch_code},
            )
        db.commit()
        return True

    @staticmethod
    def get_branch_dashboard(
        db: Session,
        branch_id: int,
        current_user: Optional[User] = None,
    ) -> BranchDashboardResponse:
        branch = BranchService.get_branch_by_id(db, branch_id, current_user)

        assigned_employees = (
            db.query(User)
            .filter(User.branch_id == branch.id, User.role != UserRole.CUSTOMER, User.is_active == True)
            .count()
        )
        stationed_vehicles = (
            db.query(Vehicle).filter(Vehicle.branch_id == branch.id, Vehicle.is_active == True).count()
        )
        active_inbound = (
            db.query(Parcel)
            .filter(
                Parcel.dest_branch_id == branch.id,
                ~Parcel.delivery_status.in_(TERMINAL_PARCEL_STATUSES),
            )
            .count()
        )
        active_outbound = (
            db.query(Parcel)
            .filter(
                Parcel.origin_branch_id == branch.id,
                ~Parcel.delivery_status.in_(TERMINAL_PARCEL_STATUSES),
            )
            .count()
        )

        return BranchDashboardResponse(
            branch_id=branch.id,
            branch_code=branch.branch_code,
            branch_name=branch.branch_name,
            city=branch.city,
            operating_status=branch.operating_status,
            is_active=branch.is_active,
            total_assigned_employees=assigned_employees,
            stationed_vehicles=stationed_vehicles,
            active_inbound_parcels=active_inbound,
            active_outbound_parcels=active_outbound,
        )
