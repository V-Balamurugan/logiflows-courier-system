"""phase19_bi_analytics_thresholds_exports

Revision ID: 7c8d9e0f1a2b
Revises: 7b8c9d0e1f2a
Create Date: 2026-12-12 21:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7c8d9e0f1a2b"
down_revision: Union[str, Sequence[str], None] = "7b8c9d0e1f2a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create Phase 19 analytics threshold policies, advisory recommendations, and report export jobs tables."""
    op.create_table(
        "analytics_threshold_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True),
        sa.Column("district_code", sa.String(length=40), nullable=True),
        sa.Column("pickup_wait_threshold_min", sa.Integer(), server_default="45", nullable=False),
        sa.Column("branch_dwell_threshold_min", sa.Integer(), server_default="180", nullable=False),
        sa.Column("delay_risk_threshold", sa.Float(), server_default="0.6", nullable=False),
        sa.Column("vehicle_utilization_low_pct", sa.Float(), server_default="35.0", nullable=False),
        sa.Column("gps_stale_seconds", sa.Integer(), server_default="300", nullable=False),
        sa.Column("worker_failure_rate_pct", sa.Float(), server_default="10.0", nullable=False),
        sa.Column("cod_reconciliation_hours", sa.Integer(), server_default="24", nullable=False),
        sa.Column("cooldown_minutes", sa.Integer(), server_default="60", nullable=False),
        sa.Column("updated_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analytics_threshold_policies_id", "analytics_threshold_policies", ["id"])
    op.create_index("ix_analytics_threshold_policies_organization_id", "analytics_threshold_policies", ["organization_id"])
    op.create_index("ix_analytics_threshold_policies_district_code", "analytics_threshold_policies", ["district_code"])
    op.create_index("ix_atp_org_district", "analytics_threshold_policies", ["organization_id", "district_code"], unique=True)

    op.create_table(
        "operational_recommendations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("district_code", sa.String(length=40), nullable=True),
        sa.Column("recommendation_type", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("entity_label", sa.String(length=200), nullable=False),
        sa.Column("supporting_metric", sa.String(length=80), nullable=False),
        sa.Column("metric_value", sa.Float(), nullable=True),
        sa.Column("threshold_value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=24), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("suggested_action", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=24), server_default="MEDIUM", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="OPEN", nullable=False),
        sa.Column("dedup_key", sa.String(length=160), nullable=False),
        sa.Column("acknowledged_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_operational_recommendations_id", "operational_recommendations", ["id"])
    op.create_index("ix_operational_recommendations_organization_id", "operational_recommendations", ["organization_id"])
    op.create_index("ix_operational_recommendations_branch_id", "operational_recommendations", ["branch_id"])
    op.create_index("ix_operational_recommendations_district_code", "operational_recommendations", ["district_code"])
    op.create_index("ix_operational_recommendations_recommendation_type", "operational_recommendations", ["recommendation_type"])
    op.create_index("ix_operational_recommendations_entity_type", "operational_recommendations", ["entity_type"])
    op.create_index("ix_operational_recommendations_severity", "operational_recommendations", ["severity"])
    op.create_index("ix_operational_recommendations_status", "operational_recommendations", ["status"])
    op.create_index("ix_operational_recommendations_dedup_key", "operational_recommendations", ["dedup_key"], unique=True)
    op.create_index("ix_operational_recommendations_created_at", "operational_recommendations", ["created_at"])
    op.create_index("ix_oprec_org_status_sev", "operational_recommendations", ["organization_id", "status", "severity"])
    op.create_index("ix_oprec_branch_status", "operational_recommendations", ["branch_id", "status"])

    op.create_table(
        "analytics_export_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("export_id", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("requested_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("report_type", sa.String(length=64), nullable=False),
        sa.Column("export_format", sa.String(length=16), nullable=False),
        sa.Column("filters_json", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="COMPLETED", nullable=False),
        sa.Column("row_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("data_classification", sa.String(length=40), server_default="INTERNAL_OPERATIONAL", nullable=False),
        sa.Column("file_name", sa.String(length=160), nullable=False),
        sa.Column("content_type", sa.String(length=80), nullable=False),
        sa.Column("payload_text", sa.Text(), nullable=True),
        sa.Column("payload_base64", sa.Text(), nullable=True),
        sa.Column("download_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analytics_export_jobs_id", "analytics_export_jobs", ["id"])
    op.create_index("ix_analytics_export_jobs_export_id", "analytics_export_jobs", ["export_id"], unique=True)
    op.create_index("ix_analytics_export_jobs_organization_id", "analytics_export_jobs", ["organization_id"])
    op.create_index("ix_analytics_export_jobs_branch_id", "analytics_export_jobs", ["branch_id"])
    op.create_index("ix_analytics_export_jobs_requested_by_id", "analytics_export_jobs", ["requested_by_id"])
    op.create_index("ix_analytics_export_jobs_report_type", "analytics_export_jobs", ["report_type"])
    op.create_index("ix_analytics_export_jobs_expires_at", "analytics_export_jobs", ["expires_at"])
    op.create_index("ix_analytics_export_jobs_created_at", "analytics_export_jobs", ["created_at"])
    op.create_index("ix_aexp_org_req_created", "analytics_export_jobs", ["organization_id", "requested_by_id", "created_at"])


def downgrade() -> None:
    """Drop Phase 19 analytics tables cleanly."""
    op.drop_table("analytics_export_jobs")
    op.drop_table("operational_recommendations")
    op.drop_table("analytics_threshold_policies")
