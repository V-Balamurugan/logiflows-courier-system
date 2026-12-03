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

        all_parcels = parcel_q.all()
        total_parcels = len(all_parcels)
        delivered_count = sum(1 for p in all_parcels if p.delivery_status == ParcelStatus.DELIVERED)
        failed_count = sum(1 for p in all_parcels if p.delivery_status == ParcelStatus.DELIVERY_FAILED)
        pending_count = total_parcels - delivered_count - failed_count

        active_employees = emp_q.filter(User.is_active == True).count()
        total_vehicles = veh_q.filter(Vehicle.is_active == True).count()
        available_vehicles = veh_q.filter(Vehicle.status == VehicleStatus.AVAILABLE).count()
        total_branches = branch_q.filter(Branch.is_hub.is_(False)).count()
        total_hubs = branch_q.filter(Branch.is_hub.is_(True)).count()
        active_routes = route_q.count()

        success_rate = round((delivered_count / total_parcels * 100), 1) if total_parcels > 0 else 100.0

        # Status breakdown
        counts_dict: Dict[str, int] = {}
        for p in all_parcels:
            s_val = p.delivery_status.value
            counts_dict[s_val] = counts_dict.get(s_val, 0) + 1

        status_breakdown = [
            StatusCount(status=k, count=v) for k, v in counts_dict.items()
        ]

        # Branch performance (single GROUP BY batch instead of N+1 loop across 2,292+ branches)
        branch_metrics = []
        if role in [UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN]:
            orig_counts: Dict[int, int] = {
                bid: int(cnt)
                for bid, cnt in db.query(Parcel.origin_branch_id, func.count(Parcel.id))
                .group_by(Parcel.origin_branch_id)
                .all()
                if bid is not None
            }
            dest_counts: Dict[int, int] = {
                bid: int(cnt)
                for bid, cnt in db.query(Parcel.dest_branch_id, func.count(Parcel.id))
                .group_by(Parcel.dest_branch_id)
                .all()
                if bid is not None
            }
            deliv_counts: Dict[int, int] = {
                bid: int(cnt)
                for bid, cnt in db.query(Parcel.dest_branch_id, func.count(Parcel.id))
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

        return DashboardStatsResponse(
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

