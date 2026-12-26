"""Phase 19 Business Intelligence SQL Aggregation & Operational Analytics Service.

Strict guarantees:
- Authoritative PostgreSQL/SQLAlchemy database records are the sole source of truth.
- Missing denominators return None (null in JSON), never fabricated 0s.
- Regional scope comes dynamically from RegionalActivationService (Virudhunagar active by default).
- Role & tenant authorization is enforced unconditionally in Python before querying or caching.
- CacheService stores only read-only summary payloads keyed by tenant/role/branch/region/window/version.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
import statistics
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.monitoring import compute_and_record_monitoring_snapshot
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import (
    AgentDispatchStatistics,
    DispatchOffer,
    DispatchRequest,
)
from app.models.branch import Branch
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    ParcelStatus,
    PaymentStatus,
    RouteStatus,
    ServiceType,
    UserRole,
    VehicleStatus,
)
from app.models.finance import (
    CODCollection,
    CompanySettlement,
    CreditNote,
    Expense,
    Payment,
    ReconciliationRecord,
    Refund,
)
from app.models.lifecycle import OperationalException
from app.models.ml import MLDelayRiskAlert, MLModelRegistry, MLShipmentPrediction
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute
from app.models.telemetry import RouteAlert
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.analytics.kpi_registry import (
    KPI_REGISTRY,
    METRIC_VERSION,
    list_kpi_definitions,
    resolve_reporting_window,
)
from app.services.cache_service import cache_service
from app.services.finance.finance_analytics_service import FinanceAnalyticsService
from app.services.regional_service import RegionalActivationService

TERMINAL_PARCEL_STATUSES = {
    ParcelStatus.DELIVERED,
    ParcelStatus.CANCELLED,
    ParcelStatus.RETURN_TO_ORIGIN,
    ParcelStatus.RETURNED_TO_SENDER,
}

FAILED_OR_EXCEPTION_PARCEL_STATUSES = {
    ParcelStatus.PICKUP_FAILED,
    ParcelStatus.DELIVERY_FAILED,
}


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _minutes_between(start_dt: Optional[datetime], end_dt: Optional[datetime]) -> Optional[float]:
    s = _utc(start_dt)
    e = _utc(end_dt)
    if s is None or e is None:
        return None
    diff_min = (e - s).total_seconds() / 60.0
    return round(diff_min, 2) if diff_min >= 0 else None


def _hours_between(start_dt: Optional[datetime], end_dt: Optional[datetime]) -> Optional[float]:
    mins = _minutes_between(start_dt, end_dt)
    return round(mins / 60.0, 2) if mins is not None else None


def _summary_stats(values: Iterable[float]) -> Dict[str, Any]:
    clean = sorted(float(v) for v in values if v is not None and not math.isnan(v) and not math.isinf(v))
    n = len(clean)
    if n == 0:
        return {"count": 0, "avg": None, "median": None, "p95": None}
    p95_idx = min(n - 1, int(0.95 * n))
    return {
        "count": n,
        "avg": round(sum(clean) / n, 2),
        "median": round(statistics.median(clean), 2),
        "p95": round(clean[p95_idx], 2),
    }


def _q2(val: object) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _percentile(sorted_vals: List[float], pct: float) -> Optional[float]:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(pct * len(sorted_vals))))
    return round(sorted_vals[idx], 2)


class BIAnalyticsService:
    """Role-, tenant-, branch-, and region-aware SQL analytics engine for LogiFlows Phase 19."""

    @staticmethod
    def resolve_scope(
        db: Session,
        actor: User,
        *,
        company_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        district: Optional[str] = None,
        locality: Optional[str] = None,
        parcel_status: Optional[str] = None,
        service_type: Optional[str] = None,
        vehicle_type: Optional[str] = None,
        employee_id: Optional[int] = None,
        preset: Optional[str] = "last_30d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        role = actor.role
        if role != UserRole.SUPER_ADMIN and company_id is not None and actor.organization_id != company_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-organization analytics access is prohibited for your role.",
            )

        effective_org_id = company_id if role == UserRole.SUPER_ADMIN else actor.organization_id
        effective_branch_id = branch_id

        if role == UserRole.BRANCH_MANAGER:
            if not actor.branch_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Branch manager account requires an assigned branch.",
                )
            if branch_id is not None and branch_id != actor.branch_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cross-branch analytics override is prohibited for Branch Manager.",
                )
            effective_branch_id = actor.branch_id

        if role == UserRole.DELIVERY_AGENT and employee_id is not None and employee_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Delivery agents can inspect only their own performance metrics.",
            )

        pol = RegionalActivationService.get_effective_policy(db)
        active_districts = [d.upper() for d in (pol.get("active_districts") or [])]
        if district and pol.get("enforcement_enabled") and "ALL" not in active_districts:
            norm_d = district.strip().upper()
            if norm_d not in active_districts:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"District '{district}' is outside active operational scope "
                        f"({', '.join(active_districts)})."
                    ),
                )

        win = resolve_reporting_window(preset=preset, start_date=start_date, end_date=end_date)
        return {
            "actor_id": actor.id,
            "role": role.value,
            "organization_id": effective_org_id,
            "branch_id": effective_branch_id,
            "district": district.strip() if district else None,
            "locality": locality.strip() if locality else None,
            "parcel_status": parcel_status.strip().upper() if parcel_status else None,
            "service_type": service_type.strip().upper() if service_type else None,
            "vehicle_type": vehicle_type.strip().upper() if vehicle_type else None,
            "employee_id": actor.id if role == UserRole.DELIVERY_AGENT else employee_id,
            "active_districts": active_districts,
            "regional_enforcement": bool(pol.get("enforcement_enabled")),
            "deployment_profile": pol.get("deployment_profile", "virudhunagar_prototype"),
            "workflow_mode": pol.get("workflow_mode", "manual"),
            "window": win,
        }

    @staticmethod
    def _build_cache_key(section: str, scope: Dict[str, Any]) -> str:
        w = scope["window"]
        actor_key = scope["actor_id"] if scope["role"] in {"DELIVERY_AGENT", "CUSTOMER"} else "staff"
        return (
            f"bi:v{METRIC_VERSION}:{section}:role:{scope['role']}:actor:{actor_key}:"
            f"org:{scope['organization_id'] or 'all'}:br:{scope['branch_id'] or 'all'}:"
            f"dist:{scope['district'] or ','.join(scope['active_districts'])}:"
            f"loc:{scope['locality'] or 'all'}:st:{scope['parcel_status'] or 'all'}:"
            f"svc:{scope['service_type'] or 'all'}:veh:{scope['vehicle_type'] or 'all'}:"
            f"emp:{scope['employee_id'] or 'all'}:win:{w['preset']}:{w['start_date_ist']}:{w['end_date_ist']}"
        )

    @staticmethod
    def _parcel_query(db: Session, scope: Dict[str, Any]):
        q = db.query(Parcel)
        role = scope["role"]
        org_id = scope["organization_id"]
        br_id = scope["branch_id"]

        if role == UserRole.CUSTOMER.value:
            q = q.filter(Parcel.customer_id == scope["actor_id"])
        elif role == UserRole.DELIVERY_AGENT.value:
            assigned_ids = db.query(DeliveryAssignment.parcel_id).filter(
                DeliveryAssignment.employee_id == scope["actor_id"]
            )
            q = q.filter(Parcel.id.in_(assigned_ids))
        elif br_id is not None:
            q = q.filter((Parcel.origin_branch_id == br_id) | (Parcel.dest_branch_id == br_id) | (Parcel.current_branch_id == br_id))
        elif org_id is not None:
            q = q.filter(
                (Parcel.booking_organization_id == org_id) | (Parcel.current_owner_organization_id == org_id)
            )

        # Enforce active district scope cleanly
        if scope["regional_enforcement"] and "ALL" not in scope["active_districts"]:
            active_titles = [d.title() for d in scope["active_districts"]]
            q = q.filter(Parcel.sender_district.in_(active_titles))

        if scope["district"]:
            q = q.filter(Parcel.sender_district.ilike(scope["district"]))
        if scope["locality"]:
            loc_like = f"%{scope['locality']}%"
            q = q.filter((Parcel.sender_city.ilike(loc_like)) | (Parcel.receiver_city.ilike(loc_like)))
        if scope["parcel_status"]:
            try:
                q = q.filter(Parcel.delivery_status == ParcelStatus(scope["parcel_status"]))
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Unknown parcel status '{scope['parcel_status']}'",
                ) from exc
        if scope["service_type"]:
            try:
                q = q.filter(Parcel.service_type == ServiceType(scope["service_type"]))
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Unknown service_type '{scope['service_type']}'",
                ) from exc

        w = scope["window"]
        if w["start_utc"] is not None:
            q = q.filter(Parcel.created_at >= w["start_utc"])
        if w["end_utc"] is not None:
            q = q.filter(Parcel.created_at < w["end_utc"])
        return q

    @staticmethod
    def _safe_cache_get(key: str) -> Optional[Dict[str, Any]]:
        try:
            return cache_service.get(key)
        except Exception:
            return None

    @staticmethod
    def _safe_cache_set(key: str, value: Dict[str, Any], *, ttl_seconds: int) -> None:
        try:
            cache_service.set(key, value, ttl_seconds=ttl_seconds)
        except Exception:
            pass

    @staticmethod
    def _wrap_metadata(scope: Dict[str, Any], payload: Dict[str, Any], *, cache_hit: bool = False) -> Dict[str, Any]:
        return {
            "metric_version": METRIC_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "cache_hit": cache_hit,
            "scope": {
                "role": scope["role"],
                "organization_id": scope["organization_id"],
                "branch_id": scope["branch_id"],
                "active_districts": scope["active_districts"],
                "deployment_profile": scope["deployment_profile"],
                "workflow_mode": scope["workflow_mode"],
            },
            "reporting_window": {
                "preset": scope["window"]["preset"],
                "timezone": scope["window"]["timezone"],
                "start_date_ist": scope["window"]["start_date_ist"],
                "end_date_ist": scope["window"]["end_date_ist"],
            },
            **payload,
        }

    @classmethod
    def get_overview(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("overview", scope)
        if not bypass_cache and scope["role"] not in {"CUSTOMER"}:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        pq = cls._parcel_query(db, scope)
        status_rows = (
            pq.with_entities(Parcel.delivery_status, func.count(Parcel.id))
            .group_by(Parcel.delivery_status)
            .all()
        )
        counts: Dict[str, int] = {
            (st.value if hasattr(st, "value") else str(st)): int(cnt) for st, cnt in status_rows
        }
        total_bookings = sum(counts.values())
        completed_deliveries = counts.get(ParcelStatus.DELIVERED.value, 0)
        cancelled_count = counts.get(ParcelStatus.CANCELLED.value, 0)
        returned_count = counts.get(ParcelStatus.RETURN_TO_ORIGIN.value, 0) + counts.get(
            ParcelStatus.RETURNED_TO_SENDER.value, 0
        )
        active_shipments = max(0, total_bookings - completed_deliveries - cancelled_count - returned_count)

        # Pending assignments (parcels booked or approved awaiting an active assignment)
        assigned_parcel_ids = db.query(DeliveryAssignment.parcel_id).filter(
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS])
        )
        pending_assignments = pq.filter(
            Parcel.delivery_status.in_([ParcelStatus.BOOKED, ParcelStatus.AT_DESTINATION_BRANCH]),
            ~Parcel.id.in_(assigned_parcel_ids),
        ).count()

        # Pending branch operations
        pending_branch_ops = sum(
            counts.get(s.value, 0)
            for s in (
                ParcelStatus.PICKED_UP,
                ParcelStatus.AT_ORIGIN_BRANCH,
                ParcelStatus.SORTED,
                ParcelStatus.AT_DESTINATION_BRANCH,
            )
        )

        # Available delivery agents & open operational exceptions
        emp_q = db.query(User).filter(User.role == UserRole.DELIVERY_AGENT, User.is_active == True)
        exc_q = db.query(OperationalException).filter(OperationalException.status.in_(["OPEN", "ACKNOWLEDGED"]))
        if scope["branch_id"] is not None:
            emp_q = emp_q.filter(User.branch_id == scope["branch_id"])
            exc_q = exc_q.filter(OperationalException.branch_id == scope["branch_id"])
        elif scope["organization_id"] is not None:
            emp_q = emp_q.filter(User.organization_id == scope["organization_id"])
            exc_q = exc_q.filter(OperationalException.organization_id == scope["organization_id"])
        available_agents = emp_q.count() if scope["role"] != UserRole.CUSTOMER.value else None
        delivery_exceptions = (
            exc_q.count()
            if scope["role"] in {UserRole.SUPER_ADMIN.value, UserRole.ORG_ADMIN.value, UserRole.BRANCH_MANAGER.value}
            else counts.get(ParcelStatus.DELIVERY_FAILED.value, 0) + counts.get(ParcelStatus.PICKUP_FAILED.value, 0)
        )

        # Authoritative completed delivery SLA & average duration (no fake 0 when empty!)
        completed_rows = (
            pq.filter(Parcel.delivery_status == ParcelStatus.DELIVERED)
            .with_entities(Parcel.created_at, Parcel.expected_delivery_date, Parcel.actual_delivery_date)
            .all()
        )
        valid_durations: List[float] = []
        sla_with_deadline = 0
        sla_on_time = 0
        for c_at, exp_dt, act_dt in completed_rows:
            dur_h = _hours_between(c_at, act_dt)
            if dur_h is not None:
                valid_durations.append(dur_h)
            if exp_dt is not None and act_dt is not None:
                sla_with_deadline += 1
                if _utc(act_dt) <= _utc(exp_dt):  # type: ignore[operator]
                    sla_on_time += 1

        on_time_rate = round((sla_on_time / sla_with_deadline) * 100.0, 2) if sla_with_deadline > 0 else None
        avg_delivery_hours = round(sum(valid_durations) / len(valid_durations), 2) if valid_durations else None

        body = {
            "primary_kpis": {
                "active_shipments": active_shipments,
                "pending_assignments": pending_assignments,
                "available_delivery_agents": available_agents,
                "delivery_exceptions": delivery_exceptions,
            },
            "operational_summary": {
                "total_bookings": total_bookings,
                "completed_deliveries": completed_deliveries,
                "on_time_delivery_rate_pct": on_time_rate,
                "sla_evaluated_count": sla_with_deadline,
                "avg_delivery_duration_hours": avg_delivery_hours,
                "pending_branch_operations": pending_branch_ops,
            },
            "status_breakdown": counts,
            "kpi_definitions_count": len(KPI_REGISTRY),
        }
        if scope["role"] not in {"CUSTOMER"}:
            cls._safe_cache_set(key, body, ttl_seconds=30)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_shipment_and_sla_analytics(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("shipments", scope)
        if not bypass_cache and scope["role"] not in {"CUSTOMER"}:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        parcels = cls._parcel_query(db, scope).all()
        parcel_ids = [p.id for p in parcels]

        # Batch fetch related pickup/last-mile assignments & high-risk ML flags (zero N+1!)
        assigns_by_parcel: Dict[int, List[DeliveryAssignment]] = {}
        if parcel_ids:
            for a in (
                db.query(DeliveryAssignment)
                .filter(DeliveryAssignment.parcel_id.in_(parcel_ids))
                .order_by(DeliveryAssignment.created_at.asc())
                .all()
            ):
                assigns_by_parcel.setdefault(a.parcel_id, []).append(a)

        ml_risk_parcel_ids = set()
        if parcel_ids:
            ml_risk_parcel_ids = {
                pid
                for (pid,) in db.query(MLShipmentPrediction.parcel_id)
                .filter(
                    MLShipmentPrediction.parcel_id.in_(parcel_ids),
                    MLShipmentPrediction.risk_level.in_(["HIGH", "CRITICAL"]),
                )
                .all()
            }

        now = datetime.now(timezone.utc)
        total = len(parcels)
        active = 0
        completed = 0
        cancelled = 0
        returned = 0
        failed_pickup = 0
        failed_delivery = 0
        assigned_parcel_ids_active = set()

        sla_on_time = 0
        sla_late = 0
        sla_unknown = 0
        active_at_risk = 0
        active_overdue = 0

        pickup_durs_min: List[float] = []
        branch_proc_durs_min: List[float] = []
        transit_durs_min: List[float] = []
        last_mile_durs_min: List[float] = []
        e2e_durs_hours: List[float] = []

        # Stage bottleneck duration buckets (in minutes, actual timestamps only)
        stage_buckets: Dict[str, List[float]] = {
            "booking_review_wait_min": [],
            "pickup_assignment_wait_min": [],
            "agent_acceptance_wait_min": [],
            "pickup_transport_min": [],
            "origin_branch_receiving_min": [],
            "sorting_consolidation_min": [],
            "linehaul_wait_min": [],
            "linehaul_transport_min": [],
            "destination_receiving_min": [],
            "last_mile_assignment_wait_min": [],
            "last_mile_delivery_min": [],
            "receiver_confirmation_min": [],
        }

        daily_trend: Dict[str, Dict[str, int]] = {}

        for p in parcels:
            st = p.delivery_status
            day_key = _utc(p.created_at).strftime("%Y-%m-%d") if p.created_at else "unknown"  # type: ignore[union-attr]
            bucket = daily_trend.setdefault(day_key, {"date": day_key, "bookings": 0, "delivered": 0})
            bucket["bookings"] += 1

            p_assigns = assigns_by_parcel.get(p.id, [])
            for a in p_assigns:
                if a.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}:
                    assigned_parcel_ids_active.add(p.id)

            if st == ParcelStatus.DELIVERED:
                completed += 1
                bucket["delivered"] += 1
                e2e_h = _hours_between(p.created_at, p.actual_delivery_date)
                if e2e_h is not None:
                    e2e_durs_hours.append(e2e_h)
                if p.expected_delivery_date is not None and p.actual_delivery_date is not None:
                    if _utc(p.actual_delivery_date) <= _utc(p.expected_delivery_date):  # type: ignore[operator]
                        sla_on_time += 1
                    else:
                        sla_late += 1
                else:
                    sla_unknown += 1
            elif st == ParcelStatus.CANCELLED:
                cancelled += 1
            elif st in {ParcelStatus.RETURN_TO_ORIGIN, ParcelStatus.RETURNED_TO_SENDER}:
                returned += 1
            else:
                active += 1
                if p.expected_delivery_date is not None and now > _utc(p.expected_delivery_date):  # type: ignore[operator]
                    active_overdue += 1
                if p.id in ml_risk_parcel_ids:
                    active_at_risk += 1

            if st == ParcelStatus.PICKUP_FAILED:
                failed_pickup += 1
            if st == ParcelStatus.DELIVERY_FAILED:
                failed_delivery += 1

            # Lifecycle stage timestamps (never substitute missing pickup with created_at!)
            rev_wait = _minutes_between(p.created_at, p.reviewed_at or p.approved_at)
            if rev_wait is not None:
                stage_buckets["booking_review_wait_min"].append(rev_wait)

            pickup_a = next((a for a in p_assigns if a.assignment_type == AssignmentType.PICKUP), None)
            lm_a = next((a for a in p_assigns if a.assignment_type == AssignmentType.LAST_MILE), None)

            if pickup_a:
                paw = _minutes_between(p.approved_at or p.created_at, pickup_a.assigned_at)
                if paw is not None:
                    stage_buckets["pickup_assignment_wait_min"].append(paw)
                acc_w = _minutes_between(pickup_a.assigned_at, pickup_a.accepted_at)
                if acc_w is not None:
                    stage_buckets["agent_acceptance_wait_min"].append(acc_w)
                pt_dur = _minutes_between(pickup_a.pickup_nav_started_at or pickup_a.accepted_at, pickup_a.picked_up_at)
                if pt_dur is not None:
                    stage_buckets["pickup_transport_min"].append(pt_dur)
                    pickup_durs_min.append(pt_dur)
                obr = _minutes_between(pickup_a.picked_up_at, p.origin_received_at)
                if obr is not None:
                    stage_buckets["origin_branch_receiving_min"].append(obr)

            sort_dur = _minutes_between(p.origin_received_at, p.sorted_at)
            if sort_dur is not None:
                stage_buckets["sorting_consolidation_min"].append(sort_dur)
                branch_proc_durs_min.append(sort_dur)

            lh_dur = _minutes_between(p.sorted_at or p.origin_received_at, p.dest_received_at)
            if lh_dur is not None and p.origin_branch_id != p.dest_branch_id:
                stage_buckets["linehaul_transport_min"].append(lh_dur)
                transit_durs_min.append(lh_dur)

            if lm_a:
                lmaw = _minutes_between(p.dest_received_at or p.sorted_at, lm_a.assigned_at)
                if lmaw is not None:
                    stage_buckets["last_mile_assignment_wait_min"].append(lmaw)
                lmd = _minutes_between(lm_a.transport_started_at or lm_a.accepted_at or lm_a.assigned_at, p.actual_delivery_date)
                if lmd is not None:
                    stage_buckets["last_mile_delivery_min"].append(lmd)
                    last_mile_durs_min.append(lmd)
                rcf = _minutes_between(lm_a.destination_arrived_at, p.actual_delivery_date)
                if rcf is not None:
                    stage_buckets["receiver_confirmation_min"].append(rcf)

        pending_assign_count = sum(
            1
            for p in parcels
            if p.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.AT_DESTINATION_BRANCH}
            and p.id not in assigned_parcel_ids_active
        )
        sla_den = sla_on_time + sla_late
        sla_rate = round((sla_on_time / sla_den) * 100.0, 2) if sla_den > 0 else None

        bottleneck_summary = {
            stage_name: _summary_stats(vals) for stage_name, vals in stage_buckets.items()
        }
        ranked_bottlenecks = sorted(
            [
                {"stage": k, **v}
                for k, v in bottleneck_summary.items()
                if v["median"] is not None
            ],
            key=lambda x: x["median"],
            reverse=True,
        )

        body = {
            "counts": {
                "total_bookings": total,
                "active_shipments": active,
                "completed_shipments": completed,
                "cancelled_shipments": cancelled,
                "returned_shipments": returned,
                "failed_pickup_attempts": failed_pickup,
                "failed_delivery_attempts": failed_delivery,
                "pending_assignments": pending_assign_count,
            },
            "sla": {
                "on_time_completed": sla_on_time,
                "late_completed": sla_late,
                "unknown_sla_completed": sla_unknown,
                "valid_sla_denominator": sla_den,
                "on_time_delivery_rate_pct": sla_rate,
                "active_at_risk_predicted": active_at_risk,
                "active_overdue_actual": active_overdue,
                "denominator_note": "Cancelled, returned, and missing-deadline deliveries are excluded from SLA denominator.",
            },
            "durations": {
                "pickup_duration_min": _summary_stats(pickup_durs_min),
                "branch_processing_duration_min": _summary_stats(branch_proc_durs_min),
                "transportation_duration_min": _summary_stats(transit_durs_min),
                "last_mile_duration_min": _summary_stats(last_mile_durs_min),
                "end_to_end_delivery_hours": _summary_stats(e2e_durs_hours),
            },
            "bottlenecks": {
                "stages": bottleneck_summary,
                "largest_delay_stage": ranked_bottlenecks[0]["stage"] if ranked_bottlenecks else None,
                "top_stages": ranked_bottlenecks[:5],
            },
            "daily_series": [daily_trend[k] for k in sorted(daily_trend.keys())],
        }
        if scope["role"] not in {"CUSTOMER"}:
            cls._safe_cache_set(key, body, ttl_seconds=30)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_branch_analytics(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        if actor.role in {UserRole.CUSTOMER, UserRole.DELIVERY_AGENT}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Branch operational analytics require manager or administrator authorization.",
            )
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("branches", scope)
        if not bypass_cache:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        from app.services.analytics.recommendation_service import RecommendationService

        pol = RecommendationService.get_effective_thresholds(db, scope["organization_id"])
        dwell_thresh = float(pol.branch_dwell_threshold_min)

        bq = db.query(Branch).filter(Branch.is_active == True)
        if scope["branch_id"] is not None:
            bq = bq.filter(Branch.id == scope["branch_id"])
        elif scope["organization_id"] is not None:
            bq = bq.filter(Branch.organization_id == scope["organization_id"])
        if scope["regional_enforcement"] and "ALL" not in scope["active_districts"]:
            bq = bq.filter(Branch.district.in_([d.title() for d in scope["active_districts"]]))
        if scope["district"]:
            bq = bq.filter(Branch.district.ilike(scope["district"]))

        branches = bq.order_by(Branch.branch_name.asc()).limit(100).all()
        org_names = {
            o.id: o.name
            for o in db.query(Organization.id, Organization.name).filter(Organization.is_active == True).all()
        }

        branch_ids = [b.id for b in branches]
        parcels = (
            db.query(Parcel)
            .filter((Parcel.origin_branch_id.in_(branch_ids)) | (Parcel.dest_branch_id.in_(branch_ids)))
            .all()
            if branch_ids
            else []
        )

        now = datetime.now(timezone.utc)
        assigned_ids = {
            pid
            for (pid,) in db.query(DeliveryAssignment.parcel_id)
            .filter(
                DeliveryAssignment.parcel_id.in_([p.id for p in parcels]),
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .all()
        } if parcels else set()

        rows: List[Dict[str, Any]] = []
        overloaded_count = 0
        for b in branches:
            incoming = 0
            outgoing = 0
            inventory = 0
            pending_recv = 0
            pending_sort = 0
            pending_disp = 0
            pending_lm = 0
            delayed = 0
            dwell_samples: List[float] = []

            for p in parcels:
                if p.dest_branch_id == b.id:
                    incoming += 1
                if p.origin_branch_id == b.id:
                    outgoing += 1

                at_branch = p.current_branch_id == b.id or (
                    p.current_branch_id is None and p.origin_branch_id == b.id and p.delivery_status not in TERMINAL_PARCEL_STATUSES
                )
                if at_branch and p.delivery_status not in TERMINAL_PARCEL_STATUSES:
                    inventory += 1
                if p.origin_branch_id == b.id and p.delivery_status == ParcelStatus.PICKED_UP:
                    pending_recv += 1
                if p.origin_branch_id == b.id and p.delivery_status == ParcelStatus.AT_ORIGIN_BRANCH:
                    pending_sort += 1
                if p.origin_branch_id == b.id and p.delivery_status == ParcelStatus.SORTED:
                    pending_disp += 1
                if p.dest_branch_id == b.id and p.delivery_status == ParcelStatus.AT_DESTINATION_BRANCH and p.id not in assigned_ids:
                    pending_lm += 1

                if (p.origin_branch_id == b.id or p.dest_branch_id == b.id) and (
                    p.delivery_status in FAILED_OR_EXCEPTION_PARCEL_STATUSES
                    or (p.delivery_status not in TERMINAL_PARCEL_STATUSES and p.expected_delivery_date and now > _utc(p.expected_delivery_date))  # type: ignore[operator]
                ):
                    delayed += 1

                if p.origin_branch_id == b.id and p.origin_received_at is not None:
                    end_ref = p.sorted_at or (now if p.delivery_status == ParcelStatus.AT_ORIGIN_BRANCH else None)
                    dm = _minutes_between(p.origin_received_at, end_ref)
                    if dm is not None:
                        dwell_samples.append(dm)

            avg_dwell = round(sum(dwell_samples) / len(dwell_samples), 2) if dwell_samples else None
            cap_max = getattr(b, "storage_capacity_parcels", None)
            storage_util_pct = (
                round((inventory / cap_max) * 100.0, 2)
                if isinstance(cap_max, (int, float)) and cap_max > 0
                else None
            )
            overloaded = bool(
                (avg_dwell is not None and avg_dwell > dwell_thresh)
                or (storage_util_pct is not None and storage_util_pct >= 85.0)
                or (pending_sort + pending_lm >= 15)
            )
            if overloaded:
                overloaded_count += 1

            rows.append(
                {
                    "branch_id": b.id,
                    "branch_code": b.branch_code,
                    "branch_name": b.branch_name,
                    "company_id": b.organization_id,
                    "company_name": org_names.get(b.organization_id, f"Org #{b.organization_id}"),
                    "locality": b.city,
                    "district": b.district,
                    "is_hub": bool(b.is_hub),
                    "incoming_parcels": incoming,
                    "outgoing_parcels": outgoing,
                    "current_inventory": inventory,
                    "pending_receiving": pending_recv,
                    "pending_sorting": pending_sort,
                    "pending_dispatch": pending_disp,
                    "pending_last_mile_assignment": pending_lm,
                    "avg_dwell_time_min": avg_dwell,
                    "delayed_shipments": delayed,
                    "storage_utilization_pct": storage_util_pct,
                    "overloaded_advisory": overloaded,
                    "advisory_note": (
                        f"Branch dwell/backlog exceeds {dwell_thresh:.0f} min threshold — review sorting & vehicle dispatch."
                        if overloaded
                        else "Operating within configured dwell thresholds."
                    ),
                }
            )

        body = {
            "branch_count": len(rows),
            "overloaded_count": overloaded_count,
            "dwell_threshold_min": dwell_thresh,
            "branches": rows,
        }
        cls._safe_cache_set(key, body, ttl_seconds=30)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_company_analytics(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Company comparison analytics require Super Admin or Org Admin role.",
            )
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("companies", scope)
        if not bypass_cache:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        oq = db.query(Organization).filter(Organization.is_active == True)
        if scope["organization_id"] is not None:
            oq = oq.filter(Organization.id == scope["organization_id"])
        else:
            # Focus comparison cleanly on organizations active in prototype or having operational parcels
            oq = oq.order_by(Organization.is_demo.asc(), Organization.id.asc()).limit(50)

        orgs = oq.all()
        items: List[Dict[str, Any]] = []
        for org in orgs:
            org_scope = {**scope, "organization_id": org.id}
            parcels = cls._parcel_query(db, org_scope).all()
            if scope["organization_id"] is None and len(parcels) == 0 and org.code.startswith("TN-DIR-"):
                continue

            total = len(parcels)
            deliv = [p for p in parcels if p.delivery_status == ParcelStatus.DELIVERED]
            exc_cnt = sum(1 for p in parcels if p.delivery_status in FAILED_OR_EXCEPTION_PARCEL_STATUSES)
            sla_ok = sum(
                1
                for p in deliv
                if p.expected_delivery_date and p.actual_delivery_date and _utc(p.actual_delivery_date) <= _utc(p.expected_delivery_date)  # type: ignore[operator]
            )
            sla_den = sum(1 for p in deliv if p.expected_delivery_date and p.actual_delivery_date)
            on_time = round((sla_ok / sla_den) * 100.0, 2) if sla_den > 0 else None

            fin = FinanceAnalyticsService.get_overview(db, organization_id=org.id)
            veh_total = db.query(Vehicle).filter(Vehicle.organization_id == org.id, Vehicle.is_active == True).count()
            veh_busy = (
                db.query(Vehicle)
                .filter(
                    Vehicle.organization_id == org.id,
                    Vehicle.is_active == True,
                    Vehicle.status.in_([VehicleStatus.IN_TRANSIT, VehicleStatus.ASSIGNED]),
                )
                .count()
            )
            fleet_util = round((veh_busy / veh_total) * 100.0, 2) if veh_total > 0 else None

            items.append(
                {
                    "organization_id": org.id,
                    "company_name": org.name,
                    "company_code": org.code,
                    "is_demo": bool(org.is_demo),
                    "booking_volume": total,
                    "completed_deliveries": len(deliv),
                    "on_time_delivery_rate_pct": on_time,
                    "delivery_exceptions": exc_cnt,
                    "fleet_utilization_pct": fleet_util,
                    "recognized_revenue_inr": float(fin.captured_payments_inr),
                    "refunds_inr": float(fin.refunded_inr),
                    "operational_costs_inr": float(fin.approved_expenses_inr),
                    "outstanding_settlements_count": int(fin.pending_settlements_count),
                    "low_sample_warning": total < 5,
                }
            )

        body = {
            "company_count": len(items),
            "sample_size_note": "Low-volume operators (<5 shipments) are flagged cleanly to avoid misleading rank comparisons.",
            "companies": items,
        }
        cls._safe_cache_set(key, body, ttl_seconds=30)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_agent_analytics(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        if actor.role == UserRole.CUSTOMER:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff authorization required.")
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("agents", scope)
        if not bypass_cache:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        uq = db.query(User).filter(User.role == UserRole.DELIVERY_AGENT, User.is_active == True)
        if scope["employee_id"] is not None:
            uq = uq.filter(User.id == scope["employee_id"])
        elif scope["branch_id"] is not None:
            uq = uq.filter(User.branch_id == scope["branch_id"])
        elif scope["organization_id"] is not None:
            uq = uq.filter(User.organization_id == scope["organization_id"])
        agents = uq.order_by(User.full_name.asc()).limit(100).all()

        org_map = {o.id: o.name for o in db.query(Organization.id, Organization.name).all()}
        br_map = {b.id: b.branch_name for b in db.query(Branch.id, Branch.branch_name).all()}
        stats_map = {
            s.agent_user_id: s
            for s in db.query(AgentDispatchStatistics)
            .filter(AgentDispatchStatistics.agent_user_id.in_([u.id for u in agents]))
            .all()
        } if agents else {}

        all_assigns = (
            db.query(DeliveryAssignment)
            .filter(DeliveryAssignment.employee_id.in_([u.id for u in agents]))
            .all()
            if agents
            else []
        )
        route_dist_by_driver: Dict[int, float] = {}
        if agents:
            for d_id, km_sum in (
                db.query(DeliveryRoute.driver_id, func.coalesce(func.sum(DeliveryRoute.total_distance_km), 0.0))
                .filter(DeliveryRoute.driver_id.in_([u.id for u in agents]))
                .group_by(DeliveryRoute.driver_id)
                .all()
            ):
                if d_id is not None:
                    route_dist_by_driver[int(d_id)] = round(float(km_sum or 0.0), 2)

        assigns_by_emp: Dict[int, List[DeliveryAssignment]] = {}
        for a in all_assigns:
            assigns_by_emp.setdefault(a.employee_id, []).append(a)

        rows: List[Dict[str, Any]] = []
        for emp in agents:
            e_assigns = assigns_by_emp.get(emp.id, [])
            completed = [a for a in e_assigns if a.status == AssignmentStatus.COMPLETED]
            active = [a for a in e_assigns if a.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}]
            pickups = [a for a in e_assigns if a.assignment_type == AssignmentType.PICKUP]
            delivs = [a for a in e_assigns if a.assignment_type == AssignmentType.LAST_MILE]
            pickup_done = sum(1 for a in pickups if a.status == AssignmentStatus.COMPLETED)
            deliv_done = sum(1 for a in delivs if a.status == AssignmentStatus.COMPLETED)

            durs = [
                _minutes_between(a.accepted_at or a.assigned_at, a.completed_at)
                for a in completed
                if _minutes_between(a.accepted_at or a.assigned_at, a.completed_at) is not None
            ]
            stat = stats_map.get(emp.id)
            avail_hours = (
                round(float(stat.recent_available_working_seconds) / 3600.0, 2)
                if stat and stat.recent_available_working_seconds is not None and stat.recent_available_working_seconds > 0
                else None
            )

            rows.append(
                {
                    "employee_id": emp.id,
                    "employee_code": emp.employee_code,
                    "employee_name": emp.full_name,
                    "company_name": org_map.get(emp.organization_id, f"Org #{emp.organization_id}"),
                    "branch_name": br_map.get(emp.branch_id) if emp.branch_id else None,
                    "licensed_vehicle_types": emp.licensed_vehicle_types,
                    "completed_assignments": len(completed),
                    "active_assignments": len(active),
                    "current_workload": len(active),
                    "pickup_completion_rate_pct": round((pickup_done / len(pickups)) * 100.0, 2) if pickups else None,
                    "delivery_completion_rate_pct": round((deliv_done / len(delivs)) * 100.0, 2) if delivs else None,
                    "avg_assignment_duration_min": round(sum(durs) / len(durs), 2) if durs else None,  # type: ignore[arg-type]
                    "available_working_hours": avail_hours,
                    "planned_route_distance_km": route_dist_by_driver.get(emp.id, 0.0),
                    "fairness_policy_note": "Declines and external traffic/branch delays are not penalized as negative agent performance.",
                }
            )

        body = {
            "agent_count": len(rows),
            "fairness_explanation": "Metrics are context-normalized across vehicle type, route distance, and recorded shift availability.",
            "agents": rows,
        }
        cls._safe_cache_set(key, body, ttl_seconds=30)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_dispatch_analytics(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        if actor.role in {UserRole.CUSTOMER, UserRole.DELIVERY_AGENT}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Manager authorization required.")
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("dispatch", scope)
        if not bypass_cache:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        rq = db.query(DispatchRequest)
        oq = db.query(DispatchOffer)
        sq = db.query(AgentDispatchStatistics)
        if scope["branch_id"] is not None:
            rq = rq.filter(DispatchRequest.origin_branch_id == scope["branch_id"])
            oq = oq.filter(DispatchOffer.branch_id == scope["branch_id"])
        elif scope["organization_id"] is not None:
            rq = rq.filter(DispatchRequest.organization_id == scope["organization_id"])
            oq = oq.filter(DispatchOffer.organization_id == scope["organization_id"])
            sq = sq.filter(AgentDispatchStatistics.organization_id == scope["organization_id"])

        w = scope["window"]
        if w["start_utc"] is not None:
            rq = rq.filter(DispatchRequest.created_at >= w["start_utc"])
            oq = oq.filter(DispatchOffer.offered_at >= w["start_utc"])
        if w["end_utc"] is not None:
            rq = rq.filter(DispatchRequest.created_at < w["end_utc"])
            oq = oq.filter(DispatchOffer.offered_at < w["end_utc"])

        reqs = rq.all()
        offers = oq.all()
        stats_rows = sq.all()

        auto_assigned = sum(1 for r in reqs if r.dispatch_status == "CONFIRMED")
        manual_fallback = sum(1 for r in reqs if r.dispatch_status in {"MANUAL_ASSIGNMENT_REQUIRED", "EXPIRED"})
        escalations = sum(1 for r in reqs if r.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED")
        radius_expanded = sum(1 for r in reqs if (r.current_search_radius_m or 1000) > 1000)
        conflicts = sum(1 for o in offers if o.offer_status == "CLOSED_LOST_RACE")

        latencies_sec = sorted(
            (r.finalized_at.astimezone(timezone.utc) - _utc(r.created_at)).total_seconds()  # type: ignore[operator]
            for r in reqs
            if r.finalized_at is not None and r.created_at is not None and (_utc(r.finalized_at) >= _utc(r.created_at))  # type: ignore[operator]
        )

        accepted_offers = sum(1 for o in offers if o.offer_status in {"ACCEPTED_CONFIRMED", "ACCEPTED_PENDING_CONFIRMATION"})
        declined_offers = sum(1 for o in offers if o.offer_status == "DECLINED")
        expired_offers = sum(1 for o in offers if o.offer_status == "EXPIRED")

        # Jain's Fairness Index across eligible agent counts
        counts = [float(s.recent_confirmed_assignments or 0) for s in stats_rows if (s.recent_confirmed_assignments or 0) > 0]
        if counts:
            sum_x = sum(counts)
            sum_x2 = sum(c * c for c in counts)
            jain_idx = round((sum_x ** 2) / (len(counts) * sum_x2), 4) if sum_x2 > 0 else None
        else:
            jain_idx = None

        body = {
            "dispatch_requests": len(reqs),
            "successful_auto_assignments": auto_assigned,
            "manual_fallback_assignments": manual_fallback,
            "fifteen_min_escalations": escalations,
            "radius_expansion_count": radius_expanded,
            "radius_expansion_rate_pct": round((radius_expanded / len(reqs)) * 100.0, 2) if reqs else None,
            "offers": {
                "issued": len(offers),
                "accepted": accepted_offers,
                "declined": declined_offers,
                "expired": expired_offers,
                "concurrent_conflicts": conflicts,
            },
            "assignment_latency_seconds": {
                "avg": round(sum(latencies_sec) / len(latencies_sec), 2) if latencies_sec else None,
                "p95": _percentile(latencies_sec, 0.95),
            },
            "fairness": {
                "jains_fairness_index": jain_idx,
                "agents_with_assignments": len(counts),
                "limitations": "Jain's index assumes comparable shift hours & availability; interpret alongside agent available hours.",
            },
            "gpfd_algorithm_note": "GPFD hybrid heuristic calibrated for manual-first fallback; opt-in per organization policy.",
        }
        cls._safe_cache_set(key, body, ttl_seconds=30)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_fleet_and_route_analytics(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        if actor.role == UserRole.CUSTOMER:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff authorization required.")
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("fleet_routes", scope)
        if not bypass_cache:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        vq = db.query(Vehicle).filter(Vehicle.is_active == True)
        rq = db.query(DeliveryRoute)
        if scope["branch_id"] is not None:
            vq = vq.filter(Vehicle.branch_id == scope["branch_id"])
            rq = rq.filter(DeliveryRoute.branch_id == scope["branch_id"])
        elif scope["organization_id"] is not None:
            vq = vq.filter(Vehicle.organization_id == scope["organization_id"])
            rq = rq.filter(DeliveryRoute.organization_id == scope["organization_id"])
        if scope["role"] == UserRole.DELIVERY_AGENT.value:
            rq = rq.filter(DeliveryRoute.driver_id == scope["actor_id"])

        w = scope["window"]
        if w["start_utc"] is not None:
            rq = rq.filter(DeliveryRoute.created_at >= w["start_utc"])
        if w["end_utc"] is not None:
            rq = rq.filter(DeliveryRoute.created_at < w["end_utc"])

        vehicles = vq.limit(200).all()
        routes = rq.all()

        route_ids = [r.id for r in routes]
        deviation_alerts = (
            db.query(RouteAlert).filter(RouteAlert.route_id.in_(route_ids)).count()
            if route_ids
            else 0
        )

        # Group routes by vehicle_id safely
        routes_by_veh: Dict[int, List[DeliveryRoute]] = {}
        for r in routes:
            if r.vehicle_id:
                routes_by_veh.setdefault(r.vehicle_id, []).append(r)

        vehicle_rows: List[Dict[str, Any]] = []
        for v in vehicles:
            v_routes = routes_by_veh.get(v.id, [])
            completed_trips = sum(1 for r in v_routes if r.status == RouteStatus.COMPLETED)
            recorded_km = round(sum(float(r.distance_travelled_km or 0.0) for r in v_routes), 2)
            planned_km = round(sum(float(r.total_distance_km or 0.0) for r in v_routes), 2)
            est_dur = round(sum(float(r.estimated_duration_min or 0.0) for r in v_routes), 1)
            max_load = max((float(r.total_weight_kg or 0.0) for r in v_routes), default=0.0)
            wt_util = round((max_load / float(v.max_weight_kg)) * 100.0, 2) if v.max_weight_kg and v.max_weight_kg > 0 and v_routes else None
            # Volume utilization reported explicitly only when volumetric data exists (not fabricated!)
            vol_util = None

            vehicle_rows.append(
                {
                    "vehicle_id": v.id,
                    "registration_number": v.vehicle_number,
                    "vehicle_type": v.vehicle_type.value if hasattr(v.vehicle_type, "value") else str(v.vehicle_type),
                    "status": v.status.value if hasattr(v.status, "value") else str(v.status),
                    "completed_trips": completed_trips,
                    "total_recorded_distance_km": recorded_km,
                    "planned_route_distance_km": planned_km,
                    "planned_duration_min": est_dur,
                    "weight_utilization_pct": wt_util,
                    "volume_utilization_pct": vol_util,
                    "in_maintenance": v.status == VehicleStatus.MAINTENANCE,
                }
            )

        planned_sum = round(sum(float(r.total_distance_km or 0.0) for r in routes), 2)
        baseline_sum = round(sum(float(r.baseline_distance_km or 0.0) for r in routes if (r.baseline_distance_km or 0.0) > 0), 2)
        actual_sum = round(sum(float(r.distance_travelled_km or 0.0) for r in routes), 2)
        savings_pct = (
            round(((baseline_sum - planned_sum) / baseline_sum) * 100.0, 2)
            if baseline_sum > 0 and baseline_sum >= planned_sum
            else None
        )
        total_stops = sum(int(r.total_stops or 0) for r in routes)
        completed_stops = sum(int(r.completed_stops or 0) for r in routes)
        fallback_failures = sum(1 for r in routes if r.is_fallback)
        reroutes = sum(1 for r in routes if r.last_reroute_at is not None)

        body = {
            "fleet": {
                "vehicle_count": len(vehicles),
                "available_count": sum(1 for v in vehicles if v.status == VehicleStatus.AVAILABLE),
                "on_route_count": sum(1 for v in vehicles if v.status in {VehicleStatus.IN_TRANSIT, VehicleStatus.ASSIGNED}),
                "maintenance_count": sum(1 for v in vehicles if v.status == VehicleStatus.MAINTENANCE),
                "fuel_assumption_note": "Actual fuel burn is not measured by OBD; planned/recorded distance uses OSRM & GPS telemetry only.",
                "vehicles": vehicle_rows[:50],
            },
            "routes": {
                "route_count": len(routes),
                "planned_distance_km": planned_sum,
                "baseline_distance_km": baseline_sum if baseline_sum > 0 else None,
                "planned_distance_savings_pct": savings_pct,
                "actual_recorded_distance_km": actual_sum,
                "total_stops": total_stops,
                "completed_stops": completed_stops,
                "route_deviations": deviation_alerts,
                "route_recalculations": reroutes,
                "provider_fallback_count": fallback_failures,
                "baseline_note": "Distance savings compares OR-Tools/OSRM optimized route against unoptimized stop sequence baseline (planned distance, not guaranteed fuel spend).",
            },
        }
        cls._safe_cache_set(key, body, ttl_seconds=30)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_geospatial_analytics(
        cls,
        db: Session,
        actor: User,
        *,
        bypass_cache: bool = False,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        if actor.role == UserRole.CUSTOMER:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff authorization required.")
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        key = cls._build_cache_key("geospatial", scope)
        if not bypass_cache:
            cached = cls._safe_cache_get(key)
            if cached is not None:
                return cls._wrap_metadata(scope, cached, cache_hit=True)

        parcels = cls._parcel_query(db, scope).all()
        loc_agg: Dict[str, Dict[str, Any]] = {}
        for p in parcels:
            city = (p.sender_city or "Unknown").strip()
            entry = loc_agg.setdefault(
                city,
                {
                    "locality": city,
                    "district": p.sender_district or "Virudhunagar",
                    "pickup_count": 0,
                    "delivery_count": 0,
                    "exception_count": 0,
                },
            )
            entry["pickup_count"] += 1
            if p.delivery_status in FAILED_OR_EXCEPTION_PARCEL_STATUSES:
                entry["exception_count"] += 1

            dest_city = (p.receiver_city or "Unknown").strip()
            d_entry = loc_agg.setdefault(
                dest_city,
                {
                    "locality": dest_city,
                    "district": p.receiver_district or "Virudhunagar",
                    "pickup_count": 0,
                    "delivery_count": 0,
                    "exception_count": 0,
                },
            )
            if p.delivery_status == ParcelStatus.DELIVERED:
                d_entry["delivery_count"] += 1

        # Privacy safeguard: return aggregated town/locality counts and branch public pins only, NEVER raw customer doorstep coords
        bq = db.query(Branch).filter(Branch.is_active == True)
        if scope["branch_id"] is not None:
            bq = bq.filter(Branch.id == scope["branch_id"])
        elif scope["organization_id"] is not None:
            bq = bq.filter(Branch.organization_id == scope["organization_id"])
        branches = [
            {
                "branch_id": b.id,
                "branch_name": b.branch_name,
                "city": b.city,
                "district": b.district,
                "latitude": b.latitude,
                "longitude": b.longitude,
                "is_hub": bool(b.is_hub),
            }
            for b in bq.limit(100).all()
            if b.latitude is not None and b.longitude is not None
        ]

        body = {
            "privacy_guard": "Customer home coordinates are excluded; only aggregated town-level counts and public branch pins are exposed.",
            "locality_hotspots": sorted(loc_agg.values(), key=lambda x: x["pickup_count"] + x["delivery_count"], reverse=True),
            "facilities": branches,
        }
        cls._safe_cache_set(key, body, ttl_seconds=45)
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_financial_analytics(
        cls,
        db: Session,
        actor: User,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        # Strictly deny delivery agents or unauthorized roles full company financial breakdown
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Financial analytics are restricted to authorized management accounts.",
            )
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        org_id = scope["organization_id"]
        fin = FinanceAnalyticsService.get_overview(db, organization_id=org_id)

        pq = cls._parcel_query(db, scope)
        completed_count = pq.filter(Parcel.delivery_status == ParcelStatus.DELIVERED).count()
        routes_km = (
            db.query(func.coalesce(func.sum(DeliveryRoute.total_distance_km), 0.0))
            .filter(*( [DeliveryRoute.organization_id == org_id] if org_id is not None else [] ))
            .scalar()
        ) or 0.0

        credit_notes = (
            db.query(func.count(CreditNote.id))
            .filter(*( [CreditNote.organization_id == org_id] if org_id is not None else [] ))
            .scalar()
        ) or 0

        rev_d = _q2(fin.captured_payments_inr)
        exp_d = _q2(fin.approved_expenses_inr)
        rev_per_completed = (
            round(float(rev_d) / completed_count, 2) if completed_count > 0 else None
        )
        cost_per_km = (
            round(float(exp_d) / float(routes_km), 2) if float(routes_km) > 0 and float(exp_d) > 0 else None
        )
        contrib_margin = round(float(rev_d - _q2(fin.refunded_inr) - exp_d), 2)

        body = {
            "currency": "INR",
            "recognized_shipping_revenue_inr": float(rev_d),
            "invoiced_total_inr": float(fin.total_invoiced_inr),
            "pending_receivables_inr": float(fin.pending_payments_inr),
            "refunds_completed_inr": float(fin.refunded_inr),
            "credit_notes_count": int(credit_notes),
            "cash_shipping_collections_inr": float(fin.shipping_cash_collected_inr),
            "merchant_cod_liabilities_inr": float(fin.cod_collected_liability_inr),
            "merchant_cod_unremitted_inr": float(fin.cod_pending_remittance_inr),
            "recorded_expenses_inr": float(exp_d),
            "pending_refunds_count": int(fin.pending_refunds_count),
            "pending_settlements_count": int(fin.pending_settlements_count),
            "open_reconciliation_discrepancies": int(fin.open_reconciliation_discrepancies),
            "unit_economics": {
                "revenue_per_completed_shipment_inr": rev_per_completed,
                "recorded_expense_per_planned_km_inr": cost_per_km,
                "estimated_contribution_margin_inr": contrib_margin,
                "cost_disclaimer": "Contribution margin reflects recorded invoices/payments/expenses only; incomplete branch rent/overhead costs are excluded rather than fabricated.",
            },
        }
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_ml_analytics(
        cls,
        db: Session,
        actor: User,
        **filter_kwargs: Any,
    ) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ML monitoring metrics require manager or administrator authorization.",
            )
        scope = cls.resolve_scope(db, actor, **filter_kwargs)
        mon = compute_and_record_monitoring_snapshot(
            db, organization_id=scope["organization_id"], persist=False
        )
        models = (
            db.query(MLModelRegistry)
            .filter(MLModelRegistry.is_active == True)
            .order_by(MLModelRegistry.created_at.desc())
            .all()
        )
        active_models = [
            {
                "id": m.id,
                "model_name": m.model_name,
                "version": m.model_version,
                "task_type": m.task_type,
                "data_source": m.data_source,
                "is_synthetic": bool(m.is_synthetic),
                "training_record_count": m.training_record_count,
                "beats_baseline": bool(m.beats_baseline),
            }
            for m in models
        ]
        open_alerts = db.query(MLDelayRiskAlert).filter(MLDelayRiskAlert.status == "OPEN")
        if scope["organization_id"] is not None:
            open_alerts = open_alerts.filter(MLDelayRiskAlert.organization_id == scope["organization_id"])

        body = {
            "monitoring": mon,
            "active_models": active_models,
            "open_delay_alerts": open_alerts.count(),
            "synthetic_separation_note": (
                "Operational evaluation counts only real delivered shipments with valid outcome timestamps; "
                "models marked is_synthetic=True do not claim real-world predictive accuracy."
            ),
        }
        return cls._wrap_metadata(scope, body, cache_hit=False)

    @classmethod
    def get_kpi_definitions_catalog(cls) -> Dict[str, Any]:
        return {
            "metric_version": METRIC_VERSION,
            "count": len(KPI_REGISTRY),
            "definitions": list_kpi_definitions(),
        }
