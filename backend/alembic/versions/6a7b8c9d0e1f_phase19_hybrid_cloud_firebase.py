"""Phase 19: Hybrid Cloud Firebase Identity Mapping, FCM Device Tokens, and Authorized Realtime GPS Sessions."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6a7b8c9d0e1f"
down_revision: Union[str, Sequence[str], None] = "5e6f7a8b9c0d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute(sa.text("ALTER TYPE notificationprovider ADD VALUE IF NOT EXISTS 'FCM'"))

    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("firebase_uid", sa.String(length=128), nullable=True))
        batch_op.add_column(
            sa.Column("firebase_email_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )
        batch_op.add_column(
            sa.Column("auth_provider", sa.String(length=24), server_default="jwt", nullable=False)
        )
        batch_op.add_column(sa.Column("firebase_linked_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_users_firebase_uid", ["firebase_uid"], unique=True)

    op.create_table(
        "fcm_device_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("token", sa.String(length=512), nullable=False),
        sa.Column("device_platform", sa.String(length=24), server_default="WEB", nullable=False),
        sa.Column("device_label", sa.String(length=120), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_fcm_device_tokens_id", "fcm_device_tokens", ["id"])
    op.create_index("ix_fcm_device_tokens_user_id", "fcm_device_tokens", ["user_id"])
    op.create_index("ix_fcm_device_tokens_organization_id", "fcm_device_tokens", ["organization_id"])
    op.create_index("ix_fcm_device_tokens_token", "fcm_device_tokens", ["token"], unique=True)
    op.create_index("ix_fcm_user_active", "fcm_device_tokens", ["user_id", "is_active"])

    op.create_table(
        "firebase_tracking_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_key", sa.String(length=96), nullable=False),
        sa.Column(
            "organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("route_id", sa.Integer(), sa.ForeignKey("delivery_routes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tracking_number", sa.String(length=64), nullable=True),
        sa.Column("agent_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("firebase_agent_uid", sa.String(length=128), nullable=True),
        sa.Column("customer_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("firebase_customer_uid", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="ACTIVE", nullable=False),
        sa.Column("rtdb_path", sa.String(length=255), nullable=False),
        sa.Column("update_interval_seconds", sa.Integer(), server_default="30", nullable=False),
        sa.Column("is_simulated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_ping_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_latitude", sa.Float(), nullable=True),
        sa.Column("last_longitude", sa.Float(), nullable=True),
        sa.Column("last_accuracy_m", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_firebase_tracking_sessions_id", "firebase_tracking_sessions", ["id"])
    op.create_index("ix_firebase_tracking_sessions_session_key", "firebase_tracking_sessions", ["session_key"], unique=True)
    op.create_index("ix_firebase_tracking_sessions_organization_id", "firebase_tracking_sessions", ["organization_id"])
    op.create_index("ix_firebase_tracking_sessions_route_id", "firebase_tracking_sessions", ["route_id"])
    op.create_index("ix_firebase_tracking_sessions_parcel_id", "firebase_tracking_sessions", ["parcel_id"])
    op.create_index("ix_firebase_tracking_sessions_tracking_number", "firebase_tracking_sessions", ["tracking_number"])
    op.create_index("ix_firebase_tracking_sessions_agent_user_id", "firebase_tracking_sessions", ["agent_user_id"])
    op.create_index("ix_firebase_tracking_sessions_firebase_agent_uid", "firebase_tracking_sessions", ["firebase_agent_uid"])
    op.create_index("ix_firebase_tracking_sessions_customer_user_id", "firebase_tracking_sessions", ["customer_user_id"])
    op.create_index("ix_firebase_tracking_sessions_status", "firebase_tracking_sessions", ["status"])
    op.create_index("ix_firebase_tracking_sessions_expires_at", "firebase_tracking_sessions", ["expires_at"])
    op.create_index("ix_fb_track_route_status", "firebase_tracking_sessions", ["route_id", "status"])
    op.create_index("ix_fb_track_org_status", "firebase_tracking_sessions", ["organization_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_fb_track_org_status", table_name="firebase_tracking_sessions")
    op.drop_index("ix_fb_track_route_status", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_expires_at", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_status", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_customer_user_id", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_firebase_agent_uid", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_agent_user_id", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_tracking_number", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_parcel_id", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_route_id", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_organization_id", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_session_key", table_name="firebase_tracking_sessions")
    op.drop_index("ix_firebase_tracking_sessions_id", table_name="firebase_tracking_sessions")
    op.drop_table("firebase_tracking_sessions")

    op.drop_index("ix_fcm_user_active", table_name="fcm_device_tokens")
    op.drop_index("ix_fcm_device_tokens_token", table_name="fcm_device_tokens")
    op.drop_index("ix_fcm_device_tokens_organization_id", table_name="fcm_device_tokens")
    op.drop_index("ix_fcm_device_tokens_user_id", table_name="fcm_device_tokens")
    op.drop_index("ix_fcm_device_tokens_id", table_name="fcm_device_tokens")
    op.drop_table("fcm_device_tokens")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_firebase_uid")
        batch_op.drop_column("firebase_linked_at")
        batch_op.drop_column("auth_provider")
        batch_op.drop_column("firebase_email_verified")
        batch_op.drop_column("firebase_uid")
