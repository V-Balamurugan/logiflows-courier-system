# Phase 16 Model Registry, Security & Rollback Governance

## 1. Schema & Constraints (`ml_model_registry`)

- **Lifecycle States:** `TRAINING`, `EVALUATING`, `CANDIDATE`, `ACTIVE`, `REJECTED`, `ARCHIVED`, `FAILED`.
- **Single-Active Constraint:** Partial unique database indexes `uq_ml_model_active_task_org` and `uq_ml_model_active_task_global` enforce at PostgreSQL 16 and SQLite level that at most **one** `ACTIVE` model exists per `(task_type, scope_organization_id)`.
- **Baseline Gate:** Candidates that do not outperform `DETERMINISTIC_BASELINE_V1` on held-out test metrics are marked `beats_baseline = false` and `status = 'REJECTED'`.

## 2. Artifact Security & Tamper Protection

- Models are serialized via `joblib.dump(..., compress=3)` exclusively inside `ML_ARTIFACT_DIR` (in production: persistent Docker volume `/var/lib/logiflows/ml_artifacts`, ignored from Git).
- Every registered model stores both:
  - `artifact_checksum_sha256` (binary SHA-256)
  - `artifact_hmac_signature` (keyed HMAC-SHA256 using `ML_MODEL_SIGNATURE_SECRET` / `SECRET_KEY`)
- Untrusted or tampered artifacts fail verification (`PermissionError`) inside `load_verified_artifact`, causing automatic safe fallback to `DETERMINISTIC_BASELINE_V1`.

## 3. Promotion & Rollback Operations

- `POST /api/v1/ml/models/{id}/activate` (`SUPER_ADMIN` required for global models; `ORG_ADMIN` for own-tenant models): row-locks current active entry -> transitions prior to `ARCHIVED` -> activates target & logs `AuditLog` (`ML_MODEL_ACTIVATED`).
- `POST /api/v1/ml/models/{id}/rollback`: safely restores any compatible `ARCHIVED` or `CANDIDATE` artifact after verifying schema compatibility and HMAC/SHA-256 digests (`ML_MODEL_ROLLBACK`).
