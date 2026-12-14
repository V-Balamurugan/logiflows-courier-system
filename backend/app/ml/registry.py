"""Integrity-verified ML model registry, cached artifact loader, atomic activation & rollback."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import threading
from typing import Any, Dict, Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.config import FEATURE_SCHEMA_VERSION, get_artifact_root
from app.models.enums import UserRole
from app.models.ml import MLModelRegistry
from app.models.user import User
from app.services.audit_service import record_audit_log

_CACHE_LOCK = threading.Lock()
_MODEL_CACHE: Dict[str, Any] = {}


def _signing_key() -> bytes:
    raw = settings.ML_MODEL_SIGNATURE_SECRET or settings.SECRET_KEY
    return raw.encode("utf-8")


def compute_file_hashes(path: Path) -> tuple[str, str]:
    """Compute SHA-256 and keyed HMAC-SHA256 digests for a serialized artifact file."""
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    sig = hmac.new(_signing_key(), data, hashlib.sha256).hexdigest()
    return sha, sig


def save_verified_artifact(bundle: Any, filename: str) -> tuple[str, str, str]:
    """Persist artifact inside trusted ML_ARTIFACT_DIR and return (path_str, sha256, hmac_sig)."""
    safe_name = Path(filename).name
    if safe_name != filename or ".." in safe_name:
        raise ValueError("Unsafe artifact filename")
    root = get_artifact_root()
    target = (root / safe_name).resolve()
    if target.parent != root:
        raise ValueError("Artifact path escapes configured ML_ARTIFACT_DIR")
    import joblib

    joblib.dump(bundle, target, compress=3)
    sha, sig = compute_file_hashes(target)
    return str(target), sha, sig


def load_verified_artifact(reg: MLModelRegistry) -> Any:
    """
    Safely load an internally registered ML artifact ONLY after validating:
      1. Path resolves strictly within ML_ARTIFACT_DIR
      2. SHA-256 digest matches stored checksum
      3. HMAC-SHA256 signature matches configured secret
    """
    if not reg.artifact_path or not reg.artifact_checksum_sha256 or not reg.artifact_hmac_signature:
        raise ValueError("Model registry entry lacks integrity metadata")

    root = get_artifact_root()
    target = Path(reg.artifact_path).resolve()
    if root not in target.parents:
        raise PermissionError("Refusing to load artifact outside trusted ML_ARTIFACT_DIR")
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"Model artifact file missing: {target.name}")

    cache_key = f"{reg.id}:{reg.artifact_checksum_sha256}"
    with _CACHE_LOCK:
        if cache_key in _MODEL_CACHE:
            return _MODEL_CACHE[cache_key]

    sha, sig = compute_file_hashes(target)
    if not hmac.compare_digest(sha, reg.artifact_checksum_sha256):
        raise PermissionError("Artifact SHA-256 integrity verification failed")
    if not hmac.compare_digest(sig, reg.artifact_hmac_signature):
        raise PermissionError("Artifact HMAC signature verification failed")

    import joblib

    loaded = joblib.load(target)
    with _CACHE_LOCK:
        if len(_MODEL_CACHE) > 24:
            _MODEL_CACHE.clear()
        _MODEL_CACHE[cache_key] = loaded
    return loaded


def clear_model_cache() -> None:
    with _CACHE_LOCK:
        _MODEL_CACHE.clear()


def get_active_model(
    db: Session,
    *,
    task_type: str,
    organization_id: Optional[int] = None,
) -> Optional[MLModelRegistry]:
    """Return currently active verified model for (task_type, org_id), falling back to global scope."""
    if organization_id is not None:
        scoped = (
            db.query(MLModelRegistry)
            .filter(
                MLModelRegistry.task_type == task_type,
                MLModelRegistry.scope_organization_id == organization_id,
                MLModelRegistry.status == "ACTIVE",
                MLModelRegistry.is_active == True,  # noqa: E712
            )
            .first()
        )
        if scoped:
            return scoped
    return (
        db.query(MLModelRegistry)
        .filter(
            MLModelRegistry.task_type == task_type,
            MLModelRegistry.scope_organization_id.is_(None),
            MLModelRegistry.status == "ACTIVE",
            MLModelRegistry.is_active == True,  # noqa: E712
        )
        .first()
    )


def register_candidate_model(
    db: Session,
    *,
    model_name: str,
    model_version: str,
    task_type: str,
    algorithm: str,
    training_run_id: Optional[int],
    dataset_version_id: Optional[int],
    scope_organization_id: Optional[int],
    data_source: str,
    is_synthetic: bool,
    training_record_count: int,
    feature_names: list[str],
    evaluation_metrics: Dict[str, Any],
    baseline_comparison: Dict[str, Any],
    residual_quantiles: Optional[Dict[str, Any]],
    global_importance: list[Dict[str, Any]],
    artifact_bundle: Any,
    beats_baseline: bool,
    status_override: Optional[str] = None,
) -> MLModelRegistry:
    """Persist signed Joblib artifact & register candidate/rejected MLModelRegistry record."""
    scope_tag = f"org{scope_organization_id}" if scope_organization_id else "global"
    filename = f"{task_type.lower()}_{scope_tag}_{model_version}.joblib"
    path_str, sha, sig = save_verified_artifact(artifact_bundle, filename)

    final_status = status_override or ("CANDIDATE" if beats_baseline else "REJECTED")
    reg = MLModelRegistry(
        model_name=model_name,
        model_version=model_version,
        task_type=task_type,
        scope_organization_id=scope_organization_id,
        algorithm=algorithm,
        training_run_id=training_run_id,
        dataset_version_id=dataset_version_id,
        data_source=data_source,
        is_synthetic=is_synthetic,
        training_record_count=int(training_record_count),
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        feature_names_json=json.dumps(feature_names),
        evaluation_metrics_json=json.dumps(evaluation_metrics),
        baseline_comparison_json=json.dumps(baseline_comparison),
        residual_quantiles_json=json.dumps(residual_quantiles) if residual_quantiles else None,
        global_importance_json=json.dumps(global_importance),
        artifact_path=path_str,
        artifact_checksum_sha256=sha,
        artifact_hmac_signature=sig,
        app_compatibility="logiflows-1.0",
        status=final_status,
        is_active=False,
        beats_baseline=bool(beats_baseline),
        deactivation_reason=(
            None if beats_baseline else "Candidate did not outperform deterministic baseline on held-out test split"
        ),
    )
    db.add(reg)
    db.flush()
    return reg


def activate_model_version(
    db: Session,
    *,
    actor: User,
    model_id: int,
    reason: Optional[str] = None,
    is_rollback: bool = False,
) -> MLModelRegistry:
    """
    Atomically promote or roll back an integrity-verified model to ACTIVE status for its (task_type, scope).
    Enforces strict authorization: SUPER_ADMIN for global models; ORG_ADMIN/SUPER_ADMIN for tenant-scoped models.
    """
    q = db.query(MLModelRegistry).filter(MLModelRegistry.id == model_id)
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        q = q.with_for_update()
    target = q.first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ML model registry entry not found")

    if target.scope_organization_id is None:
        if actor.role != UserRole.SUPER_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Super Administrators can activate or roll back global production models",
            )
    else:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin authorization required")
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id != target.scope_organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ML model registry entry not found")

    if target.status == "FAILED":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot activate a FAILED model entry")
    if target.feature_schema_version != FEATURE_SCHEMA_VERSION:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Incompatible feature schema '{target.feature_schema_version}' (expected '{FEATURE_SCHEMA_VERSION}')",
        )
    if settings.is_production and target.is_synthetic and target.data_source == "SYNTHETIC":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Synthetic-trained models cannot be activated in production without explicit governance override",
        )

    # Verify artifact checksum & HMAC signature before promotion
    try:
        load_verified_artifact(target)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Artifact integrity check failed before activation: {exc}",
        )

    now = datetime.now(timezone.utc)
    prior_q = db.query(MLModelRegistry).filter(
        MLModelRegistry.task_type == target.task_type,
        MLModelRegistry.is_active == True,  # noqa: E712
        MLModelRegistry.id != target.id,
    )
    if target.scope_organization_id is None:
        prior_q = prior_q.filter(MLModelRegistry.scope_organization_id.is_(None))
    else:
        prior_q = prior_q.filter(MLModelRegistry.scope_organization_id == target.scope_organization_id)
    if bind is not None and bind.dialect.name == "postgresql":
        prior_q = prior_q.with_for_update()

    deact_note = reason or (f"Rolled back to {target.model_version}" if is_rollback else f"Superseded by {target.model_version}")
    for prior in prior_q.all():
        prior.is_active = False
        prior.status = "ARCHIVED"
        prior.deactivated_at = now
        prior.deactivation_reason = deact_note

    db.flush()

    target.status = "ACTIVE"
    target.is_active = True
    target.activation_timestamp = now
    target.activated_by_id = actor.id
    target.deactivated_at = None
    target.deactivation_reason = None

    record_audit_log(
        db,
        action="ML_MODEL_ROLLBACK" if is_rollback else "ML_MODEL_ACTIVATED",
        resource_type="ML_MODEL_REGISTRY",
        resource_id=str(target.id),
        actor=actor,
        organization_id=target.scope_organization_id,
        details={"task_type": target.task_type, "version": target.model_version, "reason": reason},
    )
    db.commit()
    db.refresh(target)
    return target
