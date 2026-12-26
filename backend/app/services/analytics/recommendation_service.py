"""Phase 19 Advisory Operational Decision-Support Engine & Configurable Threshold Policy Service."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.analytics_bi import AnalyticsThresholdPolicy, OperationalRecommendation
from app.models.enums import UserRole
from app.models.finance import ReconciliationRecord
from app.models.ml import MLDelayRiskAlert
from app.models.reliability import PlatformBackgroundJob
from app.models.route import DeliveryRoute
from app.models.user import User
from app.services.analytics.bi_analytics_service import BIAnalyticsService
from app.services.audit_service import record_audit_log


def _utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class RecommendationService:
    """
    Produces explainable, deduplicated, strictly advisory operational recommendations.
    Never modifies parcel custody, financial ledger entries, or employee disciplinary state.
    """

    @staticmethod
    def get_effective_thresholds(
        db: Session,
        organization_id: Optional[int] = None,
        district_code: Optional[str] = "VIRUDHUNAGAR",
    ) -> AnalyticsThresholdPolicy:
        norm_dist = district_code.strip().upper() if district_code else None
        if organization_id is not None:
            pol = (
                db.query(AnalyticsThresholdPolicy)
                .filter(
                    AnalyticsThresholdPolicy.organization_id == organization_id,
                    AnalyticsThresholdPolicy.district_code == norm_dist,
                )
                .first()
                or db.query(AnalyticsThresholdPolicy)
                .filter(
                    AnalyticsThresholdPolicy.organization_id == organization_id,
                    AnalyticsThresholdPolicy.district_code.is_(None),
                )
                .first()
            )
            if pol:
                return pol

        platform_pol = (
            db.query(AnalyticsThresholdPolicy)
            .filter(AnalyticsThresholdPolicy.organization_id.is_(None))
            .first()
        )
        if platform_pol:
            return platform_pol

        return AnalyticsThresholdPolicy(
            organization_id=organization_id,
            district_code=norm_dist,
            pickup_wait_threshold_min=45,
            branch_dwell_threshold_min=180,
            delay_risk_threshold=0.60,
            vehicle_utilization_low_pct=35.0,
            gps_stale_seconds=300,
            worker_failure_rate_pct=10.0,
            cod_reconciliation_hours=24,
            cooldown_minutes=60,
        )

    @staticmethod
    def update_threshold_policy(
        db: Session,
        actor: User,
        *,
        organization_id: Optional[int],
        district_code: Optional[str],
        updates: Dict[str, Any],
    ) -> AnalyticsThresholdPolicy:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required to update thresholds.")
        eff_org = organization_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        norm_dist = district_code.strip().upper() if district_code else None

        pol = (
            db.query(AnalyticsThresholdPolicy)
            .filter(
                AnalyticsThresholdPolicy.organization_id == eff_org,
                AnalyticsThresholdPolicy.district_code == norm_dist,
            )
            .first()
        )
        if pol is None:
            pol = AnalyticsThresholdPolicy(organization_id=eff_org, district_code=norm_dist)
            db.add(pol)

        for k, v in updates.items():
            if v is not None and hasattr(pol, k):
                setattr(pol, k, v)
        pol.updated_by_id = actor.id
        db.flush()

        record_audit_log(
            db,
            action="ANALYTICS_THRESHOLDS_UPDATED",
            resource_type="AnalyticsThresholdPolicy",
            resource_id=str(pol.id),
            actor=actor,
            details={"organization_id": eff_org, "district_code": norm_dist, "updates": updates},
        )
        db.commit()
        db.refresh(pol)
        return pol

    @staticmethod
    def _upsert_rec(
        db: Session,
        *,
        cooldown_min: int,
        organization_id: Optional[int],
        branch_id: Optional[int],
        district_code: str,
        recommendation_type: str,
        entity_type: str,
        entity_id: str,
        entity_label: str,
        supporting_metric: str,
        metric_value: Optional[float],
        threshold_value: Optional[float],
        unit: str,
        explanation: str,
        suggested_action: str,
        severity: str,
    ) -> Optional[OperationalRecommendation]:
        dedup_key = f"{recommendation_type}:{entity_type}:{entity_id}:{organization_id or 'global'}"
        now = datetime.now(timezone.utc)
        existing = (
            db.query(OperationalRecommendation)
            .filter(OperationalRecommendation.dedup_key == dedup_key)
            .first()
        )
        if existing is not None:
            if existing.status == "OPEN":
                last_t = _utc(existing.last_triggered_at) or now
                if (now - last_t) >= timedelta(minutes=cooldown_min):
                    existing.metric_value = metric_value
                    existing.explanation = explanation
                    existing.last_triggered_at = now
                return existing
            # If previously resolved/dismissed, re-open only after cooldown expires
            last_t = _utc(existing.resolved_at or existing.updated_at) or now
            if (now - last_t) < timedelta(minutes=cooldown_min):
                return None
            existing.status = "OPEN"
            existing.metric_value = metric_value
            existing.threshold_value = threshold_value
            existing.explanation = explanation
            existing.suggested_action = suggested_action
            existing.severity = severity
            existing.last_triggered_at = now
            return existing

        rec = OperationalRecommendation(
            organization_id=organization_id,
            branch_id=branch_id,
            district_code=district_code,
            recommendation_type=recommendation_type,
            entity_type=entity_type,
            entity_id=entity_id,
            entity_label=entity_label,
            supporting_metric=supporting_metric,
            metric_value=metric_value,
            threshold_value=threshold_value,
            unit=unit,
            explanation=explanation,
            suggested_action=suggested_action,
            severity=severity,
            status="OPEN",
            dedup_key=dedup_key,
            last_triggered_at=now,
        )
        db.add(rec)
        return rec

    @classmethod
    def evaluate_and_list(
        cls,
        db: Session,
        actor: User,
        *,
        company_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        status_filter: Optional[str] = None,
        refresh: bool = True,
    ) -> Dict[str, Any]:
        if actor.role in {UserRole.CUSTOMER, UserRole.DELIVERY_AGENT}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operational recommendations are restricted to branch managers and administrators.",
            )
        scope = BIAnalyticsService.resolve_scope(db, actor, company_id=company_id, branch_id=branch_id)
        org_id = scope["organization_id"]
        br_id = scope["branch_id"]
        dist = scope["active_districts"][0] if scope["active_districts"] else "VIRUDHUNAGAR"
        pol = cls.get_effective_thresholds(db, org_id, dist)

        if refresh:
            # 1. Branch dwell time & last-mile backlog check
            br_analytics = BIAnalyticsService.get_branch_analytics(
                db, actor, company_id=company_id, branch_id=branch_id, bypass_cache=True
            )
            for b in br_analytics.get("branches", []):
                dwell = b.get("avg_dwell_time_min")
                if dwell is not None and dwell > float(pol.branch_dwell_threshold_min):
                    cls._upsert_rec(
                        db,
                        cooldown_min=pol.cooldown_minutes,
                        organization_id=b["company_id"],
                        branch_id=b["branch_id"],
                        district_code=dist,
                        recommendation_type="BRANCH_EXCESSIVE_DWELL_TIME",
                        entity_type="BRANCH",
                        entity_id=str(b["branch_id"]),
                        entity_label=b["branch_name"],
                        supporting_metric="avg_dwell_time_min",
                        metric_value=dwell,
                        threshold_value=float(pol.branch_dwell_threshold_min),
                        unit="minutes",
                        explanation=(
                            f"Branch '{b['branch_name']}' average parcel dwell time ({dwell} min) "
                            f"exceeds threshold ({pol.branch_dwell_threshold_min} min)."
                        ),
                        suggested_action="Review sorting queue and assign pending parcels to available vehicles or couriers.",
                        severity="HIGH" if dwell > pol.branch_dwell_threshold_min * 1.5 else "MEDIUM",
                    )

                lm_backlog = int(b.get("pending_last_mile_assignment") or 0)
                if lm_backlog > 0:
                    active_agents = (
                        db.query(User)
                        .filter(
                            User.branch_id == b["branch_id"],
                            User.role == UserRole.DELIVERY_AGENT,
                            User.is_active == True,
                        )
                        .count()
                    )
                    if lm_backlog >= max(3, active_agents * 2):
                        cls._upsert_rec(
                            db,
                            cooldown_min=pol.cooldown_minutes,
                            organization_id=b["company_id"],
                            branch_id=b["branch_id"],
                            district_code=dist,
                            recommendation_type="DELIVERY_QUEUE_AGENT_SHORTAGE",
                            entity_type="BRANCH",
                            entity_id=str(b["branch_id"]),
                            entity_label=b["branch_name"],
                            supporting_metric="pending_last_mile_assignment",
                            metric_value=float(lm_backlog),
                            threshold_value=float(max(3, active_agents * 2)),
                            unit="parcels",
                            explanation=(
                                f"Branch '{b['branch_name']}' has {lm_backlog} last-mile parcel(s) awaiting assignment "
                                f"across {active_agents} active branch agent(s)."
                            ),
                            suggested_action="Rebalance shift coverage or authorize partner last-mile assistance.",
                            severity="HIGH",
                        )

            # 2. Fleet low utilization advisory
            fleet_data = BIAnalyticsService.get_fleet_and_route_analytics(
                db, actor, company_id=company_id, branch_id=branch_id, bypass_cache=True
            )
            for v in fleet_data["fleet"]["vehicles"]:
                wu = v.get("weight_utilization_pct")
                if wu is not None and wu < float(pol.vehicle_utilization_low_pct):
                    cls._upsert_rec(
                        db,
                        cooldown_min=pol.cooldown_minutes,
                        organization_id=org_id,
                        branch_id=br_id,
                        district_code=dist,
                        recommendation_type="VEHICLE_LOW_UTILIZATION",
                        entity_type="VEHICLE",
                        entity_id=str(v["vehicle_id"]),
                        entity_label=v["registration_number"],
                        supporting_metric="weight_utilization_pct",
                        metric_value=wu,
                        threshold_value=float(pol.vehicle_utilization_low_pct),
                        unit="%",
                        explanation=(
                            f"Vehicle '{v['registration_number']}' payload utilization ({wu}%) "
                            f"is below configured {pol.vehicle_utilization_low_pct}% target."
                        ),
                        suggested_action="Consolidate compatible same-corridor stops prior to dispatch.",
                        severity="LOW",
                    )

            # 3. Repeated route deviations
            rq = db.query(DeliveryRoute).filter(DeliveryRoute.consecutive_off_route_count >= 2)
            if br_id is not None:
                rq = rq.filter(DeliveryRoute.branch_id == br_id)
            elif org_id is not None:
                rq = rq.filter(DeliveryRoute.organization_id == org_id)
            for r in rq.limit(20).all():
                cls._upsert_rec(
                    db,
                    cooldown_min=pol.cooldown_minutes,
                    organization_id=r.organization_id,
                    branch_id=r.branch_id,
                    district_code=dist,
                    recommendation_type="ROUTE_REPEATED_DEVIATION",
                    entity_type="ROUTE",
                    entity_id=str(r.id),
                    entity_label=r.route_code,
                    supporting_metric="consecutive_off_route_count",
                    metric_value=float(r.consecutive_off_route_count or 0),
                    threshold_value=2.0,
                    unit="events",
                    explanation=f"Route '{r.route_code}' recorded {r.consecutive_off_route_count} consecutive off-route alerts.",
                    suggested_action="Contact driver and recalculate optimal road corridor if roadblock exists.",
                    severity="HIGH",
                )

            # 4. Unreconciled COD discrepancies
            rec_q = db.query(ReconciliationRecord).filter(ReconciliationRecord.status == "DISCREPANCY")
            if org_id is not None:
                rec_q = rec_q.filter(ReconciliationRecord.organization_id == org_id)
            disc_count = rec_q.count()
            if disc_count > 0:
                cls._upsert_rec(
                    db,
                    cooldown_min=pol.cooldown_minutes,
                    organization_id=org_id,
                    branch_id=br_id,
                    district_code=dist,
                    recommendation_type="UNRECONCILED_COD_REMITTANCE",
                    entity_type="FINANCE",
                    entity_id=f"org:{org_id or 'all'}",
                    entity_label="COD Cash Remittance Reconciliation",
                    supporting_metric="open_discrepancies",
                    metric_value=float(disc_count),
                    threshold_value=0.0,
                    unit="records",
                    explanation=f"{disc_count} COD cash remittance discrepancy record(s) require manual finance review.",
                    suggested_action="Inspect discrepancy records in Finance Workspace and resolve with supporting deposit slip.",
                    severity="HIGH",
                )

            # 5. ML high delay risk alerts
            ml_q = db.query(MLDelayRiskAlert).filter(MLDelayRiskAlert.status == "OPEN")
            if org_id is not None:
                ml_q = ml_q.filter(MLDelayRiskAlert.organization_id == org_id)
            ml_cnt = ml_q.count()
            if ml_cnt > 0:
                cls._upsert_rec(
                    db,
                    cooldown_min=pol.cooldown_minutes,
                    organization_id=org_id,
                    branch_id=br_id,
                    district_code=dist,
                    recommendation_type="ELEVATED_ML_DELAY_RISK",
                    entity_type="SHIPMENTS",
                    entity_id=f"org:{org_id or 'all'}",
                    entity_label="Active Delay Risk Queue",
                    supporting_metric="open_delay_alerts",
                    metric_value=float(ml_cnt),
                    threshold_value=0.0,
                    unit="shipments",
                    explanation=f"{ml_cnt} active shipment(s) flagged above {pol.delay_risk_threshold:.0%} predicted delay probability.",
                    suggested_action="Prioritize affected shipments in pickup/last-mile dispatch queues.",
                    severity="MEDIUM",
                )

            # 6. Background worker failures
            dead_jobs = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.status == "DEAD_LETTER").count()
            if dead_jobs > 0:
                cls._upsert_rec(
                    db,
                    cooldown_min=pol.cooldown_minutes,
                    organization_id=org_id,
                    branch_id=br_id,
                    district_code=dist,
                    recommendation_type="WORKER_DEAD_LETTER_FAILURES",
                    entity_type="SYSTEM_WORKER",
                    entity_id="platform_worker",
                    entity_label="Durable Background Job Queue",
                    supporting_metric="dead_letter_jobs",
                    metric_value=float(dead_jobs),
                    threshold_value=0.0,
                    unit="jobs",
                    explanation=f"{dead_jobs} durable background job(s) entered DEAD_LETTER status.",
                    suggested_action="Inspect System Health page and replay failed jobs after resolving transient dependencies.",
                    severity="HIGH",
                )

            db.commit()

        q = db.query(OperationalRecommendation)
        if org_id is not None:
            q = q.filter(
                (OperationalRecommendation.organization_id == org_id)
                | (OperationalRecommendation.organization_id.is_(None))
            )
        if br_id is not None:
            q = q.filter(
                (OperationalRecommendation.branch_id == br_id) | (OperationalRecommendation.branch_id.is_(None))
            )
        if status_filter:
            q = q.filter(OperationalRecommendation.status == status_filter.strip().upper())

        items = q.order_by(OperationalRecommendation.created_at.desc()).limit(100).all()
        return {
            "advisory_disclaimer": "Recommendations are strictly advisory and never mutate parcel custody, ledger entries, or staff status automatically.",
            "count": len(items),
            "recommendations": [
                {
                    "id": item.id,
                    "organization_id": item.organization_id,
                    "branch_id": item.branch_id,
                    "district_code": item.district_code,
                    "recommendation_type": item.recommendation_type,
                    "entity_type": item.entity_type,
                    "entity_id": item.entity_id,
                    "entity_label": item.entity_label,
                    "supporting_metric": item.supporting_metric,
                    "metric_value": item.metric_value,
                    "threshold_value": item.threshold_value,
                    "unit": item.unit,
                    "explanation": item.explanation,
                    "suggested_action": item.suggested_action,
                    "severity": item.severity,
                    "status": item.status,
                    "resolution_notes": item.resolution_notes,
                    "last_triggered_at": item.last_triggered_at.isoformat() if item.last_triggered_at else None,
                    "created_at": item.created_at.isoformat() if item.created_at else None,
                }
                for item in items
            ],
        }

    @staticmethod
    def transition_recommendation(
        db: Session,
        actor: User,
        *,
        rec_id: int,
        action: str,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Manager authorization required.")
        rec = db.query(OperationalRecommendation).filter(OperationalRecommendation.id == rec_id).first()
        if not rec:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found.")
        if (
            actor.role != UserRole.SUPER_ADMIN
            and rec.organization_id is not None
            and rec.organization_id != actor.organization_id
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization access denied.")

        act = action.strip().upper()
        now = datetime.now(timezone.utc)
        if act == "ACKNOWLEDGE":
            rec.status = "ACKNOWLEDGED"
            rec.acknowledged_by_id = actor.id
            rec.acknowledged_at = now
        elif act in {"RESOLVE", "DISMISS"}:
            rec.status = "RESOLVED" if act == "RESOLVE" else "DISMISSED"
            rec.resolved_by_id = actor.id
            rec.resolved_at = now
        else:
            raise HTTPException(status_code=422, detail="Action must be ACKNOWLEDGE, RESOLVE, or DISMISS.")

        if notes:
            rec.resolution_notes = notes.strip()[:1000]

        record_audit_log(
            db,
            action=f"RECOMMENDATION_{rec.status}",
            resource_type="OperationalRecommendation",
            resource_id=str(rec.id),
            actor=actor,
            details={"recommendation_type": rec.recommendation_type, "notes": rec.resolution_notes},
        )
        db.commit()
        db.refresh(rec)
        return {
            "id": rec.id,
            "status": rec.status,
            "resolution_notes": rec.resolution_notes,
            "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
        }
