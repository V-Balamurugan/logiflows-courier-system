# LogiFlows Global Limited — Phase 16 ML & Predictive Logistics Architecture

## 1. End-to-End Architecture

```mermaid
flowchart LR
    OP["Live Courier Ops\n(Parcels, Custody, Routes, GPS)"] --> FE["Point-in-Time Feature Extractor\n(feature_engineering.py)"]
    HIST["Authorized Parcel History / Controlled TN Synthetic Data"] --> EXT["Data Extractor & Validator\n(data_extraction.py / data_validation.py)"]
    EXT --> TRAIN["CPU Training Suite\n(5 Regressors + 4 Classifiers)"]
    TRAIN --> REG["Governed Model Registry\n(SHA-256 + HMAC-SHA256 Signed Joblib)"]
    FE --> INF["Prediction Service\n(inference.py + Stage Scaler)"]
    REG --> INF
    BASE["Stage-Aware Deterministic Baseline\n(baseline.py — Automatic Fallback)"] --> INF
    INF --> DB["PostgreSQL 16 Persistence\n(Predictions, Stage Rows, Risk Alerts)"]
    INF --> SSE["Post-Commit SSE & In-App Notifications\n(broadcaster.py / notification_service.py)"]
    DB --> MON["MLOps Monitoring & PSI Drift\n(monitoring.py)"]
    MON -.->|"Degradation Detected"| BASE
```

## 2. Module Layout (`backend/app/ml/`)

- [config.py](../backend/app/ml/config.py): Canonical numeric/categorical allowlists, forbidden PII/leakage column sets, configurable risk thresholds, and Tamil Nadu corridor references.
- [schemas.py](../backend/app/ml/schemas.py): Pydantic API contracts for training, model promotion/rollback, predictions, stage breakdowns, and status inspection.
- [data_extraction.py](../backend/app/ml/data_extraction.py): Strict past-only extraction from operational `Parcel`, `TrackingHistory`, and `Branch` records plus optional deterministic Tamil Nadu synthetic dataset generator (`SYNTHETIC`).
- [data_validation.py](../backend/app/ml/data_validation.py): Temporal ordering invariants (`feature_availability_timestamp <= prediction_timestamp <= target_observation_timestamp`), PII/leakage blocks, and SHA-256 dataset versioning (`MLDatasetVersion`).
- [feature_engineering.py](../backend/app/ml/feature_engineering.py): Real-time point-in-time feature vector construction excluding PII and future timestamps.
- [preprocessing.py](../backend/app/ml/preprocessing.py): Scikit-learn `ColumnTransformer` shared identically between offline training and online inference.
- [baseline.py](../backend/app/ml/baseline.py): Stage-aware deterministic baseline ETA & heuristic risk fallback engine.
- [models/eta_model.py](../backend/app/ml/models/eta_model.py), [models/delay_model.py](../backend/app/ml/models/delay_model.py), [models/stage_duration_model.py](../backend/app/ml/models/stage_duration_model.py): CPU-efficient scikit-learn model suites and stage decomposition reconciler.
- [evaluation.py](../backend/app/ml/evaluation.py): Chronological shipment-grouped 70/15/15 splitter, regression/classification metrics, sliced evaluation, empirical residual quantile intervals, and coverage verification.
- [registry.py](../backend/app/ml/registry.py): Signed Joblib artifact loader with in-memory model cache and concurrent-safe `ACTIVE`/`ARCHIVED` activation & rollback.
- [inference.py](../backend/app/ml/inference.py): Cooldown-deduplicated prediction engine, threshold alert emitter, customer tracking message formatter, and outcome backfill on `DELIVERED`.
- [monitoring.py](../backend/app/ml/monitoring.py): Fallback rates, inference latency (`avg`/`p95`), actual outcome MAE/RMSE/coverage/Brier scoring, and Population Stability Index (`PSI`) drift checks.
- [worker.py](../backend/app/ml/worker.py): Durable PostgreSQL `SKIP LOCKED` job processor integrated with the existing background worker cadence.
- [recommendations.py](../backend/app/ml/recommendations.py): Decision-support agent ranking, capacity-guarded vehicle recommendations, and stop service duration hints while preserving `LOGISTICS_WORKFLOW_MODE=manual`.
