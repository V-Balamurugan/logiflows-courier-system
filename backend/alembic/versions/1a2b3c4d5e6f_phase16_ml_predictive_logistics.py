"""phase16_ml_predictive_logistics

Revision ID: 1a2b3c4d5e6f
Revises: 9c4d3e0f2b55
Create Date: 2026-12-07 13:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "1a2b3c4d5e6f"
down_revision: Union[str, Sequence[str], None] = "9c4d3e0f2b55"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create Phase 16 ML dataset, training run, governed registry, prediction persistence, alerts, monitoring & background job tables."""
    op.create_table(
        "ml_dataset_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dataset_version", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("data_source", sa.String(length=32), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("shipment_count", sa.Integer(), nullable=False),
        sa.Column("feature_count", sa.Integer(), nullable=False),
        sa.Column("feature_schema_version", sa.String(length=32), nullable=False),
        sa.Column("date_range_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("date_range_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False),
        sa.Column("validation_report_json", sa.Text(), nullable=True),
        sa.Column("artifact_path", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_version"),
    )
    op.create_index("ix_ml_dataset_versions_id", "ml_dataset_versions", ["id"], unique=False)
    op.create_index("ix_ml_dataset_versions_dataset_version", "ml_dataset_versions", ["dataset_version"], unique=True)
    op.create_index("ix_ml_dataset_versions_organization_id", "ml_dataset_versions", ["organization_id"], unique=False)
    op.create_index("ix_ml_dataset_versions_data_source", "ml_dataset_versions", ["data_source"], unique=False)
    op.create_index("ix_ml_dataset_versions_is_synthetic", "ml_dataset_versions", ["is_synthetic"], unique=False)
    op.create_index("ix_ml_dataset_versions_created_at", "ml_dataset_versions", ["created_at"], unique=False)
    op.create_index("ix_mldv_org_source_created", "ml_dataset_versions", ["organization_id", "data_source", "created_at"], unique=False)

    op.create_table(
        "ml_training_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_code", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("dataset_version_id", sa.Integer(), nullable=True),
        sa.Column("task_type", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="QUEUED", nullable=False),
        sa.Column("data_source", sa.String(length=32), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("random_seed", sa.Integer(), nullable=False),
        sa.Column("train_count", sa.Integer(), nullable=False),
        sa.Column("val_count", sa.Integer(), nullable=False),
        sa.Column("test_count", sa.Integer(), nullable=False),
        sa.Column("algorithms_compared_json", sa.Text(), nullable=True),
        sa.Column("comparison_summary_json", sa.Text(), nullable=True),
        sa.Column("selected_model_id", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("triggered_by_id", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["dataset_version_id"], ["ml_dataset_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["triggered_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_code"),
    )
    op.create_index("ix_ml_training_runs_id", "ml_training_runs", ["id"], unique=False)
    op.create_index("ix_ml_training_runs_run_code", "ml_training_runs", ["run_code"], unique=True)
    op.create_index("ix_ml_training_runs_organization_id", "ml_training_runs", ["organization_id"], unique=False)
    op.create_index("ix_ml_training_runs_dataset_version_id", "ml_training_runs", ["dataset_version_id"], unique=False)
    op.create_index("ix_ml_training_runs_task_type", "ml_training_runs", ["task_type"], unique=False)
    op.create_index("ix_ml_training_runs_status", "ml_training_runs", ["status"], unique=False)
    op.create_index("ix_ml_training_runs_created_at", "ml_training_runs", ["created_at"], unique=False)
    op.create_index("ix_mltr_org_status_created", "ml_training_runs", ["organization_id", "status", "created_at"], unique=False)

    op.create_table(
        "ml_model_registry",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("model_version", sa.String(length=48), nullable=False),
        sa.Column("task_type", sa.String(length=40), nullable=False),
        sa.Column("scope_organization_id", sa.Integer(), nullable=True),
        sa.Column("algorithm", sa.String(length=64), nullable=False),
        sa.Column("training_run_id", sa.Integer(), nullable=True),
        sa.Column("dataset_version_id", sa.Integer(), nullable=True),
        sa.Column("data_source", sa.String(length=32), nullable=False),
        sa.Column("is_synthetic", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("training_record_count", sa.Integer(), nullable=False),
        sa.Column("feature_schema_version", sa.String(length=32), nullable=False),
        sa.Column("feature_names_json", sa.Text(), nullable=True),
        sa.Column("evaluation_metrics_json", sa.Text(), nullable=True),
        sa.Column("baseline_comparison_json", sa.Text(), nullable=True),
        sa.Column("residual_quantiles_json", sa.Text(), nullable=True),
        sa.Column("global_importance_json", sa.Text(), nullable=True),
        sa.Column("artifact_path", sa.String(length=500), nullable=True),
        sa.Column("artifact_checksum_sha256", sa.String(length=64), nullable=True),
        sa.Column("artifact_hmac_signature", sa.String(length=128), nullable=True),
        sa.Column("app_compatibility", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="CANDIDATE", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("beats_baseline", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("activation_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_by_id", sa.Integer(), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deactivation_reason", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["activated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dataset_version_id"], ["ml_dataset_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["scope_organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["training_run_id"], ["ml_training_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ml_model_registry_id", "ml_model_registry", ["id"], unique=False)
    op.create_index("ix_ml_model_registry_model_name", "ml_model_registry", ["model_name"], unique=False)
    op.create_index("ix_ml_model_registry_model_version", "ml_model_registry", ["model_version"], unique=False)
    op.create_index("ix_ml_model_registry_task_type", "ml_model_registry", ["task_type"], unique=False)
    op.create_index("ix_ml_model_registry_scope_organization_id", "ml_model_registry", ["scope_organization_id"], unique=False)
    op.create_index("ix_ml_model_registry_training_run_id", "ml_model_registry", ["training_run_id"], unique=False)
    op.create_index("ix_ml_model_registry_dataset_version_id", "ml_model_registry", ["dataset_version_id"], unique=False)
    op.create_index("ix_ml_model_registry_status", "ml_model_registry", ["status"], unique=False)
    op.create_index("ix_ml_model_registry_is_active", "ml_model_registry", ["is_active"], unique=False)
    op.create_index("ix_ml_model_registry_created_at", "ml_model_registry", ["created_at"], unique=False)
    op.create_index("ix_mlmr_task_status", "ml_model_registry", ["task_type", "status"], unique=False)
    op.create_index(
        "uq_ml_model_active_task_org",
        "ml_model_registry",
        ["task_type", "scope_organization_id"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE' AND scope_organization_id IS NOT NULL"),
        sqlite_where=sa.text("status = 'ACTIVE' AND scope_organization_id IS NOT NULL"),
    )
    op.create_index(
        "uq_ml_model_active_task_global",
        "ml_model_registry",
        ["task_type"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE' AND scope_organization_id IS NULL"),
        sqlite_where=sa.text("status = 'ACTIVE' AND scope_organization_id IS NULL"),
    )

    op.create_table(
        "ml_shipment_predictions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("parcel_id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("prediction_type", sa.String(length=40), nullable=False),
        sa.Column("shipment_stage", sa.String(length=48), nullable=False),
        sa.Column("predicted_duration_seconds", sa.Float(), nullable=False),
        sa.Column("predicted_delivery_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uncertainty_low_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uncertainty_high_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uncertainty_method", sa.String(length=48), nullable=False),
        sa.Column("confidence_level", sa.Float(), nullable=False),
        sa.Column("delay_probability", sa.Float(), nullable=True),
        sa.Column("risk_level", sa.String(length=24), nullable=False),
        sa.Column("has_promised_deadline", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("eta_model_id", sa.Integer(), nullable=True),
        sa.Column("delay_model_id", sa.Integer(), nullable=True),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("prediction_source", sa.String(length=40), nullable=False),
        sa.Column("is_fallback", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("fallback_reason", sa.String(length=255), nullable=True),
        sa.Column("trigger_event", sa.String(length=64), nullable=False),
        sa.Column("feature_snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("feature_missing_rate", sa.Float(), nullable=False),
        sa.Column("explanation_json", sa.Text(), nullable=True),
        sa.Column("customer_message", sa.String(length=500), nullable=True),
        sa.Column("inference_latency_ms", sa.Float(), nullable=False),
        sa.Column("predicted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actual_delivery_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_duration_seconds", sa.Float(), nullable=True),
        sa.Column("absolute_error_seconds", sa.Float(), nullable=True),
        sa.Column("was_delayed_actual", sa.Boolean(), nullable=True),
        sa.Column("within_interval_actual", sa.Boolean(), nullable=True),
        sa.Column("outcome_recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["delay_model_id"], ["ml_model_registry.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["eta_model_id"], ["ml_model_registry.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ml_shipment_predictions_id", "ml_shipment_predictions", ["id"], unique=False)
    op.create_index("ix_ml_shipment_predictions_parcel_id", "ml_shipment_predictions", ["parcel_id"], unique=False)
    op.create_index("ix_ml_shipment_predictions_organization_id", "ml_shipment_predictions", ["organization_id"], unique=False)
    op.create_index("ix_ml_shipment_predictions_branch_id", "ml_shipment_predictions", ["branch_id"], unique=False)
    op.create_index("ix_ml_shipment_predictions_shipment_stage", "ml_shipment_predictions", ["shipment_stage"], unique=False)
    op.create_index("ix_ml_shipment_predictions_risk_level", "ml_shipment_predictions", ["risk_level"], unique=False)
    op.create_index("ix_ml_shipment_predictions_prediction_source", "ml_shipment_predictions", ["prediction_source"], unique=False)
    op.create_index("ix_ml_shipment_predictions_feature_snapshot_hash", "ml_shipment_predictions", ["feature_snapshot_hash"], unique=False)
    op.create_index("ix_ml_shipment_predictions_predicted_at", "ml_shipment_predictions", ["predicted_at"], unique=False)
    op.create_index("ix_mlsp_parcel_pred_at", "ml_shipment_predictions", ["parcel_id", "predicted_at"], unique=False)
    op.create_index("ix_mlsp_org_risk_pred_at", "ml_shipment_predictions", ["organization_id", "risk_level", "predicted_at"], unique=False)

    op.create_table(
        "ml_stage_predictions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("shipment_prediction_id", sa.Integer(), nullable=False),
        sa.Column("parcel_id", sa.Integer(), nullable=False),
        sa.Column("stage_name", sa.String(length=48), nullable=False),
        sa.Column("stage_order", sa.Integer(), nullable=False),
        sa.Column("is_completed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_skipped", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("predicted_duration_seconds", sa.Float(), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("prediction_source", sa.String(length=40), nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["shipment_prediction_id"], ["ml_shipment_predictions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ml_stage_predictions_id", "ml_stage_predictions", ["id"], unique=False)
    op.create_index("ix_ml_stage_predictions_shipment_prediction_id", "ml_stage_predictions", ["shipment_prediction_id"], unique=False)
    op.create_index("ix_ml_stage_predictions_parcel_id", "ml_stage_predictions", ["parcel_id"], unique=False)
    op.create_index("ix_mlstp_pred_stage", "ml_stage_predictions", ["shipment_prediction_id", "stage_order"], unique=False)

    op.create_table(
        "ml_delay_risk_alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("parcel_id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("shipment_prediction_id", sa.Integer(), nullable=True),
        sa.Column("risk_level", sa.String(length=24), nullable=False),
        sa.Column("delay_probability", sa.Float(), nullable=False),
        sa.Column("predicted_delay_minutes", sa.Float(), nullable=True),
        sa.Column("dedup_key", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="OPEN", nullable=False),
        sa.Column("recommended_action", sa.String(length=255), nullable=False),
        sa.Column("reasons_json", sa.Text(), nullable=True),
        sa.Column("notification_sent", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("customer_eta_notified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("acknowledged_by_id", sa.Integer(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["acknowledged_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["shipment_prediction_id"], ["ml_shipment_predictions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedup_key"),
    )
    op.create_index("ix_ml_delay_risk_alerts_id", "ml_delay_risk_alerts", ["id"], unique=False)
    op.create_index("ix_ml_delay_risk_alerts_parcel_id", "ml_delay_risk_alerts", ["parcel_id"], unique=False)
    op.create_index("ix_ml_delay_risk_alerts_organization_id", "ml_delay_risk_alerts", ["organization_id"], unique=False)
    op.create_index("ix_ml_delay_risk_alerts_branch_id", "ml_delay_risk_alerts", ["branch_id"], unique=False)
    op.create_index("ix_ml_delay_risk_alerts_risk_level", "ml_delay_risk_alerts", ["risk_level"], unique=False)
    op.create_index("ix_ml_delay_risk_alerts_dedup_key", "ml_delay_risk_alerts", ["dedup_key"], unique=True)
    op.create_index("ix_ml_delay_risk_alerts_status", "ml_delay_risk_alerts", ["status"], unique=False)
    op.create_index("ix_ml_delay_risk_alerts_created_at", "ml_delay_risk_alerts", ["created_at"], unique=False)
    op.create_index("ix_mldra_org_status_risk", "ml_delay_risk_alerts", ["organization_id", "status", "risk_level"], unique=False)

    op.create_table(
        "ml_monitoring_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("model_id", sa.Integer(), nullable=True),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("prediction_count", sa.Integer(), nullable=False),
        sa.Column("failure_count", sa.Integer(), nullable=False),
        sa.Column("fallback_count", sa.Integer(), nullable=False),
        sa.Column("avg_latency_ms", sa.Float(), nullable=False),
        sa.Column("p95_latency_ms", sa.Float(), nullable=False),
        sa.Column("feature_missing_rate", sa.Float(), nullable=False),
        sa.Column("mae_seconds", sa.Float(), nullable=True),
        sa.Column("rmse_seconds", sa.Float(), nullable=True),
        sa.Column("interval_coverage_pct", sa.Float(), nullable=True),
        sa.Column("brier_score", sa.Float(), nullable=True),
        sa.Column("drift_psi_max", sa.Float(), nullable=True),
        sa.Column("drift_detected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("degradation_detected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("details_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["model_id"], ["ml_model_registry.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ml_monitoring_snapshots_id", "ml_monitoring_snapshots", ["id"], unique=False)
    op.create_index("ix_ml_monitoring_snapshots_organization_id", "ml_monitoring_snapshots", ["organization_id"], unique=False)
    op.create_index("ix_ml_monitoring_snapshots_model_id", "ml_monitoring_snapshots", ["model_id"], unique=False)
    op.create_index("ix_ml_monitoring_snapshots_created_at", "ml_monitoring_snapshots", ["created_at"], unique=False)
    op.create_index("ix_mlms_org_created", "ml_monitoring_snapshots", ["organization_id", "created_at"], unique=False)

    op.create_table(
        "ml_background_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("training_run_id", sa.Integer(), nullable=True),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("job_type", sa.String(length=48), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="QUEUED", nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_by", sa.String(length=100), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="3", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["training_run_id"], ["ml_training_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ml_background_jobs_id", "ml_background_jobs", ["id"], unique=False)
    op.create_index("ix_ml_background_jobs_training_run_id", "ml_background_jobs", ["training_run_id"], unique=False)
    op.create_index("ix_ml_background_jobs_organization_id", "ml_background_jobs", ["organization_id"], unique=False)
    op.create_index("ix_ml_background_jobs_status", "ml_background_jobs", ["status"], unique=False)
    op.create_index("ix_mlbj_status_sched_lease", "ml_background_jobs", ["status", "scheduled_at", "lease_expires_at"], unique=False)


def downgrade() -> None:
    op.drop_table("ml_background_jobs")
    op.drop_table("ml_monitoring_snapshots")
    op.drop_table("ml_delay_risk_alerts")
    op.drop_table("ml_stage_predictions")
    op.drop_table("ml_shipment_predictions")
    op.drop_table("ml_model_registry")
    op.drop_table("ml_training_runs")
    op.drop_table("ml_dataset_versions")
