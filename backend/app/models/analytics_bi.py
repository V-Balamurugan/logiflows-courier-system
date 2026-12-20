"""Phase 19 Business Intelligence models: configurable thresholds, advisory recommendations & authorized report exports."""
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from app.database.session import Base


class AnalyticsThresholdPolicy(Base):
    """Configurable per-organization or platform-default operational alerting thresholds."""

    __tablename__ = "analytics_threshold_policies"
    __table_args__ = (
        Index("ix_atp_org_district", "organization_id", "district_code", unique=True),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    district_code = Column(String(40), nullable=True, index=True)
    pickup_wait_threshold_min = Column(Integer, default=45, server_default="45", nullable=False)
    branch_dwell_threshold_min = Column(Integer, default=180, server_default="180", nullable=False)
    delay_risk_threshold = Column(Float, default=0.60, server_default="0.60", nullable=False)
    vehicle_utilization_low_pct = Column(Float, default=35.0, server_default="35.0", nullable=False)
    gps_stale_seconds = Column(Integer, default=300, server_default="300", nullable=False)
    worker_failure_rate_pct = Column(Float, default=10.0, server_default="10.0", nullable=False)
    cod_reconciliation_hours = Column(Integer, default=24, server_default="24", nullable=False)
    cooldown_minutes = Column(Integer, default=60, server_default="60", nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class OperationalRecommendation(Base):
    """Advisory, explainable decision-support recommendation requiring human confirmation."""

    __tablename__ = "operational_recommendations"
    __table_args__ = (
        Index("ix_oprec_org_status_sev", "organization_id", "status", "severity"),
        Index("ix_oprec_branch_status", "branch_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    district_code = Column(String(40), nullable=True, index=True)
    recommendation_type = Column(String(64), nullable=False, index=True)
    entity_type = Column(String(40), nullable=False, index=True)
    entity_id = Column(String(64), nullable=False)
    entity_label = Column(String(200), nullable=False)
    supporting_metric = Column(String(80), nullable=False)
    metric_value = Column(Float, nullable=True)
    threshold_value = Column(Float, nullable=True)
    unit = Column(String(24), nullable=True)
    explanation = Column(Text, nullable=False)
    suggested_action = Column(Text, nullable=False)
    severity = Column(String(24), default="MEDIUM", server_default="MEDIUM", nullable=False, index=True)
    status = Column(String(24), default="OPEN", server_default="OPEN", nullable=False, index=True)
    dedup_key = Column(String(160), unique=True, nullable=False, index=True)
    acknowledged_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    resolved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolution_notes = Column(Text, nullable=True)
    last_triggered_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class AnalyticsExportJob(Base):
    """Authorized, expiring, audit-logged CSV/PDF report export job."""

    __tablename__ = "analytics_export_jobs"
    __table_args__ = (
        Index("ix_aexp_org_req_created", "organization_id", "requested_by_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    export_id = Column(String(64), unique=True, nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    requested_by_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    report_type = Column(String(64), nullable=False, index=True)
    export_format = Column(String(16), nullable=False)  # CSV | PDF
    filters_json = Column(Text, nullable=True)
    status = Column(String(24), default="COMPLETED", server_default="COMPLETED", nullable=False)
    row_count = Column(Integer, default=0, server_default="0", nullable=False)
    data_classification = Column(
        String(40), default="INTERNAL_OPERATIONAL", server_default="INTERNAL_OPERATIONAL", nullable=False
    )
    file_name = Column(String(160), nullable=False)
    content_type = Column(String(80), nullable=False)
    payload_text = Column(Text, nullable=True)
    payload_base64 = Column(Text, nullable=True)
    download_count = Column(Integer, default=0, server_default="0", nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
