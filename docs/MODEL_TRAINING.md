# Phase 16 Model Training & Chronological Splitting Strategy

## 1. Chronological Shipment-Grouped Splitting (`70% / 15% / 15%`)

Shipments are ordered ascending by initial booking timestamp (`min(prediction_timestamp)` per `shipment_id`) and partitioned cleanly by unique shipment ID:
- Oldest **70%**: Training set (`Pipeline.fit()` and preprocessing fit ONLY here)
- Next **15%**: Validation set (model selection, `F1` alert threshold tuning, empirical residual quantiles)
- Latest **15%**: Held-out Test set (final unbiased generalization metrics vs deterministic baseline)

No parcel ever spans across train, validation, or test partitions.

## 2. Candidate Model Suites (`backend/app/ml/models/`)

- **Regression (`END_TO_END_ETA`):** `LinearRegression`, `RidgeRegression`, `RandomForestRegressor`, `GradientBoostingRegressor`, `HistGradientBoostingRegressor`. All predictions are clamped to $\ge 60\text{s}$.
- **Classification (`DELAY_CLASSIFICATION`):** `LogisticRegression`, `RandomForestClassifier`, `GradientBoostingClassifier`, `HistGradientBoostingClassifier`.

## 3. CLI & API Execution Commands

```bash
# Dry-run or train via durable CLI on real history (or explicit synthetic dev evaluation)
cd backend
python -m app.cli ml-train --synthetic --shipments 5000 --seed 42
python -m app.cli ml-monitor
```

Via REST API (`ORG_ADMIN` for org-scoped, `SUPER_ADMIN` for cross-company):
```http
POST /api/v1/ml/training-runs
{
  "task_type": "FULL_SUITE",
  "allow_synthetic_fallback": false,
  "random_seed": 42,
  "run_async": true
}
```
Training requests enqueue `MLBackgroundJob` processed cleanly by `MLWorker` with PostgreSQL `SKIP LOCKED` rather than blocking API threads.
