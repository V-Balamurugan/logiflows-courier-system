from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models.parcel import Parcel
from app.models.user import User
from app.models.branch import Branch
from app.models.vehicle import Vehicle
from app.models.assignment import DeliveryAssignment
from app.models.route import DeliveryRoute
from app.models.enums import ParcelStatus, UserRole, VehicleStatus, AssignmentStatus, RouteStatus
from app.schemas.analytics import DashboardStatsResponse, StatusCount, BranchMetric


class AnalyticsService:
    @staticmethod
    def get_dashboard_stats(
        db: Session,
        current_user: User,
        scoped_org_id: Optional[int] = None,
        branch_id: Optional[int] = None,
    ) -> DashboardStatsResponse:
        role = current_user.role
        effective_org_id = scoped_org_id if role == UserRole.SUPER_ADMIN else current_user.organization_id
        from app.services.cache_service import cache_service

        cache_key = (
            f"tenant:{effective_org_id or 'global'}:role:{role.value}:"
            f"branch:{branch_id or getattr(current_user, 'branch_id', 0) or 0}:dashboard_stats"
        )
        if role in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            cached = cache_service.get(cache_key)
            if cached is not None:
                return DashboardStatsResponse(**cached)

        parcel_q = db.query(Parcel)
        emp_q = db.query(User).filter(User.role.in_([UserRole.ORG_ADMIN, UserRole.DELIVERY_AGENT, UserRole.BRANCH_MANAGER]))
        veh_q = db.query(Vehicle)
        branch_q = db.query(Branch).filter(Branch.is_active == True)
        route_q = db.query(DeliveryRoute).filter(
            DeliveryRoute.status.in_([RouteStatus.PLANNED, RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS])
        )

        if role == UserRole.CUSTOMER:
            parcel_q = parcel_q.filter(Parcel.customer_id == current_user.id)
        elif role == UserRole.DELIVERY_AGENT:
            agent_assignments = db.query(DeliveryAssignment.parcel_id).filter(
                DeliveryAssignment.employee_id == current_user.id
            ).subquery()
            parcel_q = parcel_q.filter(Parcel.id.in_(agent_assignments))
            if effective_org_id:
                emp_q = emp_q.filter(User.organization_id == effective_org_id)
                veh_q = veh_q.filter(Vehicle.organization_id == effective_org_id)
                branch_q = branch_q.filter(Branch.organization_id == effective_org_id)
                route_q = route_q.filter(DeliveryRoute.organization_id == effective_org_id)
        elif role == UserRole.BRANCH_MANAGER:
            parcel_q = parcel_q.filter(
                (Parcel.origin_branch_id == current_user.branch_id) |
                (Parcel.dest_branch_id == current_user.branch_id)
            )
            emp_q = emp_q.filter(User.branch_id == current_user.branch_id)
            veh_q = veh_q.filter(Vehicle.branch_id == current_user.branch_id)
            branch_q = branch_q.filter(Branch.id == current_user.branch_id)
            route_q = route_q.filter(DeliveryRoute.branch_id == current_user.branch_id)
        elif effective_org_id:
            org_branch_ids = [b.id for b in db.query(Branch.id).filter(Branch.organization_id == effective_org_id).all()]
            if org_branch_ids:
                parcel_q = parcel_q.filter(
                    (Parcel.origin_branch_id.in_(org_branch_ids)) |
                    (Parcel.dest_branch_id.in_(org_branch_ids))
                )
            else:
                parcel_q = parcel_q.filter(Parcel.id == -1)
            emp_q = emp_q.filter(User.organization_id == effective_org_id)
            veh_q = veh_q.filter(Vehicle.organization_id == effective_org_id)
            branch_q = branch_q.filter(Branch.organization_id == effective_org_id)
            route_q = route_q.filter(DeliveryRoute.organization_id == effective_org_id)

        if branch_id and role in (UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN):
            parcel_q = parcel_q.filter(
                (Parcel.origin_branch_id == branch_id) | (Parcel.dest_branch_id == branch_id)
            )
            emp_q = emp_q.filter(User.branch_id == branch_id)
            veh_q = veh_q.filter(Vehicle.branch_id == branch_id)
            route_q = route_q.filter(DeliveryRoute.branch_id == branch_id)

        # SQL GROUP BY status aggregation instead of loading all Parcel ORM rows into Python memory
        status_rows = (
            parcel_q.with_entities(Parcel.delivery_status, func.count(Parcel.id))
            .group_by(Parcel.delivery_status)
            .all()
        )
        counts_dict: Dict[str, int] = {
            st.value if hasattr(st, "value") else str(st): int(cnt) for st, cnt in status_rows
        }
        total_parcels = sum(counts_dict.values())
        delivered_count = counts_dict.get(ParcelStatus.DELIVERED.value, 0)
        failed_count = counts_dict.get(ParcelStatus.DELIVERY_FAILED.value, 0)
        pending_count = total_parcels - delivered_count - failed_count

        active_employees = emp_q.filter(User.is_active == True).count()
        veh_rows = veh_q.filter(Vehicle.is_active == True).with_entities(Vehicle.status, func.count(Vehicle.id)).group_by(Vehicle.status).all()
        total_vehicles = sum(int(c) for _, c in veh_rows)
        available_vehicles = sum(int(c) for st, c in veh_rows if st == VehicleStatus.AVAILABLE)
        br_rows = branch_q.with_entities(Branch.is_hub, func.count(Branch.id)).group_by(Branch.is_hub).all()
        total_branches = sum(int(c) for is_h, c in br_rows if not is_h)
        total_hubs = sum(int(c) for is_h, c in br_rows if is_h)
        active_routes = route_q.count()

        success_rate = round((delivered_count / total_parcels * 100), 1) if total_parcels > 0 else 100.0
        status_breakdown = [StatusCount(status=k, count=v) for k, v in counts_dict.items()]

        # Branch performance (single GROUP BY batch instead of N+1 loop across 2,292+ branches)
        branch_metrics = []
        if role in [UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN]:
            orig_counts: Dict[int, int] = {
                bid: int(cnt)
                for bid, cnt in parcel_q.with_entities(Parcel.origin_branch_id, func.count(Parcel.id))
                .group_by(Parcel.origin_branch_id)
                .all()
                if bid is not None
            }
            dest_counts: Dict[int, int] = {
                bid: int(cnt)
                for bid, cnt in parcel_q.with_entities(Parcel.dest_branch_id, func.count(Parcel.id))
                .group_by(Parcel.dest_branch_id)
                .all()
                if bid is not None
            }
            deliv_counts: Dict[int, int] = {
                bid: int(cnt)
                for bid, cnt in parcel_q.with_entities(Parcel.dest_branch_id, func.count(Parcel.id))
                .filter(Parcel.delivery_status == ParcelStatus.DELIVERED)
                .group_by(Parcel.dest_branch_id)
                .all()
                if bid is not None
            }
            active_branch_ids = set(orig_counts.keys()) | set(dest_counts.keys())

            b_query = db.query(Branch)
            if effective_org_id:
                b_query = b_query.filter(Branch.organization_id == effective_org_id)
            elif active_branch_ids:
                b_query = b_query.filter(Branch.id.in_(active_branch_ids))
            else:
                b_query = b_query.limit(25)

            for b in b_query.limit(50).all():
                handled = orig_counts.get(b.id, 0) + dest_counts.get(b.id, 0)
                deliv = deliv_counts.get(b.id, 0)
                branch_metrics.append(
                    BranchMetric(
                        branch_id=b.id,
                        branch_name=b.branch_name,
                        branch_code=b.branch_code,
                        parcels_handled=handled,
                        deliveries_completed=deliv,
                    )
                )

        resp = DashboardStatsResponse(
            role=role.value,
            organization_id=effective_org_id,
            total_parcels=total_parcels,
            pending_deliveries=max(0, pending_count),
            delivered_parcels=delivered_count,
            failed_deliveries=failed_count,
            active_employees=active_employees,
            available_vehicles=available_vehicles,
            total_branches=total_branches,
            total_hubs=total_hubs,
            total_vehicles=total_vehicles,
            active_routes=active_routes,
            delivery_success_rate=success_rate,
            status_breakdown=status_breakdown,
            branch_performance=branch_metrics
        )
        if role in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            cache_service.set(cache_key, resp.model_dump(mode="json"), ttl_seconds=15)
        return resp

