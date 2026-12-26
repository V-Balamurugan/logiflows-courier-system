"""Centralized KPI Definition Registry (§8) and Asia/Kolkata -> UTC Reporting Date Window Resolver (§26)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status

IST_ZONE = ZoneInfo("Asia/Kolkata")
METRIC_VERSION = "1.0.0"
MAX_REPORT_WINDOW_DAYS = 366


@dataclass(frozen=True)
class KPIDefinition:
    """Authoritative KPI contract shared across overview dashboards, Reports & Insights, and exports."""

    metric_id: str
    name: str
    description: str
    formula: str
    numerator: str
    denominator: str
    source_tables: Tuple[str, ...]
    applicable_statuses: Tuple[str, ...]
    time_window: str
    regional_scope: str
    tenant_scope: str
    unit: str
    refresh_frequency: str
    version: str
    limitations: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


KPI_REGISTRY: Dict[str, KPIDefinition] = {
    "SHIPMENT_TOTAL_BOOKINGS": KPIDefinition(
        metric_id="SHIPMENT_TOTAL_BOOKINGS",
        name="Total Bookings",
        description="Count of created consignment bookings matching active regional and tenant filters.",
        formula="COUNT(parcels.id)",
        numerator="All created parcels within reporting window",
        denominator="N/A (volume metric)",
        source_tables=("parcels",),
        applicable_statuses=("ALL",),
        time_window="Inclusive start, exclusive end on parcels.created_at in Asia/Kolkata converted to UTC",
        regional_scope="Active policy districts (e.g., VIRUDHUNAGAR)",
        tenant_scope="Role-scoped organization / branch / user",
        unit="count",
        refresh_frequency="Real-time SQL + 30s TTL cache",
        version=METRIC_VERSION,
        limitations="Includes cancelled and returned parcels; see Active Shipments for in-flight volume.",
    ),
    "SHIPMENT_ACTIVE_COUNT": KPIDefinition(
        metric_id="SHIPMENT_ACTIVE_COUNT",
        name="Active Shipments",
        description="Parcels currently moving or queued prior to terminal delivery, cancellation, or return completion.",
        formula="COUNT(parcels.id WHERE delivery_status NOT IN TERMINAL_STATUSES)",
        numerator="Non-terminal parcels",
        denominator="N/A",
        source_tables=("parcels",),
        applicable_statuses=(
            "BOOKED",
            "PICKUP_SCHEDULED",
            "PICKED_UP",
            "AT_ORIGIN_BRANCH",
            "AT_ORIGIN_HUB",
            "SORTED",
            "IN_TRANSIT",
            "AT_DESTINATION_HUB",
            "AT_DESTINATION_BRANCH",
            "OUT_FOR_DELIVERY",
            "PICKUP_FAILED",
            "DELIVERY_FAILED",
        ),
        time_window="Current snapshot or filtered by creation window",
        regional_scope="Active districts",
        tenant_scope="Role-scoped",
        unit="count",
        refresh_frequency="Real-time SQL + 30s TTL cache",
        version=METRIC_VERSION,
        limitations="Delivery failed remains active until retry or RTO resolution.",
    ),
    "SLA_ON_TIME_DELIVERY_RATE": KPIDefinition(
        metric_id="SLA_ON_TIME_DELIVERY_RATE",
        name="On-Time Delivery Rate (SLA)",
        description="Percentage of completed shipments delivered at or before their promised delivery deadline.",
        formula="(on_time_completed / completed_with_valid_deadline) * 100",
        numerator="Completed DELIVERED parcels with actual_delivery_date <= expected_delivery_date",
        denominator="Completed DELIVERED parcels with non-null expected_delivery_date and actual_delivery_date",
        source_tables=("parcels",),
        applicable_statuses=("DELIVERED",),
        time_window="Reporting window on created_at",
        regional_scope="Active districts",
        tenant_scope="Role-scoped",
        unit="%",
        refresh_frequency="Real-time SQL + 30s TTL cache",
        version=METRIC_VERSION,
        limitations="Parcels without a valid deadline are excluded from denominator and reported under unknown_sla_count; returns null when denominator is zero.",
    ),
    "AVG_END_TO_END_DELIVERY_HOURS": KPIDefinition(
        metric_id="AVG_END_TO_END_DELIVERY_HOURS",
        name="Average End-to-End Delivery Duration",
        description="Mean elapsed hours from booking creation to confirmed final delivery for completed deliveries only.",
        formula="AVG((actual_delivery_date - created_at) / 3600)",
        numerator="Sum of elapsed completion durations",
        denominator="Completed DELIVERED parcels with valid actual_delivery_date",
        source_tables=("parcels",),
        applicable_statuses=("DELIVERED",),
        time_window="Reporting window",
        regional_scope="Active districts",
        tenant_scope="Role-scoped",
        unit="hours",
        refresh_frequency="Real-time SQL + 30s TTL cache",
        version=METRIC_VERSION,
        limitations="Excludes incomplete, cancelled, or returned shipments; returns null if zero completed deliveries.",
    ),
    "BRANCH_AVG_DWELL_MINUTES": KPIDefinition(
        metric_id="BRANCH_AVG_DWELL_MINUTES",
        name="Average Branch Processing Dwell Time",
        description="Elapsed minutes parcels stay between origin branch receiving and sorting/linehaul dispatch or destination receiving and handover.",
        formula="AVG((sorted_at_or_now - origin_received_at) / 60)",
        numerator="Sum of branch processing intervals",
        denominator="Parcels with valid origin_received_at",
        source_tables=("parcels", "custody_scans"),
        applicable_statuses=("AT_ORIGIN_BRANCH", "SORTED", "IN_TRANSIT", "AT_DESTINATION_BRANCH", "OUT_FOR_DELIVERY", "DELIVERED"),
        time_window="Reporting window",
        regional_scope="Branch locality within active districts",
        tenant_scope="Organization / Branch",
        unit="minutes",
        refresh_frequency="Real-time SQL + 30s TTL cache",
        version=METRIC_VERSION,
        limitations="Parcels missing origin_received_at scan timestamps are excluded rather than substituted with created_at.",
    ),
    "GPFD_FAIRNESS_JAIN_INDEX": KPIDefinition(
        metric_id="GPFD_FAIRNESS_JAIN_INDEX",
        name="Dispatch Fairness Index (Jain's Index)",
        description="Dispersion measure of assignment counts across eligible agents within a company dispatch pool.",
        formula="(SUM(x_i)^2) / (N * SUM(x_i^2))",
        numerator="Square of total assignments summed across agents",
        denominator="N * sum of squared per-agent assignments",
        source_tables=("agent_dispatch_statistics", "dispatch_requests", "delivery_assignments"),
        applicable_statuses=("ASSIGNED", "IN_PROGRESS", "COMPLETED"),
        time_window="Cumulative or reporting window",
        regional_scope="Active districts",
        tenant_scope="Organization / Branch",
        unit="ratio (0..1)",
        refresh_frequency="Real-time SQL + 30s TTL cache",
        version=METRIC_VERSION,
        limitations="Jain's index treats equal shift hours and equal vehicle mix identically; must be read alongside agent availability hours and workload caps. Returns null if no active agents have assignments.",
    ),
    "ROUTE_PLANNED_DISTANCE_SAVINGS_PCT": KPIDefinition(
        metric_id="ROUTE_PLANNED_DISTANCE_SAVINGS_PCT",
        name="Planned Route Distance Savings",
        description="Percentage reduction from unoptimized stop-order baseline distance to OR-Tools/OSRM optimized route distance.",
        formula="((SUM(baseline_distance_km) - SUM(total_distance_km)) / SUM(baseline_distance_km)) * 100",
        numerator="SUM(baseline_distance_km - total_distance_km)",
        denominator="SUM(baseline_distance_km) where baseline_distance_km > 0",
        source_tables=("delivery_routes",),
        applicable_statuses=("PLANNED", "DISPATCHED", "IN_PROGRESS", "COMPLETED"),
        time_window="Reporting window",
        regional_scope="Active districts",
        tenant_scope="Organization / Branch",
        unit="%",
        refresh_frequency="Real-time SQL + 30s TTL cache",
        version=METRIC_VERSION,
        limitations="Measures planned corridor distance vs naive stop-sequence baseline; realized actual GPS distance is tracked separately via distance_travelled_km.",
    ),
    "FINANCE_RECOGNIZED_SHIPPING_REVENUE": KPIDefinition(
        metric_id="FINANCE_RECOGNIZED_SHIPPING_REVENUE",
        name="Recognized Shipping Revenue (INR)",
        description="Authoritative captured shipping charges excluding merchant COD pass-through liabilities and reversed refunds.",
        formula="SUM(payments.captured_amount) - SUM(refunds.approved_amount WHERE COMPLETED)",
        numerator="Captured shipping receipts net of completed refunds",
        denominator="N/A",
        source_tables=("payments", "refunds", "invoices", "journal_entries"),
        applicable_statuses=("CAPTURED", "PARTIALLY_REFUNDED", "COMPLETED"),
        time_window="Reporting window (UTC)",
        regional_scope="Active districts",
        tenant_scope="Organization",
        unit="INR",
        refresh_frequency="Real-time SQL + non-public cache",
        version=METRIC_VERSION,
        limitations="Merchant COD collections (Account 2300) are isolated separately and excluded from shipping revenue.",
    ),
    "FINANCE_MERCHANT_COD_LIABILITY": KPIDefinition(
        metric_id="FINANCE_MERCHANT_COD_LIABILITY",
        name="Merchant COD Liability Balance (INR)",
        description="Total COD proceeds collected on behalf of senders/merchants pending remittance or settlement.",
        formula="SUM(cod_collections.collected_merchant_cod_amount)",
        numerator="Merchant COD collections (Account 2300)",
        denominator="N/A",
        source_tables=("cod_collections", "cash_remittances", "company_settlements"),
        applicable_statuses=("COLLECTED", "REMITTED", "SETTLED"),
        time_window="Reporting window",
        regional_scope="Active districts",
        tenant_scope="Organization",
        unit="INR",
        refresh_frequency="Real-time SQL",
        version=METRIC_VERSION,
        limitations="Strictly a pass-through payable liability, never revenue.",
    ),
    "ML_ETA_OPERATIONAL_MAE_MIN": KPIDefinition(
        metric_id="ML_ETA_OPERATIONAL_MAE_MIN",
        name="ETA Model Operational MAE",
        description="Mean Absolute Error (minutes) measured strictly on completed real operational predictions with observed delivery timestamps.",
        formula="AVG(|actual_duration_seconds - predicted_duration_seconds| / 60)",
        numerator="Absolute prediction errors",
        denominator="Completed operational predictions with valid outcomes",
        source_tables=("ml_shipment_predictions", "ml_monitoring_snapshots"),
        applicable_statuses=("DELIVERED",),
        time_window="Last 7 days / reporting window",
        regional_scope="Active districts",
        tenant_scope="Organization / Global",
        unit="minutes",
        refresh_frequency="On monitoring snapshot / request",
        version=METRIC_VERSION,
        limitations="Separated explicitly from offline synthetic benchmark metrics; returns null if zero operational outcome samples exist.",
    ),
}


def resolve_reporting_window(
    *,
    preset: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Resolve Asia/Kolkata business dates to inclusive-start / exclusive-end UTC timestamps.
    Presets: today | last_7d | last_30d | current_month | previous_month | custom | all
    """
    now_ist = datetime.now(IST_ZONE)
    today_ist = now_ist.date()
    norm_preset = (preset or "last_30d").strip().lower()

    if norm_preset == "all" and start_date is None and end_date is None:
        return {
            "preset": "all",
            "timezone": "Asia/Kolkata",
            "start_date_ist": None,
            "end_date_ist": None,
            "start_utc": None,
            "end_utc": None,
        }

    if start_date is not None or end_date is not None:
        s_date = start_date or (end_date - timedelta(days=29))  # type: ignore[operator]
        e_date = end_date or today_ist
        norm_preset = "custom"
    elif norm_preset == "today":
        s_date = today_ist
        e_date = today_ist
    elif norm_preset == "last_7d":
        s_date = today_ist - timedelta(days=6)
        e_date = today_ist
    elif norm_preset == "current_month":
        s_date = today_ist.replace(day=1)
        e_date = today_ist
    elif norm_preset == "previous_month":
        first_this = today_ist.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        s_date = last_prev.replace(day=1)
        e_date = last_prev
    else:
        norm_preset = "last_30d"
        s_date = today_ist - timedelta(days=29)
        e_date = today_ist

    if e_date < s_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Reporting end_date must be on or after start_date.",
        )
    if (e_date - s_date).days + 1 > MAX_REPORT_WINDOW_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Reporting window cannot exceed {MAX_REPORT_WINDOW_DAYS} days.",
        )

    start_ist = datetime.combine(s_date, time.min, tzinfo=IST_ZONE)
    end_excl_ist = datetime.combine(e_date + timedelta(days=1), time.min, tzinfo=IST_ZONE)
    return {
        "preset": norm_preset,
        "timezone": "Asia/Kolkata",
        "start_date_ist": s_date.isoformat(),
        "end_date_ist": e_date.isoformat(),
        "start_utc": start_ist.astimezone(timezone.utc),
        "end_utc": end_excl_ist.astimezone(timezone.utc),
    }


def list_kpi_definitions() -> List[Dict[str, Any]]:
    """Serialize all authoritative KPI definitions for transparency in Reports & exports."""
    return [defn.to_dict() for defn in KPI_REGISTRY.values()]
