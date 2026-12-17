# Phase 16 MLOps Monitoring, Drift Detection & Continuous Retraining

## 1. Monitored Operational Signals (`ml_monitoring_snapshots`)

- **Prediction Volume & Fallback Rate:** Tracks `prediction_count`, `fallback_count`, `fallback_rate_pct`, and `feature_missing_rate`.
- **Inference Latency:** Captures per-prediction `inference_latency_ms` (`avg` and `p95`).
- **Outcome Backfill:** Upon `DELIVERED`, `record_actual_outcome_for_parcel()` computes `actual_duration_seconds`, `absolute_error_seconds`, `was_delayed_actual`, and `within_interval_actual` without altering original historical predictions, while auto-resolving open `MLDelayRiskAlert`s.
- **Accuracy & Calibration:** Aggregates real MAE, RMSE, empirical interval coverage %, and Brier score across completed shipments.
- **Population Stability Index (`PSI`):** Compares probability distributions across early vs recent prediction windows (`ML_DRIFT_PSI_THRESHOLD=0.25`).

## 2. Automated Degradation Protection

When observed `mae_seconds > ML_MAX_MAE_DEGRADATION_SECONDS` (default `7200s` once `>= ML_MONITORING_MIN_SAMPLES=20` outcomes are recorded), `MLMonitoringSnapshot.degradation_detected` flags `True` and `predict_for_parcel()` automatically falls back to `DETERMINISTIC_BASELINE_V1`.

## 3. Recommended Production Cadence

| Cadence | Task | Mode / Gate |
| :--- | :--- | :--- |
| Daily | Outcome backfill & `ml-monitor` PSI sweep | Automated via durable worker |
| Weekly | Evaluation report across completed deliveries | Reviewed by Operations / ML Owner |
| Monthly (or Drift Alert) | Re-train candidate models (`run_async=true`) | Registered as `CANDIDATE`; manual Super Admin promotion required |
