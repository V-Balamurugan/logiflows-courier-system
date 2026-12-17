"""Dataset schema validation, point-in-time leakage prevention, and dataset version persistence."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
import pandas as pd
from sqlalchemy.orm import Session

from app.ml.config import (
    ALL_MODEL_FEATURES,
    FEATURE_SCHEMA_VERSION,
    FORBIDDEN_FUTURE_LEAKAGE_COLUMNS,
    FORBIDDEN_PII_AND_SECRET_COLUMNS,
    POINT_IN_TIME_META_COLUMNS,
)
from app.ml.data_extraction import compute_dataset_checksum
from app.models.ml import MLDatasetVersion


def assert_no_leakage_or_pii_columns(feature_columns: List[str]) -> None:
    """Raise ValueError immediately if any PII, secret, or post-outcome target column enters model features."""
    col_set = {c.strip().lower() for c in feature_columns}
    pii_hits = sorted(col_set & FORBIDDEN_PII_AND_SECRET_COLUMNS)
    if pii_hits:
        raise ValueError(f"PII/secret columns strictly prohibited in ML features: {pii_hits}")
    leak_hits = sorted(col_set & FORBIDDEN_FUTURE_LEAKAGE_COLUMNS)
    if leak_hits:
        raise ValueError(f"Future target leakage columns strictly prohibited in ML features: {leak_hits}")


def validate_dataset(df: pd.DataFrame, *, feature_columns: Optional[List[str]] = None) -> Dict[str, Any]:
    """Validate dataset integrity, temporal bounds, missingness, and zero target leakage."""
    if df is None or df.empty:
        raise ValueError("Dataset validation failed: DataFrame is empty")

    required_meta = set(POINT_IN_TIME_META_COLUMNS) | {"target_remaining_seconds"}
    missing_meta = sorted(required_meta - set(df.columns))
    if missing_meta:
        raise ValueError(f"Dataset missing required point-in-time metadata columns: {missing_meta}")

    feats = feature_columns or list(ALL_MODEL_FEATURES)
    assert_no_leakage_or_pii_columns(feats)
    missing_feats = sorted(set(feats) - set(df.columns))
    if missing_feats:
        raise ValueError(f"Dataset missing canonical feature columns: {missing_feats}")

    # Temporal ordering integrity check: feature_availability_timestamp <= prediction_timestamp <= target_observation_timestamp
    pred_ts = pd.to_datetime(df["prediction_timestamp"], utc=True, format="ISO8601", errors="coerce")
    avail_ts = pd.to_datetime(df["feature_availability_timestamp"], utc=True, format="ISO8601", errors="coerce")
    target_ts = pd.to_datetime(df["target_observation_timestamp"], utc=True, format="ISO8601", errors="coerce")

    if pred_ts.isna().any() or avail_ts.isna().any() or target_ts.isna().any():
        raise ValueError("Invalid or null timestamps found in point-in-time columns")
    if bool((avail_ts > pred_ts).any()):
        raise ValueError("Temporal integrity violation: feature_availability_timestamp exceeds prediction_timestamp")
    if bool((pred_ts > target_ts).any()):
        raise ValueError("Temporal leakage detected: prediction_timestamp exceeds target_observation_timestamp")

    # Domain validity
    if bool((df["target_remaining_seconds"] < 0).any()):
        raise ValueError("Target remaining duration contains negative values")
    if bool((df["weight_kg"] <= 0).any()):
        raise ValueError("Parcel weight_kg must be strictly positive")

    # Check delay classification integrity: rows without promised deadlines must have NaN target_is_delayed
    no_sla_mask = ~df["has_promised_deadline"].astype(bool)
    if bool(no_sla_mask.any()) and bool(df.loc[no_sla_mask, "target_is_delayed"].notna().any()):
        raise ValueError("Deliveries without promised deadlines must not be fabricated with default on-time labels")

    missing_rates = {c: round(float(df[c].isna().mean()), 4) for c in feats if df[c].isna().any()}
    return {
        "valid": True,
        "record_count": int(len(df)),
        "shipment_count": int(df["shipment_id"].nunique()),
        "feature_count": len(feats),
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "date_range_start": pred_ts.min().isoformat(),
        "date_range_end": target_ts.max().isoformat(),
        "data_sources": sorted(df["data_source"].astype(str).unique().tolist()),
        "deadline_coverage_pct": round(float(df["has_promised_deadline"].astype(bool).mean()) * 100.0, 2),
        "missing_feature_rates": missing_rates,
        "leakage_checks_passed": True,
    }


def register_dataset_version(
    db: Session,
    *,
    dataset_version: str,
    df: pd.DataFrame,
    validation_report: Dict[str, Any],
    data_source: str,
    organization_id: Optional[int] = None,
    created_by_id: Optional[int] = None,
    notes: Optional[str] = None,
) -> MLDatasetVersion:
    """Persist an auditable MLDatasetVersion record with SHA-256 integrity hash."""
    existing = db.query(MLDatasetVersion).filter(MLDatasetVersion.dataset_version == dataset_version).first()
    if existing:
        return existing

    is_syn = data_source.upper() in {"SYNTHETIC", "MIXED_CONTROLLED"}
    start_dt = datetime.fromisoformat(validation_report["date_range_start"]) if validation_report.get("date_range_start") else None
    end_dt = datetime.fromisoformat(validation_report["date_range_end"]) if validation_report.get("date_range_end") else None

    rec = MLDatasetVersion(
        dataset_version=dataset_version,
        organization_id=organization_id,
        data_source=data_source.upper(),
        is_synthetic=is_syn,
        record_count=int(validation_report["record_count"]),
        shipment_count=int(validation_report["shipment_count"]),
        feature_count=int(validation_report["feature_count"]),
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        date_range_start=start_dt,
        date_range_end=end_dt,
        checksum_sha256=compute_dataset_checksum(df),
        validation_status="VALID" if validation_report.get("valid") else "INVALID",
        validation_report_json=json.dumps(validation_report),
        notes=notes,
        created_by_id=created_by_id,
    )
    db.add(rec)
    db.flush()
    return rec
