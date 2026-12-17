"""automated_lifecycle_custody_otp_notifications_and_pg16_fix

Revision ID: 7ad1ede79338
Revises: 4603feec9abf
Create Date: 2026-12-04 15:29:48.016992

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7ad1ede79338'
down_revision: Union[str, Sequence[str], None] = '4603feec9abf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema cleanly on SQLite and PostgreSQL 16, including PG16 constraint drift resolution."""
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect == 'postgresql':
        with op.get_context().autocommit_block():
            op.execute(sa.text("ALTER TYPE notificationchannel ADD VALUE IF NOT EXISTS 'IN_APP'"))
        # Remove redundant legacy unnamed UNIQUE constraints shadowed by ix_* unique indexes
        op.execute(sa.text("ALTER TABLE agent_presences DROP CONSTRAINT IF EXISTS agent_presences_user_id_key"))
        op.execute(sa.text("ALTER TABLE pickup_requests DROP CONSTRAINT IF EXISTS pickup_requests_parcel_id_key"))
        op.execute(sa.text("ALTER TABLE shipment_journeys DROP CONSTRAINT IF EXISTS shipment_journeys_parcel_id_key"))

    op.create_table('custody_handovers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=False),
    sa.Column('parcel_id', sa.Integer(), nullable=False),
    sa.Column('branch_id', sa.Integer(), nullable=True),
    sa.Column('vehicle_id', sa.Integer(), nullable=True),
    sa.Column('manifest_id', sa.Integer(), nullable=True),
    sa.Column('handover_type', sa.String(length=48), nullable=False),
    sa.Column('status', sa.String(length=24), server_default='INITIATED', nullable=False),
    sa.Column('handover_code', sa.String(length=64), nullable=False),
    sa.Column('initiated_by_id', sa.Integer(), nullable=False),
    sa.Column('received_by_id', sa.Integer(), nullable=True),
    sa.Column('scan_id', sa.Integer(), nullable=True),
    sa.Column('qr_verified', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('latitude', sa.Float(), nullable=True),
    sa.Column('longitude', sa.Float(), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('initiated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['branch_id'], ['branches.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['initiated_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['manifest_id'], ['linehaul_manifests.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['parcel_id'], ['parcels.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['received_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['scan_id'], ['custody_scans.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['vehicle_id'], ['vehicles.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ch_org_branch_status', 'custody_handovers', ['organization_id', 'branch_id', 'status'], unique=False)
    op.create_index(op.f('ix_custody_handovers_branch_id'), 'custody_handovers', ['branch_id'], unique=False)
    op.create_index(op.f('ix_custody_handovers_handover_code'), 'custody_handovers', ['handover_code'], unique=True)
    op.create_index(op.f('ix_custody_handovers_handover_type'), 'custody_handovers', ['handover_type'], unique=False)
    op.create_index(op.f('ix_custody_handovers_id'), 'custody_handovers', ['id'], unique=False)
    op.create_index(op.f('ix_custody_handovers_initiated_by_id'), 'custody_handovers', ['initiated_by_id'], unique=False)
    op.create_index(op.f('ix_custody_handovers_organization_id'), 'custody_handovers', ['organization_id'], unique=False)
    op.create_index(op.f('ix_custody_handovers_parcel_id'), 'custody_handovers', ['parcel_id'], unique=False)
    op.create_index(op.f('ix_custody_handovers_received_by_id'), 'custody_handovers', ['received_by_id'], unique=False)
    op.create_index(op.f('ix_custody_handovers_status'), 'custody_handovers', ['status'], unique=False)
    op.create_index('uq_active_custody_handover_parcel_type', 'custody_handovers', ['parcel_id', 'handover_type'], unique=True, postgresql_where=sa.text("status = 'INITIATED'"), sqlite_where=sa.text("status = 'INITIATED'"))
    op.create_table('delivery_confirmation_sessions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=False),
    sa.Column('parcel_id', sa.Integer(), nullable=False),
    sa.Column('assignment_id', sa.Integer(), nullable=True),
    sa.Column('route_stop_id', sa.Integer(), nullable=True),
    sa.Column('agent_id', sa.Integer(), nullable=True),
    sa.Column('session_token', sa.String(length=128), nullable=False),
    sa.Column('otp_hash', sa.String(length=128), nullable=True),
    sa.Column('otp_salt', sa.String(length=64), nullable=True),
    sa.Column('otp_sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('otp_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('otp_resend_available_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('failed_attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('max_attempts', sa.Integer(), server_default='5', nullable=False),
    sa.Column('is_locked', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('recipient_name', sa.String(length=255), nullable=True),
    sa.Column('signature_data', sa.Text(), nullable=True),
    sa.Column('signature_hash', sa.String(length=128), nullable=True),
    sa.Column('photo_url', sa.Text(), nullable=True),
    sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=32), server_default='PENDING', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['agent_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['assignment_id'], ['delivery_assignments.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['parcel_id'], ['parcels.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['route_stop_id'], ['route_stops.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_dcs_parcel_status', 'delivery_confirmation_sessions', ['parcel_id', 'status'], unique=False)
    op.create_index(op.f('ix_delivery_confirmation_sessions_agent_id'), 'delivery_confirmation_sessions', ['agent_id'], unique=False)
    op.create_index(op.f('ix_delivery_confirmation_sessions_id'), 'delivery_confirmation_sessions', ['id'], unique=False)
    op.create_index(op.f('ix_delivery_confirmation_sessions_organization_id'), 'delivery_confirmation_sessions', ['organization_id'], unique=False)
    op.create_index(op.f('ix_delivery_confirmation_sessions_parcel_id'), 'delivery_confirmation_sessions', ['parcel_id'], unique=False)
    op.create_index(op.f('ix_delivery_confirmation_sessions_session_token'), 'delivery_confirmation_sessions', ['session_token'], unique=True)
    op.create_index(op.f('ix_delivery_confirmation_sessions_status'), 'delivery_confirmation_sessions', ['status'], unique=False)
    op.create_table('operational_exceptions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organization_id', sa.Integer(), nullable=False),
    sa.Column('branch_id', sa.Integer(), nullable=True),
    sa.Column('parcel_id', sa.Integer(), nullable=True),
    sa.Column('manifest_id', sa.Integer(), nullable=True),
    sa.Column('dispatch_request_id', sa.Integer(), nullable=True),
    sa.Column('exception_type', sa.String(length=64), nullable=False),
    sa.Column('severity', sa.String(length=24), server_default='HIGH', nullable=False),
    sa.Column('status', sa.String(length=24), server_default='OPEN', nullable=False),
    sa.Column('dedup_key', sa.String(length=160), nullable=True),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('assigned_to_id', sa.Integer(), nullable=True),
    sa.Column('resolved_by_id', sa.Integer(), nullable=True),
    sa.Column('resolution_notes', sa.Text(), nullable=True),
    sa.Column('metadata_json', sa.Text(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['assigned_to_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['branch_id'], ['branches.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['dispatch_request_id'], ['dispatch_requests.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['manifest_id'], ['linehaul_manifests.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['parcel_id'], ['parcels.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['resolved_by_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_oe_branch_status', 'operational_exceptions', ['branch_id', 'status'], unique=False)
    op.create_index('ix_oe_org_status_sev', 'operational_exceptions', ['organization_id', 'status', 'severity'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_assigned_to_id'), 'operational_exceptions', ['assigned_to_id'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_branch_id'), 'operational_exceptions', ['branch_id'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_created_at'), 'operational_exceptions', ['created_at'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_dedup_key'), 'operational_exceptions', ['dedup_key'], unique=True)
    op.create_index(op.f('ix_operational_exceptions_exception_type'), 'operational_exceptions', ['exception_type'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_id'), 'operational_exceptions', ['id'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_organization_id'), 'operational_exceptions', ['organization_id'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_parcel_id'), 'operational_exceptions', ['parcel_id'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_severity'), 'operational_exceptions', ['severity'], unique=False)
    op.create_index(op.f('ix_operational_exceptions_status'), 'operational_exceptions', ['status'], unique=False)
    op.add_column('dispatch_policies', sa.Column('last_mile_auto_dispatch_enabled', sa.Boolean(), server_default=sa.text('true'), nullable=False))
    if dialect == 'postgresql':
        op.alter_column('dispatch_policies', 'max_dispatch_duration_seconds', server_default='900')
    op.execute(sa.text("UPDATE dispatch_policies SET max_dispatch_duration_seconds = 900 WHERE max_dispatch_duration_seconds = 120"))

    with op.batch_alter_table('linehaul_manifest_items') as batch_op:
        batch_op.add_column(sa.Column('loaded_verified', sa.Boolean(), server_default=sa.text('false'), nullable=False))
        batch_op.add_column(sa.Column('loaded_by_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_lmi_loaded_by', 'users', ['loaded_by_id'], ['id'], ondelete='SET NULL')

    op.add_column('linehaul_manifests', sa.Column('loading_completed_at', sa.DateTime(), nullable=True))
    op.add_column('linehaul_manifests', sa.Column('unloading_completed_at', sa.DateTime(), nullable=True))

    with op.batch_alter_table('notifications') as batch_op:
        batch_op.add_column(sa.Column('target_user_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('branch_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('parcel_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('category', sa.String(length=64), server_default='GENERAL', nullable=False))
        batch_op.add_column(sa.Column('severity', sa.String(length=24), server_default='INFO', nullable=False))
        batch_op.add_column(sa.Column('title', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('action_url', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('dedup_key', sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column('is_read', sa.Boolean(), server_default=sa.text('false'), nullable=False))
        batch_op.add_column(sa.Column('read_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('metadata_json', sa.Text(), nullable=True))
        batch_op.create_foreign_key('fk_notif_target_user', 'users', ['target_user_id'], ['id'], ondelete='CASCADE')
        batch_op.create_foreign_key('fk_notif_parcel', 'parcels', ['parcel_id'], ['id'], ondelete='CASCADE')
        batch_op.create_foreign_key('fk_notif_branch', 'branches', ['branch_id'], ['id'], ondelete='SET NULL')

    op.create_index('ix_notif_user_unread_created', 'notifications', ['target_user_id', 'is_read', 'created_at'], unique=False)
    op.create_index(op.f('ix_notifications_branch_id'), 'notifications', ['branch_id'], unique=False)
    op.create_index(op.f('ix_notifications_category'), 'notifications', ['category'], unique=False)
    op.create_index(op.f('ix_notifications_dedup_key'), 'notifications', ['dedup_key'], unique=True)
    op.create_index(op.f('ix_notifications_is_read'), 'notifications', ['is_read'], unique=False)
    op.create_index(op.f('ix_notifications_parcel_id'), 'notifications', ['parcel_id'], unique=False)
    op.create_index(op.f('ix_notifications_target_user_id'), 'notifications', ['target_user_id'], unique=False)

    with op.batch_alter_table('proof_of_delivery') as batch_op:
        batch_op.add_column(sa.Column('confirmation_session_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('signature_hash', sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column('otp_verified_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('confirmation_method', sa.String(length=40), server_default='MANUAL_POD', nullable=False))
        batch_op.create_foreign_key('fk_pod_confirm_session', 'delivery_confirmation_sessions', ['confirmation_session_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_proof_of_delivery_confirmation_session_id'), 'proof_of_delivery', ['confirmation_session_id'], unique=False)
    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_proof_of_delivery_confirmation_session_id'), table_name='proof_of_delivery')
    with op.batch_alter_table('proof_of_delivery') as batch_op:
        batch_op.drop_constraint('fk_pod_confirm_session', type_='foreignkey')
        batch_op.drop_column('confirmation_method')
        batch_op.drop_column('otp_verified_at')
        batch_op.drop_column('signature_hash')
        batch_op.drop_column('confirmation_session_id')
    op.drop_index(op.f('ix_notifications_target_user_id'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_parcel_id'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_is_read'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_dedup_key'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_category'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_branch_id'), table_name='notifications')
    op.drop_index('ix_notif_user_unread_created', table_name='notifications')
    with op.batch_alter_table('notifications') as batch_op:
        batch_op.drop_constraint('fk_notif_branch', type_='foreignkey')
        batch_op.drop_constraint('fk_notif_parcel', type_='foreignkey')
        batch_op.drop_constraint('fk_notif_target_user', type_='foreignkey')
        batch_op.drop_column('metadata_json')
        batch_op.drop_column('read_at')
        batch_op.drop_column('is_read')
        batch_op.drop_column('dedup_key')
        batch_op.drop_column('action_url')
        batch_op.drop_column('title')
        batch_op.drop_column('severity')
        batch_op.drop_column('category')
        batch_op.drop_column('parcel_id')
        batch_op.drop_column('branch_id')
        batch_op.drop_column('target_user_id')
    op.drop_column('linehaul_manifests', 'unloading_completed_at')
    op.drop_column('linehaul_manifests', 'loading_completed_at')
    with op.batch_alter_table('linehaul_manifest_items') as batch_op:
        batch_op.drop_constraint('fk_lmi_loaded_by', type_='foreignkey')
        batch_op.drop_column('loaded_by_id')
        batch_op.drop_column('loaded_verified')
    op.drop_column('dispatch_policies', 'last_mile_auto_dispatch_enabled')
    op.drop_index(op.f('ix_operational_exceptions_status'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_severity'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_parcel_id'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_organization_id'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_id'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_exception_type'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_dedup_key'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_created_at'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_branch_id'), table_name='operational_exceptions')
    op.drop_index(op.f('ix_operational_exceptions_assigned_to_id'), table_name='operational_exceptions')
    op.drop_index('ix_oe_org_status_sev', table_name='operational_exceptions')
    op.drop_index('ix_oe_branch_status', table_name='operational_exceptions')
    op.drop_table('operational_exceptions')
    op.drop_index(op.f('ix_delivery_confirmation_sessions_status'), table_name='delivery_confirmation_sessions')
    op.drop_index(op.f('ix_delivery_confirmation_sessions_session_token'), table_name='delivery_confirmation_sessions')
    op.drop_index(op.f('ix_delivery_confirmation_sessions_parcel_id'), table_name='delivery_confirmation_sessions')
    op.drop_index(op.f('ix_delivery_confirmation_sessions_organization_id'), table_name='delivery_confirmation_sessions')
    op.drop_index(op.f('ix_delivery_confirmation_sessions_id'), table_name='delivery_confirmation_sessions')
    op.drop_index(op.f('ix_delivery_confirmation_sessions_agent_id'), table_name='delivery_confirmation_sessions')
    op.drop_index('ix_dcs_parcel_status', table_name='delivery_confirmation_sessions')
    op.drop_table('delivery_confirmation_sessions')
    op.drop_index('uq_active_custody_handover_parcel_type', table_name='custody_handovers', postgresql_where=sa.text("status = 'INITIATED'"), sqlite_where=sa.text("status = 'INITIATED'"))
    op.drop_index(op.f('ix_custody_handovers_status'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_received_by_id'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_parcel_id'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_organization_id'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_initiated_by_id'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_id'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_handover_type'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_handover_code'), table_name='custody_handovers')
    op.drop_index(op.f('ix_custody_handovers_branch_id'), table_name='custody_handovers')
    op.drop_index('ix_ch_org_branch_status', table_name='custody_handovers')
    op.drop_table('custody_handovers')
    # ### end Alembic commands ###
