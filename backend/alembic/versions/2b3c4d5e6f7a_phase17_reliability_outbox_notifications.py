"""phase17_reliability_outbox_notifications

Revision ID: 2b3c4d5e6f7a
Revises: 1a2b3c4d5e6f
Create Date: 2026-12-07 20:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "2b3c4d5e6f7a"
down_revision: Union[str, Sequence[str], None] = "1a2b3c4d5e6f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create Phase 17 transactional outbox, unified worker/heartbeat, idempotency, notifications & query index extensions."""
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == "postgresql":
        with op.get_context().autocommit_block():
            for val in ("WEB_PUSH", "N8N_WEBHOOK"):
                op.execute(sa.text(f"ALTER TYPE notificationchannel ADD VALUE IF NOT EXISTS '{val}'"))
            for val in ("QUEUED", "PROCESSING", "DELIVERED", "RETRY_SCHEDULED", "DEAD_LETTERED", "CANCELLED"):
                op.execute(sa.text(f"ALTER TYPE notificationstatus ADD VALUE IF NOT EXISTS '{val}'"))
            for val in ("SMTP", "WEB_PUSH", "N8N", "MOCK"):
                op.execute(sa.text(f"ALTER TYPE notificationprovider ADD VALUE IF NOT EXISTS '{val}'"))

    # 1. Extend users (preferred language EN/TA)
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("preferred_language", sa.String(length=8), server_default="en", nullable=False)
        )

    # 2. Extend dispatch_policies (flexible company workflow & notification policies)
    with op.batch_alter_table("dispatch_policies") as batch_op:
        batch_op.add_column(
            sa.Column("workflow_mode_override", sa.String(length=32), server_default="MANUAL_FIRST", nullable=False)
        )
        batch_op.add_column(
            sa.Column("operating_hours_start", sa.String(length=8), server_default="06:00", nullable=False)
        )
        batch_op.add_column(
            sa.Column("operating_hours_end", sa.String(length=8), server_default="22:00", nullable=False)
        )
        batch_op.add_column(sa.Column("escalation_notify_roles_json", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("customer_eta_visibility", sa.Boolean(), server_default=sa.text("true"), nullable=False)
        )
        batch_op.add_column(
            sa.Column("linehaul_auto_recommend", sa.Boolean(), server_default=sa.text("true"), nullable=False)
        )
        batch_op.add_column(sa.Column("notification_channels_json", sa.Text(), nullable=True))

    # 3. Extend notifications lifecycle & retry columns
    with op.batch_alter_table("notifications") as batch_op:
        if dialect != "postgresql":
            batch_op.alter_column(
                "channel",
                existing_type=sa.Enum("SMS", "WHATSAPP", "EMAIL", "IN_APP", name="notificationchannel"),
                type_=sa.Enum("SMS", "WHATSAPP", "EMAIL", "IN_APP", "WEB_PUSH", "N8N_WEBHOOK", name="notificationchannel"),
                existing_nullable=False,
            )
            batch_op.alter_column(
                "status",
                existing_type=sa.Enum("PENDING", "SENT", "FAILED", name="notificationstatus"),
                type_=sa.Enum(
                    "PENDING",
                    "QUEUED",
                    "PROCESSING",
                    "SENT",
                    "DELIVERED",
                    "FAILED",
                    "RETRY_SCHEDULED",
                    "DEAD_LETTERED",
                    "CANCELLED",
                    name="notificationstatus",
                ),
                existing_nullable=False,
            )
            batch_op.alter_column(
                "provider",
                existing_type=sa.Enum("CONSOLE", "MSG91", "GUPSHUP", "TWILIO", name="notificationprovider"),
                type_=sa.Enum("CONSOLE", "SMTP", "MSG91", "GUPSHUP", "TWILIO", "WEB_PUSH", "N8N", "MOCK", name="notificationprovider"),
                existing_nullable=False,
            )
        batch_op.add_column(sa.Column("related_assignment_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("language", sa.String(length=8), server_default="en", nullable=False))
        batch_op.add_column(sa.Column("template_version", sa.Integer(), server_default="1", nullable=False))
        batch_op.add_column(sa.Column("template_params_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("provider_message_id", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False))
        batch_op.add_column(sa.Column("max_attempts", sa.Integer(), server_default="4", nullable=False))
        batch_op.add_column(sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("dead_lettered_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key(
            "fk_notif_assignment",
            "delivery_assignments",
            ["related_assignment_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_index("ix_notifications_related_assignment_id", "notifications", ["related_assignment_id"], unique=False)
    op.create_index("ix_notifications_provider_message_id", "notifications", ["provider_message_id"], unique=False)
    op.create_index("ix_notifications_next_retry_at", "notifications", ["next_retry_at"], unique=False)
    op.create_index("ix_notif_status_retry", "notifications", ["status", "next_retry_at"], unique=False)
    op.create_index("ix_notif_org_cat_created", "notifications", ["organization_id", "category", "created_at"], unique=False)

    # 4. Query optimization composite indexes on parcels & driver_locations
    op.create_index("ix_parcels_booking_org_created", "parcels", ["booking_organization_id", "created_at"], unique=False)
    op.create_index(
        "ix_parcels_owner_org_status_created",
        "parcels",
        ["current_owner_organization_id", "delivery_status", "created_at"],
        unique=False,
    )
    op.create_index("ix_driver_locations_driver_recorded", "driver_locations", ["driver_id", "recorded_at"], unique=False)
    op.create_index("ix_driver_locations_route_recorded", "driver_locations", ["route_id", "recorded_at"], unique=False)

    # 5. domain_outbox_events
    op.create_table(
        "domain_outbox_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.String(length=16), server_default="1.0", nullable=False),
        sa.Column("aggregate_type", sa.String(length=48), nullable=False),
        sa.Column("aggregate_id", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("target_user_id", sa.Integer(), nullable=True),
        sa.Column("tracking_number", sa.String(length=64), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="PENDING", nullable=False),
        sa.Column("claimed_by", sa.String(length=100), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="6", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dead_lettered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_domain_outbox_events_id", "domain_outbox_events", ["id"], unique=False)
    op.create_index("ix_domain_outbox_events_event_id", "domain_outbox_events", ["event_id"], unique=True)
    op.create_index("ix_domain_outbox_events_event_type", "domain_outbox_events", ["event_type"], unique=False)
    op.create_index("ix_domain_outbox_events_aggregate_type", "domain_outbox_events", ["aggregate_type"], unique=False)
    op.create_index("ix_domain_outbox_events_aggregate_id", "domain_outbox_events", ["aggregate_id"], unique=False)
    op.create_index("ix_domain_outbox_events_organization_id", "domain_outbox_events", ["organization_id"], unique=False)
    op.create_index("ix_domain_outbox_events_branch_id", "domain_outbox_events", ["branch_id"], unique=False)
    op.create_index("ix_domain_outbox_events_target_user_id", "domain_outbox_events", ["target_user_id"], unique=False)
    op.create_index("ix_domain_outbox_events_tracking_number", "domain_outbox_events", ["tracking_number"], unique=False)
    op.create_index("ix_domain_outbox_events_correlation_id", "domain_outbox_events", ["correlation_id"], unique=False)
    op.create_index("ix_domain_outbox_events_idempotency_key", "domain_outbox_events", ["idempotency_key"], unique=True)
    op.create_index("ix_domain_outbox_events_status", "domain_outbox_events", ["status"], unique=False)
    op.create_index("ix_domain_outbox_events_created_at", "domain_outbox_events", ["created_at"], unique=False)
    op.create_index("ix_dom_outbox_status_next", "domain_outbox_events", ["status", "next_attempt_at"], unique=False)
    op.create_index("ix_dom_outbox_tn_id", "domain_outbox_events", ["tracking_number", "id"], unique=False)
    op.create_index("ix_dom_outbox_org_id", "domain_outbox_events", ["organization_id", "id"], unique=False)
    op.create_index("ix_dom_outbox_user_id", "domain_outbox_events", ["target_user_id", "id"], unique=False)

    # 6. platform_background_jobs
    op.create_table(
        "platform_background_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_type", sa.String(length=48), nullable=False),
        sa.Column("priority", sa.Integer(), server_default="5", nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("parcel_id", sa.Integer(), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="QUEUED", nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_by", sa.String(length=100), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("timeout_seconds", sa.Integer(), server_default="30", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="5", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("dead_letter_reason", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_platform_background_jobs_id", "platform_background_jobs", ["id"], unique=False)
    op.create_index("ix_platform_background_jobs_job_type", "platform_background_jobs", ["job_type"], unique=False)
    op.create_index("ix_platform_background_jobs_priority", "platform_background_jobs", ["priority"], unique=False)
    op.create_index("ix_platform_background_jobs_organization_id", "platform_background_jobs", ["organization_id"], unique=False)
    op.create_index("ix_platform_background_jobs_parcel_id", "platform_background_jobs", ["parcel_id"], unique=False)
    op.create_index("ix_platform_background_jobs_status", "platform_background_jobs", ["status"], unique=False)
    op.create_index("ix_platform_background_jobs_scheduled_at", "platform_background_jobs", ["scheduled_at"], unique=False)
    op.create_index("ix_platform_background_jobs_idempotency_key", "platform_background_jobs", ["idempotency_key"], unique=True)
    op.create_index(
        "ix_pbj_claim",
        "platform_background_jobs",
        ["status", "priority", "scheduled_at", "lease_expires_at"],
        unique=False,
    )
    op.create_index("ix_pbj_org_type", "platform_background_jobs", ["organization_id", "job_type", "status"], unique=False)

    # 7. worker_heartbeats
    op.create_table(
        "worker_heartbeats",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.String(length=100), nullable=False),
        sa.Column("worker_type", sa.String(length=40), server_default="PLATFORM", nullable=False),
        sa.Column("hostname", sa.String(length=120), nullable=True),
        sa.Column("pid", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="ALIVE", nullable=False),
        sa.Column("processed_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failed_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_job_id", sa.Integer(), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_worker_heartbeats_id", "worker_heartbeats", ["id"], unique=False)
    op.create_index("ix_worker_heartbeats_worker_id", "worker_heartbeats", ["worker_id"], unique=True)
    op.create_index("ix_worker_heartbeats_status", "worker_heartbeats", ["status"], unique=False)
    op.create_index("ix_worker_heartbeats_last_heartbeat_at", "worker_heartbeats", ["last_heartbeat_at"], unique=False)

    # 8. idempotency_records
    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lookup_key", sa.String(length=240), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body_json", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_idempotency_records_id", "idempotency_records", ["id"], unique=False)
    op.create_index("ix_idempotency_records_lookup_key", "idempotency_records", ["lookup_key"], unique=True)
    op.create_index("ix_idempotency_records_actor_user_id", "idempotency_records", ["actor_user_id"], unique=False)
    op.create_index("ix_idempotency_records_scope", "idempotency_records", ["scope"], unique=False)
    op.create_index("ix_idempotency_records_idempotency_key", "idempotency_records", ["idempotency_key"], unique=False)
    op.create_index("ix_idempotency_records_expires_at", "idempotency_records", ["expires_at"], unique=False)

    # 9. notification_preferences
    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("preferred_language", sa.String(length=8), server_default="en", nullable=False),
        sa.Column("in_app_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("email_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sms_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("web_push_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("n8n_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("category_preferences_json", sa.Text(), nullable=True),
        sa.Column("quiet_hours_start", sa.String(length=8), nullable=True),
        sa.Column("quiet_hours_end", sa.String(length=8), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notification_preferences_id", "notification_preferences", ["id"], unique=False)
    op.create_index("ix_notification_preferences_user_id", "notification_preferences", ["user_id"], unique=True)

    # 10. notification_templates
    op.create_table(
        "notification_templates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("template_code", sa.String(length=80), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("channel", sa.String(length=24), server_default="IN_APP", nullable=False),
        sa.Column("title_template", sa.String(length=240), nullable=False),
        sa.Column("body_template", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template_code", "language", "version", "channel", name="uq_notif_tpl_code_lang_ver_ch"),
    )
    op.create_index("ix_notification_templates_id", "notification_templates", ["id"], unique=False)
    op.create_index("ix_notification_templates_template_code", "notification_templates", ["template_code"], unique=False)
    op.create_index("ix_notification_templates_language", "notification_templates", ["language"], unique=False)

    # 11. notification_delivery_attempts
    op.create_table(
        "notification_delivery_attempts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("notification_id", sa.Integer(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("provider_message_id", sa.String(length=160), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("http_status_code", sa.Integer(), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("confirmed_delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["notification_id"], ["notifications.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notification_delivery_attempts_id", "notification_delivery_attempts", ["id"], unique=False)
    op.create_index(
        "ix_notification_delivery_attempts_notification_id",
        "notification_delivery_attempts",
        ["notification_id"],
        unique=False,
    )
    op.create_index("ix_notification_delivery_attempts_status", "notification_delivery_attempts", ["status"], unique=False)
    op.create_index(
        "ix_notification_delivery_attempts_provider_message_id",
        "notification_delivery_attempts",
        ["provider_message_id"],
        unique=False,
    )
    op.create_index(
        "ix_notification_delivery_attempts_attempted_at",
        "notification_delivery_attempts",
        ["attempted_at"],
        unique=False,
    )

    # 12. notification_provider_health
    op.create_table(
        "notification_provider_health",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider_name", sa.String(length=32), nullable=False),
        sa.Column("circuit_state", sa.String(length=16), server_default="CLOSED", nullable=False),
        sa.Column("failure_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("consecutive_successes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_sent", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_delivered", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_failed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("open_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notification_provider_health_id", "notification_provider_health", ["id"], unique=False)
    op.create_index(
        "ix_notification_provider_health_provider_name",
        "notification_provider_health",
        ["provider_name"],
        unique=True,
    )

    # 13. webhook_replay_nonces
    op.create_table(
        "webhook_replay_nonces",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("nonce", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_webhook_replay_nonces_id", "webhook_replay_nonces", ["id"], unique=False)
    op.create_index("ix_webhook_replay_nonces_source", "webhook_replay_nonces", ["source"], unique=False)
    op.create_index("ix_webhook_replay_nonces_nonce", "webhook_replay_nonces", ["nonce"], unique=True)
    op.create_index("ix_webhook_replay_nonces_expires_at", "webhook_replay_nonces", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_table("webhook_replay_nonces")
    op.drop_table("notification_provider_health")
    op.drop_table("notification_delivery_attempts")
    op.drop_table("notification_templates")
    op.drop_table("notification_preferences")
    op.drop_table("idempotency_records")
    op.drop_table("worker_heartbeats")
    op.drop_table("platform_background_jobs")
    op.drop_table("domain_outbox_events")

    op.drop_index("ix_driver_locations_route_recorded", table_name="driver_locations")
    op.drop_index("ix_driver_locations_driver_recorded", table_name="driver_locations")
    op.drop_index("ix_parcels_owner_org_status_created", table_name="parcels")
    op.drop_index("ix_parcels_booking_org_created", table_name="parcels")

    op.drop_index("ix_notif_org_cat_created", table_name="notifications")
    op.drop_index("ix_notif_status_retry", table_name="notifications")
    op.drop_index("ix_notifications_next_retry_at", table_name="notifications")
    op.drop_index("ix_notifications_provider_message_id", table_name="notifications")
    op.drop_index("ix_notifications_related_assignment_id", table_name="notifications")
    with op.batch_alter_table("notifications") as batch_op:
        batch_op.drop_constraint("fk_notif_assignment", type_="foreignkey")
        for col in (
            "dead_lettered_at",
            "delivered_at",
            "next_retry_at",
            "last_attempt_at",
            "max_attempts",
            "attempt_count",
            "provider_message_id",
            "template_params_json",
            "template_version",
            "language",
            "related_assignment_id",
        ):
            batch_op.drop_column(col)

    with op.batch_alter_table("dispatch_policies") as batch_op:
        for col in (
            "notification_channels_json",
            "linehaul_auto_recommend",
            "customer_eta_visibility",
            "escalation_notify_roles_json",
            "operating_hours_end",
            "operating_hours_start",
            "workflow_mode_override",
        ):
            batch_op.drop_column(col)

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("preferred_language")
