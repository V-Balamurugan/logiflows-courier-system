"""Orchestrated chronological dataset extraction, validation, training, comparison & artifact registration."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import secrets
import time
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.config import ALL_MODEL_FEATURES, FEATURE_SCHEMA_VERSION
from app.ml.data_extraction import (
    extract_real_shipment_snapshots,
    generate_synthetic_tamil_nadu_dataset,
)
from app.ml.data_validation import register_dataset_version, validate_dataset
from app.ml.evaluation import chronological_shipment_split
from app.ml.models.delay_model import train_and_evaluate_delay_models
from app.ml.models.eta_model import train_and_evaluate_eta_models
from app.ml.registry import activate_model_version, register_candidate_model
from app.models.ml import MLTrainingRun
from app.models.user import User


def execute_training_run(
    db: Session,
    *,
    training_run_id: int,
    actor: Optional[User] = None,
    allow_synthetic_fallback: bool = False,
    synthetic_shipment_count: int = 5000,
    allow_cross_company: bool = False,
    auto_activate_if_better: bool = False,
) -> MLTrainingRun:
    """
    Execute an isolated ML training run on extracted real data or explicitly permitted synthetic data.
    Never modifies operational Parcel records and retains deterministic baseline if ML fails to beat baseline.
    """
    run = db.query(MLTrainingRun).filter(MLTrainingRun.id == training_run_id).first()
    if not run:
        raise ValueError(f"MLTrainingRun #{training_run_id} not found")

    t0 = time.perf_counter()
    run.status = "RUNNING"
    run.started_at = datetime.now(timezone.utc)
    db.commit()

    try:
        org_scope = None if allow_cross_company else run.organization_id
        dv_label = f"dv-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2)}"

        real_df = extract_real_shipment_snapshots(
            db,
            organization_id=org_scope,
            include_demo=False,
            dataset_version=dv_label,
        )
        real_shipments = int(real_df["shipment_id"].nunique()) if not real_df.empty else 0

        df = real_df
        data_source = "REAL_AUTHORIZED"
        is_synthetic = False

        if real_shipments < int(settings.ML_MIN_TRAINING_RECORDS or 50):
            if not allow_synthetic_fallback:
                raise ValueError(
                    f"Insufficient verified real completed shipments ({real_shipments} < {settings.ML_MIN_TRAINING_RECORDS}); "
                    "deterministic baseline remains active or enable authorized synthetic training outside production."
                )
            if not settings.ml_synthetic_permitted:
                raise PermissionError(
                    "Synthetic training fallback is disabled in this environment configuration."
                )
            df = generate_synthetic_tamil_nadu_dataset(
                shipment_count=synthetic_shipment_count,
                random_seed=int(run.random_seed or 42),
                dataset_version=dv_label,
                organization_id=org_scope,
            )
            data_source = "SYNTHETIC"
            is_synthetic = True

        val_report = validate_dataset(df)
        dv_rec = register_dataset_version(
            db,
            dataset_version=dv_label,
            df=df,
            validation_report=val_report,
            data_source=data_source,
            organization_id=org_scope,
            created_by_id=run.triggered_by_id,
            notes=(
                "Synthetic Tamil Nadu scenario dataset (experimental/demo only)"
                if is_synthetic
                else "Verified authorized historical operational shipments"
            ),
        )
        run.dataset_version_id = dv_rec.id
        run.data_source = data_source
        run.is_synthetic = is_synthetic

        train_df, val_df, test_df = chronological_shipment_split(df, train_frac=0.70, val_frac=0.15)
        run.train_count = int(len(train_df))
        run.val_count = int(len(val_df))
        run.test_count = int(len(test_df))

        version_ts = datetime.now(timezone.utc).strftime("v%Y%m%d%H%M%S")
        task_req = (run.task_type or "FULL_SUITE").upper()
        compared_bundle: Dict[str, Any] = {}
        summary_bundle: Dict[str, Any] = {"data_source": data_source, "is_synthetic": is_synthetic}
        registered_models = []

        if task_req in {"FULL_SUITE", "END_TO_END_ETA", "STAGE_ETA"}:
            eta_res = train_and_evaluate_eta_models(
                train_df, val_df, test_df, random_seed=int(run.random_seed or 42)
            )
            compared_bundle["eta"] = eta_res["algorithms_compared"]
            eta_bundle = {
                "pipeline": eta_res["pipeline"],
                "task_type": "END_TO_END_ETA",
                "algorithm": eta_res["selected_algorithm"],
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "residual_quantiles": eta_res["residual_quantiles"],
                "global_importance": eta_res["global_importance"],
            }
            eta_reg = register_candidate_model(
                db,
                model_name="logiflows-eta-regressor",
                model_version=f"{version_ts}-eta",
                task_type="END_TO_END_ETA",
                algorithm=eta_res["selected_algorithm"],
                training_run_id=run.id,
                dataset_version_id=dv_rec.id,
                scope_organization_id=org_scope,
                data_source=data_source,
                is_synthetic=is_synthetic,
                training_record_count=len(train_df),
                feature_names=ALL_MODEL_FEATURES,
                evaluation_metrics=eta_res["evaluation_metrics"],
                baseline_comparison=eta_res["baseline_comparison"],
                residual_quantiles=eta_res["residual_quantiles"],
                global_importance=eta_res["global_importance"],
                artifact_bundle=eta_bundle,
                beats_baseline=eta_res["beats_baseline"],
            )
            registered_models.append(eta_reg)
            run.selected_model_id = eta_reg.id
            summary_bundle["eta"] = {
                "model_id": eta_reg.id,
                "selected_algorithm": eta_res["selected_algorithm"],
                "beats_baseline": eta_res["beats_baseline"],
                "test_mae_seconds": eta_res["evaluation_metrics"]["test"]["mae_seconds"],
                "baseline_test_mae_seconds": eta_res["baseline_comparison"]["baseline_test"]["mae_seconds"],
                "interval_coverage_pct": eta_res["evaluation_metrics"]["uncertainty_interval"]["empirical_test_coverage_pct"],
            }

            if auto_activate_if_better and eta_res["beats_baseline"] and actor is not None:
                try:
                    activate_model_version(db, actor=actor, model_id=eta_reg.id, reason="Auto-promoted after beating baseline")
                except Exception:
                    pass

        if task_req in {"FULL_SUITE", "DELAY_CLASSIFICATION"}:
            delay_res = train_and_evaluate_delay_models(
                train_df, val_df, test_df, random_seed=int(run.random_seed or 42)
            )
            compared_bundle["delay"] = delay_res["algorithms_compared"]
            delay_bundle = {
                "pipeline": delay_res["pipeline"],
                "task_type": "DELAY_CLASSIFICATION",
                "algorithm": delay_res["selected_algorithm"],
                "feature_schema_version": FEATURE_SCHEMA_VERSION,
                "tuned_threshold": delay_res["tuned_threshold"],
                "global_importance": delay_res["global_importance"],
            }
            delay_reg = register_candidate_model(
                db,
                model_name="logiflows-delay-classifier",
                model_version=f"{version_ts}-delay",
                task_type="DELAY_CLASSIFICATION",
                algorithm=delay_res["selected_algorithm"],
                training_run_id=run.id,
                dataset_version_id=dv_rec.id,
                scope_organization_id=org_scope,
                data_source=data_source,
                is_synthetic=is_synthetic,
                training_record_count=len(train_df),
                feature_names=ALL_MODEL_FEATURES,
                evaluation_metrics=delay_res["evaluation_metrics"],
                baseline_comparison=delay_res["baseline_comparison"],
                residual_quantiles=None,
                global_importance=delay_res["global_importance"],
                artifact_bundle=delay_bundle,
                beats_baseline=delay_res["beats_baseline"],
            )
            registered_models.append(delay_reg)
            summary_bundle["delay"] = {
                "model_id": delay_reg.id,
                "selected_algorithm": delay_res["selected_algorithm"],
                "beats_baseline": delay_res["beats_baseline"],
                "test_roc_auc": delay_res["evaluation_metrics"]["test"]["roc_auc"],
                "test_pr_auc": delay_res["evaluation_metrics"]["test"]["pr_auc"],
                "test_brier_score": delay_res["evaluation_metrics"]["test"]["brier_score"],
                "test_f1": delay_res["evaluation_metrics"]["test"]["f1"],
            }

            if auto_activate_if_better and delay_res["beats_baseline"] and actor is not None:
                try:
                    activate_model_version(db, actor=actor, model_id=delay_reg.id, reason="Auto-promoted after beating baseline")
                except Exception:
                    pass

        run.algorithms_compared_json = json.dumps(compared_bundle)
        run.comparison_summary_json = json.dumps(summary_bundle)
        run.status = "COMPLETED"
        run.completed_at = datetime.now(timezone.utc)
        run.duration_seconds = round(time.perf_counter() - t0, 2)
        db.commit()
        db.refresh(run)
        return run

    except Exception as exc:
        db.rollback()
        failed_run = db.query(MLTrainingRun).filter(MLTrainingRun.id == training_run_id).first()
        if failed_run:
            failed_run.status = "FAILED"
            failed_run.error_message = str(exc)[:1000]
            failed_run.completed_at = datetime.now(timezone.utc)
            failed_run.duration_seconds = round(time.perf_counter() - t0, 2)
            db.commit()
            db.refresh(failed_run)
            return failed_run
        raise
