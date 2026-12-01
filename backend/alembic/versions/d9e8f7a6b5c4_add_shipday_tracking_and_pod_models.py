"""add shipday tracking pod and telemetry models

Revision ID: d9e8f7a6b5c4
Revises: c8f1a2b3c4d5
Create Date: 2026-11-28 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'd9e8f7a6b5c4'
down_revision: Union[str, Sequence[str], None] = 'c8f1a2b3c4d5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute(
            "DO $$ BEGIN CREATE TYPE stoppriority AS ENUM ('NORMAL', 'HIGH', 'VIP', 'FRAGILE'); "
            "EXCEPTION WHEN duplicate_object THEN null; END $$;"
        )
        op.execute(
            "DO $$ BEGIN CREATE TYPE routealerttype AS ENUM ('LATE', 'OFF_ROUTE', 'STALE_GPS', 'FAILED_DELIVERY'); "
            "EXCEPTION WHEN duplicate_object THEN null; END $$;"
        )
        op.execute(
            "DO $$ BEGIN CREATE TYPE alertseverity AS ENUM ('INFO', 'WARNING', 'CRITICAL'); "
            "EXCEPTION WHEN duplicate_object THEN null; END $$;"
        )
        op.execute(
            "DO $$ BEGIN CREATE TYPE notificationchannel AS ENUM ('SMS', 'WHATSAPP', 'EMAIL'); "
            "EXCEPTION WHEN duplicate_object THEN null; END $$;"
        )
        op.execute(
            "DO $$ BEGIN CREATE TYPE notificationstatus AS ENUM ('PENDING', 'SENT', 'FAILED'); "
            "EXCEPTION WHEN duplicate_object THEN null; END $$;"
        )
        op.execute(
            "DO $$ BEGIN CREATE TYPE notificationprovider AS ENUM ('CONSOLE', 'MSG91', 'GUPSHUP', 'TWILIO'); "
            "EXCEPTION WHEN duplicate_object THEN null; END $$;"
        )

    # 1. users: shift_start, shift_end
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('shift_start', sa.String(length=8), nullable=True))
        batch_op.add_column(sa.Column('shift_end', sa.String(length=8), nullable=True))

    # 2. delivery_routes: planned_polyline, optimization_summary
    with op.batch_alter_table('delivery_routes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('planned_polyline', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('optimization_summary', sa.Text(), nullable=True))

    # 3. route_stops: priority, service_minutes
    stop_priority_enum = sa.Enum('NORMAL', 'HIGH', 'VIP', 'FRAGILE', name='stoppriority', create_type=False)
    with op.batch_alter_table('route_stops', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('priority', stop_priority_enum, server_default='NORMAL', nullable=False)
        )
        batch_op.add_column(
            sa.Column('service_minutes', sa.Float(), server_default='5.0', nullable=False)
        )

    # 4. proof_of_delivery table
    op.create_table(
        'proof_of_delivery',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('parcel_id', sa.Integer(), nullable=False),
        sa.Column('route_stop_id', sa.Integer(), nullable=True),
        sa.Column('route_id', sa.Integer(), nullable=True),
        sa.Column('driver_id', sa.Integer(), nullable=True),
        sa.Column('recipient_name', sa.String(length=255), nullable=False),
        sa.Column('signature_url', sa.Text(), nullable=True),
        sa.Column('photo_url', sa.Text(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('latitude', sa.Float(), nullable=True),
        sa.Column('longitude', sa.Float(), nullable=True),
        sa.Column('otp_verified', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('delivered_at', sa.DateTime(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['driver_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['parcel_id'], ['parcels.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['route_id'], ['delivery_routes.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['route_stop_id'], ['route_stops.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_proof_of_delivery_id'), 'proof_of_delivery', ['id'], unique=False)
    op.create_index(op.f('ix_proof_of_delivery_organization_id'), 'proof_of_delivery', ['organization_id'], unique=False)
    op.create_index(op.f('ix_proof_of_delivery_parcel_id'), 'proof_of_delivery', ['parcel_id'], unique=False)
    op.create_index(op.f('ix_proof_of_delivery_route_stop_id'), 'proof_of_delivery', ['route_stop_id'], unique=False)
    op.create_index(op.f('ix_proof_of_delivery_route_id'), 'proof_of_delivery', ['route_id'], unique=False)
    op.create_index(op.f('ix_proof_of_delivery_driver_id'), 'proof_of_delivery', ['driver_id'], unique=False)

    # 5. driver_locations table
    op.create_table(
        'driver_locations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('driver_id', sa.Integer(), nullable=False),
        sa.Column('route_id', sa.Integer(), nullable=True),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column('speed_kmh', sa.Float(), server_default='0.0', nullable=False),
        sa.Column('heading', sa.Float(), server_default='0.0', nullable=False),
        sa.Column('accuracy_m', sa.Float(), nullable=True),
        sa.Column('battery_pct', sa.Float(), nullable=True),
        sa.Column('is_charging', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('recorded_at', sa.DateTime(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['driver_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['route_id'], ['delivery_routes.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_driver_locations_id'), 'driver_locations', ['id'], unique=False)
    op.create_index(op.f('ix_driver_locations_organization_id'), 'driver_locations', ['organization_id'], unique=False)
    op.create_index(op.f('ix_driver_locations_driver_id'), 'driver_locations', ['driver_id'], unique=False)
    op.create_index(op.f('ix_driver_locations_route_id'), 'driver_locations', ['route_id'], unique=False)
    op.create_index(op.f('ix_driver_locations_recorded_at'), 'driver_locations', ['recorded_at'], unique=False)

    # 6. route_alerts table
    route_alert_type_enum = sa.Enum('LATE', 'OFF_ROUTE', 'STALE_GPS', 'FAILED_DELIVERY', name='routealerttype', create_type=False)
    alert_severity_enum = sa.Enum('INFO', 'WARNING', 'CRITICAL', name='alertseverity', create_type=False)
    op.create_table(
        'route_alerts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('driver_id', sa.Integer(), nullable=True),
        sa.Column('alert_type', route_alert_type_enum, nullable=False),
        sa.Column('severity', alert_severity_enum, server_default='WARNING', nullable=False),
        sa.Column('message', sa.String(length=500), nullable=False),
        sa.Column('metadata_json', sa.Text(), nullable=True),
        sa.Column('is_resolved', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['driver_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['route_id'], ['delivery_routes.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_route_alerts_id'), 'route_alerts', ['id'], unique=False)
    op.create_index(op.f('ix_route_alerts_organization_id'), 'route_alerts', ['organization_id'], unique=False)
    op.create_index(op.f('ix_route_alerts_route_id'), 'route_alerts', ['route_id'], unique=False)
    op.create_index(op.f('ix_route_alerts_driver_id'), 'route_alerts', ['driver_id'], unique=False)
    op.create_index(op.f('ix_route_alerts_alert_type'), 'route_alerts', ['alert_type'], unique=False)
    op.create_index(op.f('ix_route_alerts_is_resolved'), 'route_alerts', ['is_resolved'], unique=False)
    op.create_index(op.f('ix_route_alerts_created_at'), 'route_alerts', ['created_at'], unique=False)

    # 7. notifications table
    notif_channel_enum = sa.Enum('SMS', 'WHATSAPP', 'EMAIL', name='notificationchannel', create_type=False)
    notif_status_enum = sa.Enum('PENDING', 'SENT', 'FAILED', name='notificationstatus', create_type=False)
    notif_provider_enum = sa.Enum('CONSOLE', 'MSG91', 'GUPSHUP', 'TWILIO', name='notificationprovider', create_type=False)
    op.create_table(
        'notifications',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('recipient_phone', sa.String(length=50), nullable=True),
        sa.Column('recipient_email', sa.String(length=255), nullable=True),
        sa.Column('channel', notif_channel_enum, server_default='SMS', nullable=False),
        sa.Column('template_id', sa.String(length=100), nullable=True),
        sa.Column('message_body', sa.Text(), nullable=False),
        sa.Column('status', notif_status_enum, server_default='PENDING', nullable=False),
        sa.Column('provider', notif_provider_enum, server_default='CONSOLE', nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('sent_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_notifications_id'), 'notifications', ['id'], unique=False)
    op.create_index(op.f('ix_notifications_organization_id'), 'notifications', ['organization_id'], unique=False)
    op.create_index(op.f('ix_notifications_recipient_phone'), 'notifications', ['recipient_phone'], unique=False)
    op.create_index(op.f('ix_notifications_recipient_email'), 'notifications', ['recipient_email'], unique=False)
    op.create_index(op.f('ix_notifications_status'), 'notifications', ['status'], unique=False)
    op.create_index(op.f('ix_notifications_created_at'), 'notifications', ['created_at'], unique=False)

    # 8. api_keys table
    op.create_table(
        'api_keys',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('key_prefix', sa.String(length=16), nullable=False),
        sa.Column('hashed_key', sa.String(length=255), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_api_keys_id'), 'api_keys', ['id'], unique=False)
    op.create_index(op.f('ix_api_keys_key_prefix'), 'api_keys', ['key_prefix'], unique=False)
    op.create_index(op.f('ix_api_keys_organization_id'), 'api_keys', ['organization_id'], unique=False)

    # 9. webhook_endpoints table
    op.create_table(
        'webhook_endpoints',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('url', sa.String(length=500), nullable=False),
        sa.Column('secret', sa.String(length=128), nullable=False),
        sa.Column('event_types', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_webhook_endpoints_id'), 'webhook_endpoints', ['id'], unique=False)
    op.create_index(op.f('ix_webhook_endpoints_organization_id'), 'webhook_endpoints', ['organization_id'], unique=False)

    # 10. webhook_deliveries table
    op.create_table(
        'webhook_deliveries',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('webhook_endpoint_id', sa.Integer(), nullable=False),
        sa.Column('event_type', sa.String(length=64), nullable=False),
        sa.Column('payload', sa.Text(), nullable=False),
        sa.Column('response_status_code', sa.Integer(), nullable=True),
        sa.Column('response_body', sa.Text(), nullable=True),
        sa.Column('attempt_count', sa.Integer(), server_default='1', nullable=False),
        sa.Column('success', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['webhook_endpoint_id'], ['webhook_endpoints.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_webhook_deliveries_id'), 'webhook_deliveries', ['id'], unique=False)
    op.create_index(op.f('ix_webhook_deliveries_webhook_endpoint_id'), 'webhook_deliveries', ['webhook_endpoint_id'], unique=False)
    op.create_index(op.f('ix_webhook_deliveries_event_type'), 'webhook_deliveries', ['event_type'], unique=False)
    op.create_index(op.f('ix_webhook_deliveries_success'), 'webhook_deliveries', ['success'], unique=False)
    op.create_index(op.f('ix_webhook_deliveries_created_at'), 'webhook_deliveries', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_table('webhook_deliveries')
    op.drop_table('webhook_endpoints')
    op.drop_table('api_keys')
    op.drop_table('notifications')
    op.drop_table('route_alerts')
    op.drop_table('driver_locations')
    op.drop_table('proof_of_delivery')

    with op.batch_alter_table('route_stops', schema=None) as batch_op:
        batch_op.drop_column('service_minutes')
        batch_op.drop_column('priority')

    with op.batch_alter_table('delivery_routes', schema=None) as batch_op:
        batch_op.drop_column('optimization_summary')
        batch_op.drop_column('planned_polyline')

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('shift_end')
        batch_op.drop_column('shift_start')

    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for enum_name in [
            'notificationprovider',
            'notificationstatus',
            'notificationchannel',
            'alertseverity',
            'routealerttype',
            'stoppriority',
        ]:
            op.execute(f"DROP TYPE IF EXISTS {enum_name};")
