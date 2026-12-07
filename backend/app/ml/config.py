"""ML configuration, canonical feature definitions, leakage/PII allowlists, and Tamil Nadu corridor references."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Set

from app.core.config import settings

FEATURE_SCHEMA_VERSION = settings.ML_FEATURE_SCHEMA_VERSION or "1.0.0"

STAGE_ORDER: List[str] = [
    "PICKUP_ETA",
    "ORIGIN_BRANCH_ETA",
    "BRANCH_PROCESSING",
    "LINEHAUL_ETA",
    "LAST_MILE_ETA",
]

PIPELINE_STAGE_ORDER: Dict[str, int] = {name: idx for idx, name in enumerate(STAGE_ORDER, start=1)}

# Canonical inputs permitted at prediction_timestamp (point-in-time safe, zero PII)
NUMERIC_FEATURES: List[str] = [
    "weight_kg",
    "volumetric_weight_kg",
    "volume_cbm",
    "chargeable_weight_kg",
    "creation_hour",
    "day_of_week",
    "is_weekend",
    "elapsed_hours",
    "completed_stages_count",
    "remaining_stages_count",
    "road_distance_km",
    "baseline_road_duration_minutes",
    "remaining_distance_km",
    "coordinate_confidence",
    "is_interdistrict",
    "branch_pending_count",
    "branch_sorting_backlog",
    "branch_historical_processing_minutes",
    "branch_available_staff",
    "branch_historical_delay_rate",
    "manifest_waiting_minutes",
    "vehicle_max_weight_kg",
    "vehicle_current_payload_kg",
    "vehicle_utilization_pct",
    "vehicle_assigned_stops",
    "vehicle_remaining_route_km",
    "vehicle_in_maintenance",
    "agent_active_assignments",
    "agent_pending_stops",
    "agent_distance_to_pickup_km",
    "agent_recent_workload",
    "agent_historical_service_minutes",
    "agent_gps_age_seconds",
    "agent_gps_accuracy_m",
    "sla_total_budget_hours",
    "sla_remaining_hours",
]

CATEGORICAL_FEATURES: List[str] = [
    "service_type",
    "delivery_priority",
    "current_shipment_stage",
    "origin_district",
    "destination_district",
    "origin_city",
    "destination_city",
    "route_provider",
    "vehicle_category",
]

ALL_MODEL_FEATURES: List[str] = NUMERIC_FEATURES + CATEGORICAL_FEATURES

POINT_IN_TIME_META_COLUMNS: List[str] = [
    "shipment_id",
    "organization_id",
    "prediction_timestamp",
    "feature_availability_timestamp",
    "current_shipment_stage",
    "target_observation_timestamp",
    "dataset_version",
    "data_source",
    "has_promised_deadline",
]

# Columns strictly banned from ever entering ML feature matrices or artifacts
FORBIDDEN_PII_AND_SECRET_COLUMNS: Set[str] = {
    "sender_name",
    "sender_phone",
    "sender_email",
    "sender_address",
    "sender_normalized_address",
    "receiver_name",
    "receiver_phone",
    "receiver_email",
    "receiver_address",
    "receiver_normalized_address",
    "hashed_password",
    "password",
    "qr_code_data",
    "otp_hash",
    "otp_salt",
    "signature_data",
    "secret_key",
    "employee_religion",
    "employee_caste",
    "employee_gender",
    "employee_age",
}

FORBIDDEN_FUTURE_LEAKAGE_COLUMNS: Set[str] = {
    "actual_delivery_date",
    "actual_delivery_at",
    "actual_duration_seconds",
    "remaining_duration_seconds",
    "target_remaining_seconds",
    "target_is_delayed",
    "was_delayed_actual",
    "pod_delivered_at",
    "delivery_confirmation_at",
    "final_status",
}

TAMIL_NADU_CORRIDORS: List[Dict[str, object]] = [
    {"city": "Chennai", "district": "Chennai", "lat": 13.0827, "lng": 80.2707, "is_urban": True},
    {"city": "Coimbatore", "district": "Coimbatore", "lat": 11.0168, "lng": 76.9558, "is_urban": True},
    {"city": "Madurai", "district": "Madurai", "lat": 9.9252, "lng": 78.1198, "is_urban": True},
    {"city": "Tiruchirappalli", "district": "Tiruchirappalli", "lat": 10.7905, "lng": 78.7047, "is_urban": True},
    {"city": "Salem", "district": "Salem", "lat": 11.6643, "lng": 78.1460, "is_urban": True},
    {"city": "Tirunelveli", "district": "Tirunelveli", "lat": 8.7139, "lng": 77.7567, "is_urban": False},
    {"city": "Erode", "district": "Erode", "lat": 11.3410, "lng": 77.7172, "is_urban": False},
    {"city": "Vellore", "district": "Vellore", "lat": 12.9165, "lng": 79.1325, "is_urban": False},
    {"city": "Thoothukudi", "district": "Thoothukudi", "lat": 8.7642, "lng": 78.1348, "is_urban": False},
    {"city": "Thanjavur", "district": "Thanjavur", "lat": 10.7870, "lng": 79.1378, "is_urban": False},
    {"city": "Dindigul", "district": "Dindigul", "lat": 10.3624, "lng": 77.9695, "is_urban": False},
    {"city": "Kanchipuram", "district": "Kanchipuram", "lat": 12.8342, "lng": 79.7036, "is_urban": False},
]


def get_artifact_root() -> Path:
    """Resolve and create trusted directory for serialized ML artifacts."""
    root = Path(settings.ML_ARTIFACT_DIR or "./ml_artifacts").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def classify_risk_level(delay_probability: float | None, has_promised_deadline: bool) -> str:
    """Classify calibrated delay probability using configurable operational thresholds."""
    if not has_promised_deadline or delay_probability is None:
        return "NO_SLA"
    p = float(delay_probability)
    if p >= settings.ML_RISK_CRITICAL_THRESHOLD:
        return "CRITICAL"
    if p >= settings.ML_RISK_HIGH_THRESHOLD:
        return "HIGH"
    if p >= settings.ML_RISK_MEDIUM_THRESHOLD:
        return "MEDIUM"
    return "LOW"
