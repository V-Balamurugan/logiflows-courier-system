"""SQLAlchemy models for Phase 16 ML dataset versioning, model registry, prediction persistence, delay alerts, monitoring & background jobs."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


class MLDatasetVersion(Base):
    """Auditable versioned training/evaluation dataset snapshot with strict provenance labeling."""

    __tablename__ = "ml_dataset_versions"
    __table_args__ = (
        Index("ix_mldv_org_source_created", "organization_id", "data_source", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    dataset_version = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    data_source = Column(String(32), default="REAL_AUTHORIZED", nullable=False, index=True)  # REAL_AUTHORIZED | SYNTHETIC | MIXED_CONTROLLED
    is_synthetic = Column(Boolean, default=False, server_default=text("false"), nullable=False, index=True)
    record_count = Column(Integer, default=0, nullable=False)
    shipment_count = Column(Integer, default=0, nullable=False)
    feature_count = Column(Integer, default=0, nullable=False)
    feature_schema_version = Column(String(32), default="1.0.0", nullable=False)
    date_range_start = Column(DateTime(timezone=True), nullable=True)
    date_range_end = Column(DateTime(timezone=True), nullable=True)
    checksum_sha256 = Column(String(64), nullable=False)
    validation_status = Column(String(32), default="VALID", nullable=False)
    validation_report_json = Column(Text, nullable=True)
    artifact_path = Column(String(500), nullable=True)
    notes = Column(Text, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    organization = relationship("Organization", foreign_keys=[organization_id])
    created_by = relationship("User", foreign_keys=[created_by_id])


class MLTrainingRun(Base):
    """Durable record of model training, validation, and test comparison execution."""

    __tablename__ = "ml_training_runs"
    __table_args__ = (
        Index("ix_mltr_org_status_created", "organization_id", "status", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    run_code = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    dataset_version_id = Column(
        Integer, ForeignKey("ml_dataset_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    task_type = Column(String(40), nullable=False, index=True)  # END_TO_END_ETA | STAGE_ETA | DELAY_CLASSIFICATION | FULL_SUITE
    status = Column(String(24), default="QUEUED", server_default="QUEUED", nullable=False, index=True)  # QUEUED | RUNNING | COMPLETED | FAILED
    data_source = Column(String(32), default="REAL_AUTHORIZED", nullable=False)
    is_synthetic = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    random_seed = Column(Integer, default=42, nullable=False)
    train_count = Column(Integer, default=0, nullable=False)
    val_count = Column(Integer, default=0, nullable=False)
    test_count = Column(Integer, default=0, nullable=False)
    algorithms_compared_json = Column(Text, nullable=True)
    comparison_summary_json = Column(Text, nullable=True)
    selected_model_id = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    duration_seconds = Column(Float, nullable=True)
    triggered_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    dataset_version = relationship("MLDatasetVersion", foreign_keys=[dataset_version_id])
    triggered_by = relationship("User", foreign_keys=[triggered_by_id])


class MLModelRegistry(Base):
    """Persistent governed ML model registry with integrity digests, metrics & single-active constraints."""

    __tablename__ = "ml_model_registry"
    __table_args__ = (
        Index(
            "uq_ml_model_active_task_org",
            "task_type",
            "scope_organization_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE' AND scope_organization_id IS NOT NULL"),
            sqlite_where=text("status = 'ACTIVE' AND scope_organization_id IS NOT NULL"),
        ),
        Index(
            "uq_ml_model_active_task_global",
            "task_type",
            unique=True,
            postgresql_where=text("status = 'ACTIVE' AND scope_organization_id IS NULL"),
            sqlite_where=text("status = 'ACTIVE' AND scope_organization_id IS NULL"),
        ),
        Index("ix_mlmr_task_status", "task_type", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    model_name = Column(String(128), nullable=False, index=True)
    model_version = Column(String(48), nullable=False, index=True)
    task_type = Column(String(40), nullable=False, index=True)
    scope_organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    algorithm = Column(String(64), nullable=False)
    training_run_id = Column(
        Integer, ForeignKey("ml_training_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dataset_version_id = Column(
        Integer, ForeignKey("ml_dataset_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    data_source = Column(String(32), default="REAL_AUTHORIZED", nullable=False)
    is_synthetic = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    training_record_count = Column(Integer, default=0, nullable=False)
    feature_schema_version = Column(String(32), default="1.0.0", nullable=False)
    feature_names_json = Column(Text, nullable=True)
    evaluation_metrics_json = Column(Text, nullable=True)
    baseline_comparison_json = Column(Text, nullable=True)
    residual_quantiles_json = Column(Text, nullable=True)
    global_importance_json = Column(Text, nullable=True)
    artifact_path = Column(String(500), nullable=True)
    artifact_checksum_sha256 = Column(String(64), nullable=True)
    artifact_hmac_signature = Column(String(128), nullable=True)
    app_compatibility = Column(String(32), default="logiflows-1.0", nullable=False)
    status = Column(String(24), default="CANDIDATE", server_default="CANDIDATE", nullable=False, index=True)
    is_active = Column(Boolean, default=False, server_default=text("false"), nullable=False, index=True)
    beats_baseline = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    activation_timestamp = Column(DateTime(timezone=True), nullable=True)
    activated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    deactivated_at = Column(DateTime(timezone=True), nullable=True)
    deactivation_reason = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    scope_organization = relationship("Organization", foreign_keys=[scope_organization_id])
    activated_by = relationship("User", foreign_keys=[activated_by_id])
    training_run = relationship("MLTrainingRun", foreign_keys=[training_run_id])
    dataset_version = relationship("MLDatasetVersion", foreign_keys=[dataset_version_id])


class MLShipmentPrediction(Base):
    """Persisted point-in-time ETA, delay probability, prediction interval & outcome record."""

    __tablename__ = "ml_shipment_predictions"
    __table_args__ = (
        Index("ix_mlsp_parcel_pred_at", "parcel_id", "predicted_at"),
        Index("ix_mlsp_org_risk_pred_at", "organization_id", "risk_level", "predicted_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    prediction_type = Column(String(40), default="END_TO_END_ETA", nullable=False)
    shipment_stage = Column(String(48), nullable=False, index=True)
    predicted_duration_seconds = Column(Float, nullable=False)
    predicted_delivery_at = Column(DateTime(timezone=True), nullable=True)
    uncertainty_low_at = Column(DateTime(timezone=True), nullable=True)
    uncertainty_high_at = Column(DateTime(timezone=True), nullable=True)
    uncertainty_method = Column(String(48), default="HEURISTIC_RANGE", nullable=False)
    confidence_level = Column(Float, default=0.80, nullable=False)
    delay_probability = Column(Float, nullable=True)
    risk_level = Column(String(24), default="LOW", nullable=False, index=True)  # LOW | MEDIUM | HIGH | CRITICAL | NO_SLA
    has_promised_deadline = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    eta_model_id = Column(Integer, ForeignKey("ml_model_registry.id", ondelete="SET NULL"), nullable=True)
    delay_model_id = Column(Integer, ForeignKey("ml_model_registry.id", ondelete="SET NULL"), nullable=True)
    model_version = Column(String(64), default="DETERMINISTIC_BASELINE_V1", nullable=False)
    prediction_source = Column(String(40), default="DETERMINISTIC_BASELINE", nullable=False, index=True)
    is_fallback = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    fallback_reason = Column(String(255), nullable=True)
    trigger_event = Column(String(64), default="MANUAL_QUERY", nullable=False)
    feature_snapshot_hash = Column(String(64), nullable=False, index=True)
    feature_missing_rate = Column(Float, default=0.0, nullable=False)
    explanation_json = Column(Text, nullable=True)
    customer_message = Column(String(500), nullable=True)
    inference_latency_ms = Column(Float, default=0.0, nullable=False)
    predicted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    # Actual completed outcome fields (filled strictly post-completion, never used at prediction time)
    actual_delivery_at = Column(DateTime(timezone=True), nullable=True)
    actual_duration_seconds = Column(Float, nullable=True)
    absolute_error_seconds = Column(Float, nullable=True)
    was_delayed_actual = Column(Boolean, nullable=True)
    within_interval_actual = Column(Boolean, nullable=True)
    outcome_recorded_at = Column(DateTime(timezone=True), nullable=True)

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    stages = relationship(
        "MLStagePrediction",
        back_populates="shipment_prediction",
        cascade="all, delete-orphan",
        order_by="MLStagePrediction.stage_order.asc()",
    )


class MLStagePrediction(Base):
    """Per-stage ETA decomposition linked to an MLShipmentPrediction."""

    __tablename__ = "ml_stage_predictions"
    __table_args__ = (
        Index("ix_mlstp_pred_stage", "shipment_prediction_id", "stage_order"),
    )

    id = Column(Integer, primary_key=True, index=True)
    shipment_prediction_id = Column(
        Integer, ForeignKey("ml_shipment_predictions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    stage_name = Column(String(48), nullable=False)  # PICKUP_ETA | ORIGIN_BRANCH_ETA | BRANCH_PROCESSING | LINEHAUL_ETA | LAST_MILE_ETA
    stage_order = Column(Integer, nullable=False)
    is_completed = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    is_skipped = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    predicted_duration_seconds = Column(Float, default=0.0, nullable=False)
    model_version = Column(String(64), nullable=False)
    prediction_source = Column(String(40), nullable=False)
    notes = Column(String(255), nullable=True)

    shipment_prediction = relationship("MLShipmentPrediction", back_populates="stages")


class MLDelayRiskAlert(Base):
    """Persistent, deduplicated proactive delay risk alert triggered when threshold is crossed."""

    __tablename__ = "ml_delay_risk_alerts"
    __table_args__ = (
        Index("ix_mldra_org_status_risk", "organization_id", "status", "risk_level"),
    )

    id = Column(Integer, primary_key=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    shipment_prediction_id = Column(
        Integer, ForeignKey("ml_shipment_predictions.id", ondelete="SET NULL"), nullable=True
    )
    risk_level = Column(String(24), nullable=False, index=True)
    delay_probability = Column(Float, nullable=False)
    predicted_delay_minutes = Column(Float, nullable=True)
    dedup_key = Column(String(160), unique=True, nullable=False, index=True)
    status = Column(String(24), default="OPEN", server_default="OPEN", nullable=False, index=True)
    recommended_action = Column(String(255), nullable=False)
    reasons_json = Column(Text, nullable=True)
    notification_sent = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    customer_eta_notified = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    acknowledged_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    branch = relationship("Branch", foreign_keys=[branch_id])


class MLMonitoringSnapshot(Base):
    """Aggregated MLOps telemetry, accuracy, calibration, and data drift snapshot."""

    __tablename__ = "ml_monitoring_snapshots"
    __table_args__ = (
        Index("ix_mlms_org_created", "organization_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    model_id = Column(Integer, ForeignKey("ml_model_registry.id", ondelete="SET NULL"), nullable=True, index=True)
    window_start = Column(DateTime(timezone=True), nullable=False)
    window_end = Column(DateTime(timezone=True), nullable=False)
    prediction_count = Column(Integer, default=0, nullable=False)
    failure_count = Column(Integer, default=0, nullable=False)
    fallback_count = Column(Integer, default=0, nullable=False)
    avg_latency_ms = Column(Float, default=0.0, nullable=False)
    p95_latency_ms = Column(Float, default=0.0, nullable=False)
    feature_missing_rate = Column(Float, default=0.0, nullable=False)
    mae_seconds = Column(Float, nullable=True)
    rmse_seconds = Column(Float, nullable=True)
    interval_coverage_pct = Column(Float, nullable=True)
    brier_score = Column(Float, nullable=True)
    drift_psi_max = Column(Float, nullable=True)
    drift_detected = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    degradation_detected = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    details_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)


class MLBackgroundJob(Base):
    """Durable DB-backed ML training, evaluation & batch scoring queue processed by worker loop."""

    __tablename__ = "ml_background_jobs"
    __table_args__ = (
        Index("ix_mlbj_status_sched_lease", "status", "scheduled_at", "lease_expires_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    training_run_id = Column(
        Integer, ForeignKey("ml_training_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    job_type = Column(String(48), nullable=False)  # TRAIN_SUITE | MONITORING_SWEEP | BATCH_RECALCULATE
    payload_json = Column(Text, nullable=True)
    status = Column(String(24), default="QUEUED", server_default="QUEUED", nullable=False, index=True)
    scheduled_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    claimed_by = Column(String(100), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempt_count = Column(Integer, default=0, server_default="0", nullable=False)
    max_attempts = Column(Integer, default=3, server_default="3", nullable=False)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
