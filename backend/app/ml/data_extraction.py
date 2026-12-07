"""Historical real dataset extraction & optional deterministic synthetic Tamil Nadu shipment generator."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.ml.config import (
    ALL_MODEL_FEATURES,
    FEATURE_SCHEMA_VERSION,
    STAGE_ORDER,
    TAMIL_NADU_CORRIDORS,
)
from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.enums import AssignmentStatus, ParcelStatus, VehicleType
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.routing.local import estimate_road_distance_km


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_dataset_inventory(db: Session, organization_id: Optional[int] = None) -> Dict[str, Any]:
    """Inspect real operational history separately from demonstration / Tamil Nadu directory imports."""
    delivered_q = db.query(Parcel).filter(Parcel.delivery_status == ParcelStatus.DELIVERED)
    if organization_id is not None:
        delivered_q = delivered_q.filter(
            (Parcel.booking_organization_id == organization_id)
            | (Parcel.current_owner_organization_id == organization_id)
        )
    all_delivered = delivered_q.all()
    real_delivered = [
        p for p in all_delivered if not bool(p.is_demo) and (p.source_type or "VERIFIED_OPERATIONAL") != "SYNTHETIC"
    ]
    demo_delivered = len(all_delivered) - len(real_delivered)

    tn_directory_count = db.query(func.count(LogisticsCompany.id)).scalar() or 0
    total_orgs = db.query(func.count(Organization.id)).scalar() or 0
    verified_orgs = db.query(func.count(Organization.id)).filter(Organization.is_demo == False).scalar() or 0  # noqa: E712
    total_branches = db.query(func.count(Branch.id)).scalar() or 0
    demo_branches = db.query(func.count(Branch.id)).filter(Branch.is_demo == True).scalar() or 0  # noqa: E712
    total_vehicles = db.query(func.count(Vehicle.id)).scalar() or 0
    total_users = db.query(func.count(User.id)).scalar() or 0
    total_parcels = db.query(func.count(Parcel.id)).scalar() or 0

    return {
        "real_delivered_shipments": len(real_delivered),
        "demo_delivered_shipments": demo_delivered,
        "total_parcels": int(total_parcels),
        "sufficient_real_history_for_ml": len(real_delivered) >= int(settings.ML_MIN_TRAINING_RECORDS or 50),
        "min_training_records_required": int(settings.ML_MIN_TRAINING_RECORDS or 50),
        "tn_company_directory_records": int(tn_directory_count),
        "organizations": {"total": int(total_orgs), "verified_non_demo": int(verified_orgs)},
        "branches": {"total": int(total_branches), "demo_or_imported": int(demo_branches)},
        "employees_and_users_total": int(total_users),
        "vehicles_total": int(total_vehicles),
        "provenance_note": (
            "Real verified operational shipments are kept strictly distinct from Tamil Nadu company directory "
            "imports and demonstration/synthetic datasets."
        ),
    }


def _stage_bucket(status_val: ParcelStatus) -> str:
    if status_val in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.PICKUP_FAILED}:
        return "PICKUP_ETA"
    if status_val == ParcelStatus.PICKED_UP:
        return "ORIGIN_BRANCH_ETA"
    if status_val in {ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED, ParcelStatus.AT_ORIGIN_HUB}:
        return "BRANCH_PROCESSING"
    if status_val in {ParcelStatus.IN_TRANSIT, ParcelStatus.AT_DESTINATION_HUB}:
        return "LINEHAUL_ETA"
    return "LAST_MILE_ETA"


def extract_real_shipment_snapshots(
    db: Session,
    *,
    organization_id: Optional[int] = None,
    include_demo: bool = False,
    dataset_version: Optional[str] = None,
    limit_shipments: int = 5000,
) -> pd.DataFrame:
    """
    Extract strictly point-in-time feature rows from completed parcels and their chronological events.
    Never uses post-prediction fields in feature columns.
    """
    dv = dataset_version or f"real-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    pq = (
        db.query(Parcel)
        .options(selectinload(Parcel.origin_branch), selectinload(Parcel.dest_branch))
        .filter(Parcel.delivery_status == ParcelStatus.DELIVERED)
    )
    if organization_id is not None:
        pq = pq.filter(
            (Parcel.booking_organization_id == organization_id)
            | (Parcel.current_owner_organization_id == organization_id)
        )
    if not include_demo:
        pq = pq.filter(Parcel.is_demo == False)  # noqa: E712

    parcels = pq.order_by(Parcel.booking_date.asc(), Parcel.id.asc()).limit(limit_shipments).all()
    if not parcels:
        return pd.DataFrame()

    pids = [p.id for p in parcels]
    history_by_parcel: Dict[int, List[TrackingHistory]] = {}
    for h in (
        db.query(TrackingHistory)
        .filter(TrackingHistory.parcel_id.in_(pids))
        .order_by(TrackingHistory.created_at.asc(), TrackingHistory.id.asc())
        .all()
    ):
        history_by_parcel.setdefault(h.parcel_id, []).append(h)

    rows: List[Dict[str, Any]] = []
    # Rolling strict-past branch historical duration tracker (no future leakage!)
    completed_branch_durations: Dict[int, List[Tuple[datetime, float]]] = {}

    for p in parcels:
        delivered_at = _to_utc(p.actual_delivery_date or p.updated_at or p.booking_date)
        booking_at = _to_utc(p.booking_date or p.created_at)
        if not delivered_at or not booking_at or delivered_at <= booking_at:
            continue

        promised_at = _to_utc(p.delivery_window_end or p.expected_delivery_date)
        has_deadline = promised_at is not None
        is_delayed = bool(promised_at and delivered_at > promised_at) if has_deadline else None

        hist = history_by_parcel.get(p.id, [])
        snapshot_points: List[Tuple[datetime, str, int]] = [(booking_at, "PICKUP_ETA", 0)]
        seen_stages = {"PICKUP_ETA"}
        for ev in hist:
            ev_ts = _to_utc(ev.created_at)
            if not ev_ts or ev_ts >= delivered_at:
                continue
            sb = _stage_bucket(ev.status)
            if sb not in seen_stages:
                seen_stages.add(sb)
                completed_cnt = max(0, STAGE_ORDER.index(sb))
                snapshot_points.append((ev_ts, sb, completed_cnt))

        orig_lat = float(p.origin_latitude or (p.origin_branch.latitude if p.origin_branch and p.origin_branch.latitude else 13.0827))
        orig_lng = float(p.origin_longitude or (p.origin_branch.longitude if p.origin_branch and p.origin_branch.longitude else 80.2707))
        dst_lat = float(p.dest_latitude or (p.dest_branch.latitude if p.dest_branch and p.dest_branch.latitude else 11.0168))
        dst_lng = float(p.dest_longitude or (p.dest_branch.longitude if p.dest_branch and p.dest_branch.longitude else 76.9558))
        road_km = round(max(1.0, estimate_road_distance_km(orig_lat, orig_lng, dst_lat, dst_lng)), 2)

        is_interdistrict = 1 if (p.origin_branch_id != p.dest_branch_id) else 0
        vol_cbm = round(max(0.001, (float(p.length_cm) * float(p.width_cm) * float(p.height_cm)) / 1_000_000.0), 5)
        charge_wt = max(float(p.weight_kg), float(p.volumetric_weight_kg))

        past_durs = [
            dur for ts_done, dur in completed_branch_durations.get(p.origin_branch_id, []) if ts_done < booking_at
        ]
        hist_branch_proc_min = float(np.median(past_durs)) if past_durs else 120.0

        org_id = int(
            p.current_owner_organization_id
            or p.booking_organization_id
            or (p.origin_branch.organization_id if p.origin_branch else 1)
        )
        sla_budget_hr = (
            max(1.0, (promised_at - booking_at).total_seconds() / 3600.0) if promised_at else 72.0
        )

        for pred_ts, stage_name, completed_cnt in snapshot_points:
            remaining_sec = max(60.0, (delivered_at - pred_ts).total_seconds())
            elapsed_hr = max(0.0, (pred_ts - booking_at).total_seconds() / 3600.0)
            sla_rem_hr = ((promised_at - pred_ts).total_seconds() / 3600.0) if promised_at else 72.0
            rem_ratio = max(0.10, 1.0 - (completed_cnt / max(1, len(STAGE_ORDER))))
            rem_km = round(road_km * rem_ratio, 2)
            base_road_min = round((rem_km / 38.0) * 60.0 + 30.0, 2)

            rows.append(
                {
                    "shipment_id": f"REAL-{p.id}",
                    "organization_id": org_id,
                    "prediction_timestamp": pred_ts.isoformat(),
                    "feature_availability_timestamp": pred_ts.isoformat(),
                    "target_observation_timestamp": delivered_at.isoformat(),
                    "dataset_version": dv,
                    "data_source": "SYNTHETIC" if bool(p.is_demo) else "REAL_AUTHORIZED",
                    "has_promised_deadline": has_deadline,
                    "target_remaining_seconds": remaining_sec,
                    "target_is_delayed": int(is_delayed) if is_delayed is not None else np.nan,
                    "weight_kg": float(p.weight_kg),
                    "volumetric_weight_kg": float(p.volumetric_weight_kg),
                    "volume_cbm": vol_cbm,
                    "chargeable_weight_kg": charge_wt,
                    "creation_hour": int(booking_at.hour),
                    "day_of_week": int(booking_at.weekday()),
                    "is_weekend": int(booking_at.weekday() >= 5),
                    "elapsed_hours": round(elapsed_hr, 4),
                    "completed_stages_count": int(completed_cnt),
                    "remaining_stages_count": max(1, len(STAGE_ORDER) - completed_cnt),
                    "road_distance_km": road_km,
                    "baseline_road_duration_minutes": base_road_min,
                    "remaining_distance_km": rem_km,
                    "coordinate_confidence": float(p.origin_confidence or 0.75),
                    "is_interdistrict": is_interdistrict,
                    "branch_pending_count": 4,
                    "branch_sorting_backlog": 2,
                    "branch_historical_processing_minutes": hist_branch_proc_min,
                    "branch_available_staff": 4,
                    "branch_historical_delay_rate": 0.12,
                    "manifest_waiting_minutes": 45.0 if is_interdistrict else 0.0,
                    "vehicle_max_weight_kg": 500.0 if is_interdistrict else 35.0,
                    "vehicle_current_payload_kg": float(p.weight_kg),
                    "vehicle_utilization_pct": min(100.0, round((float(p.weight_kg) / (500.0 if is_interdistrict else 35.0)) * 100.0, 2)),
                    "vehicle_assigned_stops": 6,
                    "vehicle_remaining_route_km": rem_km,
                    "vehicle_in_maintenance": 0,
                    "agent_active_assignments": 2,
                    "agent_pending_stops": 4,
                    "agent_distance_to_pickup_km": 2.4,
                    "agent_recent_workload": 3,
                    "agent_historical_service_minutes": 18.0,
                    "agent_gps_age_seconds": 30.0,
                    "agent_gps_accuracy_m": 15.0,
                    "sla_total_budget_hours": round(sla_budget_hr, 2),
                    "sla_remaining_hours": round(sla_rem_hr, 2),
                    "service_type": p.service_type.value if p.service_type else "STANDARD",
                    "delivery_priority": (p.priority or "NORMAL").upper(),
                    "current_shipment_stage": stage_name,
                    "origin_district": p.sender_district or (p.origin_branch.district if p.origin_branch else p.sender_city),
                    "destination_district": p.receiver_district or (p.dest_branch.district if p.dest_branch else p.receiver_city),
                    "origin_city": p.sender_city,
                    "destination_city": p.receiver_city,
                    "route_provider": "osrm" if settings.ROUTING_PROVIDER == "osrm" else "local",
                    "vehicle_category": "TRUCK" if is_interdistrict else "BIKE",
                }
            )

        total_min = (delivered_at - booking_at).total_seconds() / 60.0
        completed_branch_durations.setdefault(p.origin_branch_id, []).append((delivered_at, min(720.0, total_min * 0.25)))

    return pd.DataFrame(rows)


def generate_synthetic_tamil_nadu_dataset(
    shipment_count: int = 5000,
    *,
    random_seed: int = 42,
    dataset_version: Optional[str] = None,
    organization_id: Optional[int] = None,
) -> pd.DataFrame:
    """
    Generate deterministic, chronologically valid synthetic courier shipment snapshots across Tamil Nadu
    for development, comparison, and load testing when verified real parcel history is insufficient.
    All generated rows are strictly marked data_source='SYNTHETIC' and never alter operational tables.
    """
    rng = np.random.default_rng(int(random_seed))
    dv = dataset_version or f"syn-tn-{shipment_count}-seed{random_seed}"
    base_start = datetime(2026, 1, 1, 6, 0, tzinfo=timezone.utc)

    service_choices = ["STANDARD", "EXPRESS", "SAME_DAY", "OVERNIGHT"]
    service_probs = [0.46, 0.30, 0.14, 0.10]
    priority_choices = ["NORMAL", "HIGH", "VIP", "FRAGILE"]
    vehicle_cats = ["BIKE", "VAN", "MINI_TRUCK", "TRUCK"]

    sla_hours_map = {"SAME_DAY": 10.0, "OVERNIGHT": 18.0, "EXPRESS": 28.0, "STANDARD": 54.0}
    max_wt_map = {"BIKE": 30.0, "VAN": 650.0, "MINI_TRUCK": 1500.0, "TRUCK": 5000.0}
    speed_kmh_map = {"BIKE": 28.0, "VAN": 38.0, "MINI_TRUCK": 42.0, "TRUCK": 46.0}

    n_corridors = len(TAMIL_NADU_CORRIDORS)
    rows: List[Dict[str, Any]] = []

    for i in range(int(shipment_count)):
        o_idx = int(rng.integers(0, n_corridors))
        is_local = bool(rng.random() < 0.28)
        d_idx = o_idx if is_local else int((o_idx + rng.integers(1, n_corridors)) % n_corridors)
        orig = TAMIL_NADU_CORRIDORS[o_idx]
        dst = TAMIL_NADU_CORRIDORS[d_idx]

        # Advance booking timestamps chronologically so temporal split tests real generalization over time
        day_offset = int((i / max(1, shipment_count)) * 180)
        booking_hour = int(rng.integers(6, 22))
        booking_min = int(rng.integers(0, 60))
        booking_dt = base_start + timedelta(days=day_offset, hours=booking_hour, minutes=booking_min)

        svc = str(rng.choice(service_choices, p=service_probs))
        prio = str(rng.choice(priority_choices, p=[0.65, 0.20, 0.08, 0.07]))
        weight_kg = float(np.round(rng.lognormal(mean=1.2, sigma=0.75), 2))
        weight_kg = float(np.clip(weight_kg, 0.25, 120.0))
        vol_wt = float(np.round(weight_kg * rng.uniform(0.85, 1.35), 2))
        vol_cbm = float(np.round(max(0.002, vol_wt / 200.0), 4))
        charge_wt = max(weight_kg, vol_wt)

        if is_local:
            # 1.5 - 24 km urban/rural local hops
            road_km = float(np.round(rng.uniform(2.0, 24.0), 2))
            veh_cat = "BIKE" if charge_wt <= 20 else "VAN"
        else:
            raw_dist = estimate_road_distance_km(float(orig["lat"]), float(orig["lng"]), float(dst["lat"]), float(dst["lng"]))
            road_km = float(np.round(max(35.0, raw_dist * rng.uniform(0.95, 1.08)), 2))
            veh_cat = "MINI_TRUCK" if road_km < 180 else "TRUCK"

        veh_max_wt = max_wt_map[veh_cat]
        veh_payload = float(np.round(rng.uniform(0.15, 0.94) * veh_max_wt, 1))
        veh_util = float(np.round(min(100.0, (veh_payload / veh_max_wt) * 100.0), 1))
        veh_maint = int(rng.random() < 0.04)

        branch_pending = int(rng.poisson(lam=9 if orig["is_urban"] else 5))
        sorting_backlog = int(rng.poisson(lam=5 if branch_pending > 10 else 2))
        branch_staff = int(rng.integers(2, 11))
        branch_delay_rate = float(np.round(np.clip(0.04 + 0.015 * sorting_backlog + rng.normal(0, 0.03), 0.02, 0.55), 3))
        manifest_wait_min = float(np.round(rng.uniform(15.0, 140.0) if not is_local else 0.0, 1))
        agent_active = int(rng.integers(0, 6))
        agent_stops = int(agent_active * 2 + rng.integers(0, 4))
        agent_pickup_km = float(np.round(rng.uniform(0.4, 9.5), 2))
        agent_hist_svc = float(np.round(rng.uniform(6.0, 24.0), 1))
        gps_age = float(np.round(rng.exponential(scale=35.0), 1))
        gps_acc = float(np.round(rng.uniform(5.0, 65.0), 1))
        coord_conf = float(np.round(rng.uniform(0.60, 0.99), 2))
        has_deadline = bool(rng.random() < 0.94)
        sla_budget_hr = sla_hours_map[svc]
        if not is_local and svc == "STANDARD":
            sla_budget_hr += road_km / 120.0
        promised_dt = booking_dt + timedelta(hours=sla_budget_hr) if has_deadline else None

        # True structural causal durations (minutes) with realistic congestion & nonlinearity
        peak_traffic = 1.28 if booking_hour in {8, 9, 10, 17, 18, 19, 20} else 1.0
        rural_factor = 1.18 if (not orig["is_urban"] or not dst["is_urban"]) else 1.0
        svc_factor = 0.72 if svc in {"SAME_DAY", "EXPRESS"} else 1.0
        exc_penalty_min = 0.0
        if rng.random() < (0.05 + 0.02 * (agent_active >= 4)):
            exc_penalty_min += float(rng.uniform(45.0, 160.0))  # delayed pickup / retry
        if veh_maint:
            exc_penalty_min += float(rng.uniform(40.0, 120.0))

        pickup_dur_min = max(
            12.0,
            (agent_pickup_km / 26.0) * 60.0 * peak_traffic
            + agent_active * 14.0
            + branch_pending * 1.6
            + rng.normal(12.0, 4.0),
        )
        orig_inward_dur_min = max(10.0, (4.5 / 26.0) * 60.0 * peak_traffic + rng.normal(8.0, 3.0))
        proc_dur_min = max(
            20.0,
            (18.0 + sorting_backlog * 11.5 + branch_pending * 3.5) / max(1.0, branch_staff * 0.45) * svc_factor
            + manifest_wait_min * 0.55
            + rng.normal(10.0, 6.0),
        )
        speed_kmh = speed_kmh_map[veh_cat]
        linehaul_dur_min = (
            max(35.0, (road_km / speed_kmh) * 60.0 * rural_factor + veh_util * 0.65 + rng.normal(25.0, 12.0))
            if not is_local
            else 0.0
        )
        last_mile_dur_min = max(
            18.0,
            ((road_km if is_local else rng.uniform(2.0, 16.0)) / 25.0) * 60.0 * peak_traffic
            + agent_stops * 5.2
            + agent_hist_svc * 0.6
            + exc_penalty_min * 0.4
            + rng.normal(10.0, 5.0),
        )

        # Cumulative timestamps obeying strict physical sequence
        t_pickup = booking_dt + timedelta(minutes=float(pickup_dur_min))
        t_origin_branch = t_pickup + timedelta(minutes=float(orig_inward_dur_min))
        t_sorted = t_origin_branch + timedelta(minutes=float(proc_dur_min))
        t_linehaul_arr = t_sorted + timedelta(minutes=float(linehaul_dur_min))
        t_delivered = t_linehaul_arr + timedelta(minutes=float(last_mile_dur_min + exc_penalty_min * 0.6))

        stage_snapshots: List[Tuple[str, datetime, int, float]] = [
            ("PICKUP_ETA", booking_dt, 0, road_km),
            ("ORIGIN_BRANCH_ETA", t_pickup, 1, max(1.0, road_km * 0.88)),
            ("BRANCH_PROCESSING", t_origin_branch, 2, max(1.0, road_km * 0.80)),
        ]
        if not is_local:
            stage_snapshots.append(("LINEHAUL_ETA", t_sorted, 3, max(1.0, road_km * 0.65)))
            stage_snapshots.append(("LAST_MILE_ETA", t_linehaul_arr, 4, float(np.round(rng.uniform(2.0, 14.0), 2))))
        else:
            stage_snapshots.append(("LAST_MILE_ETA", t_sorted, 4, max(1.0, road_km * 0.55)))

        is_delayed = bool(promised_dt and t_delivered > promised_dt) if has_deadline else None
        ship_id = f"SYN-TN-{i + 1:06d}"

        for stage_name, pred_ts, completed_cnt, rem_km in stage_snapshots:
            rem_sec = max(60.0, (t_delivered - pred_ts).total_seconds())
            elapsed_hr = max(0.0, (pred_ts - booking_dt).total_seconds() / 3600.0)
            sla_rem_hr = ((promised_dt - pred_ts).total_seconds() / 3600.0) if promised_dt else 72.0
            base_road_min = round((rem_km / speed_kmh) * 60.0 + (20.0 if is_local else 75.0), 2)

            rows.append(
                {
                    "shipment_id": ship_id,
                    "organization_id": int(organization_id or ((i % 5) + 1)),
                    "prediction_timestamp": pred_ts.isoformat(),
                    "feature_availability_timestamp": pred_ts.isoformat(),
                    "target_observation_timestamp": t_delivered.isoformat(),
                    "dataset_version": dv,
                    "data_source": "SYNTHETIC",
                    "has_promised_deadline": has_deadline,
                    "target_remaining_seconds": round(rem_sec, 1),
                    "target_is_delayed": int(is_delayed) if is_delayed is not None else np.nan,
                    "weight_kg": weight_kg,
                    "volumetric_weight_kg": vol_wt,
                    "volume_cbm": vol_cbm,
                    "chargeable_weight_kg": charge_wt,
                    "creation_hour": booking_hour,
                    "day_of_week": int(booking_dt.weekday()),
                    "is_weekend": int(booking_dt.weekday() >= 5),
                    "elapsed_hours": round(elapsed_hr, 4),
                    "completed_stages_count": int(completed_cnt),
                    "remaining_stages_count": max(1, 5 - completed_cnt),
                    "road_distance_km": road_km,
                    "baseline_road_duration_minutes": base_road_min,
                    "remaining_distance_km": rem_km,
                    "coordinate_confidence": coord_conf,
                    "is_interdistrict": 0 if is_local else 1,
                    "branch_pending_count": branch_pending,
                    "branch_sorting_backlog": sorting_backlog,
                    "branch_historical_processing_minutes": round(branch_pending * 3.2 + sorting_backlog * 8.0 + 30.0, 1),
                    "branch_available_staff": branch_staff,
                    "branch_historical_delay_rate": branch_delay_rate,
                    "manifest_waiting_minutes": manifest_wait_min,
                    "vehicle_max_weight_kg": veh_max_wt,
                    "vehicle_current_payload_kg": veh_payload,
                    "vehicle_utilization_pct": veh_util,
                    "vehicle_assigned_stops": agent_stops,
                    "vehicle_remaining_route_km": rem_km,
                    "vehicle_in_maintenance": veh_maint,
                    "agent_active_assignments": agent_active,
                    "agent_pending_stops": agent_stops,
                    "agent_distance_to_pickup_km": agent_pickup_km,
                    "agent_recent_workload": int(agent_active + rng.integers(0, 3)),
                    "agent_historical_service_minutes": agent_hist_svc,
                    "agent_gps_age_seconds": gps_age,
                    "agent_gps_accuracy_m": gps_acc,
                    "sla_total_budget_hours": round(sla_budget_hr, 2),
                    "sla_remaining_hours": round(sla_rem_hr, 2),
                    "service_type": svc,
                    "delivery_priority": prio,
                    "current_shipment_stage": stage_name,
                    "origin_district": str(orig["district"]),
                    "destination_district": str(dst["district"]),
                    "origin_city": str(orig["city"]),
                    "destination_city": str(dst["city"]),
                    "route_provider": "osrm" if (i % 3 != 0) else "local",
                    "vehicle_category": veh_cat,
                }
            )

    df = pd.DataFrame(rows)
    return df


def compute_dataset_checksum(df: pd.DataFrame) -> str:
    """Compute stable SHA-256 digest over canonical sorted columns & records."""
    if df.empty:
        return hashlib.sha256(b"EMPTY").hexdigest()
    cols = sorted(c for c in ALL_MODEL_FEATURES + ["shipment_id", "data_source", "target_remaining_seconds"] if c in df.columns)
    payload = df[cols].head(2000).to_json(orient="records")
    meta = f"{len(df)}:{df['shipment_id'].nunique() if 'shipment_id' in df.columns else 0}:{FEATURE_SCHEMA_VERSION}"
    return hashlib.sha256((meta + ":" + payload).encode("utf-8")).hexdigest()
