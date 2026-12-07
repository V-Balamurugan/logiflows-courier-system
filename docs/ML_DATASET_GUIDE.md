# Phase 16 ML Dataset Guide & Provenance Separation

## 1. Real vs. Imported Tamil Nadu Directory vs. Synthetic Datasets

LogiFlows enforces strict boundaries between:
1. **Verified Operational Shipments (`REAL_AUTHORIZED`)**: Authorized completed (`DELIVERED`) parcels with `is_demo = False`.
2. **Imported Tamil Nadu Company Directory (`LogisticsCompany`, demo branches/employees/vehicles)**: Reference ecosystem records (`2,238` CSV company records, `2,238` demo branches, `6,714` `DEMO-VEH-*` vehicles, plus operational baseline accounts). These do **not** fabricate delivery durations or verified operational outcomes.
3. **Synthetic Tamil Nadu Scenario Generator (`SYNTHETIC`)**: Deterministic seeded simulation (`5,000` / `10,000` / `25,000` shipments) producing multi-stage Tamil Nadu journeys purely in memory/versioned training runs without mutating operational `parcels` tables.

> In `ENVIRONMENT=production`, `ML_SYNTHETIC_TRAINING_ALLOWED=true` fails fast at startup and `POST /api/v1/ml/training-runs` rejects synthetic fallback (`HTTP 403`).

## 2. Dataset Version Schema (`ml_dataset_versions`)

Every training run persists an immutable `MLDatasetVersion` row tracking:
- `dataset_version` (unique version identifier)
- `data_source` (`REAL_AUTHORIZED` | `SYNTHETIC`) and explicit boolean `is_synthetic`
- `record_count` (stage snapshots), `shipment_count` (unique shipments)
- `feature_count` (`45` canonical features) and `feature_schema_version` (`1.0.0`)
- `date_range_start`, `date_range_end`
- `checksum_sha256` & `validation_report_json`

## 3. Chronological Event Sequence Enforced

Synthetic and extracted snapshots guarantee monotonic causality:
`booking_date <= pickup_at <= origin_branch_at <= sorted_at <= linehaul_arrived_at <= actual_delivery_date`.
