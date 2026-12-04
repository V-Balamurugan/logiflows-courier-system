"""pickup_destination_navigation_workflow

Revision ID: 8b3c2d9e1a44
Revises: 7ad1ede79338
Create Date: 2026-12-04 20:18:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8b3c2d9e1a44'
down_revision: Union[str, Sequence[str], None] = '7ad1ede79338'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add direct delivery policy gate, logical workflow stages, destination metadata, and turn-by-turn navigation steps."""
    op.add_column(
        'dispatch_policies',
        sa.Column('allow_direct_delivery', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    )

    op.add_column(
        'parcels',
        sa.Column('direct_delivery_authorized', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    )
    op.add_column(
        'parcels',
        sa.Column('direct_delivery_reason', sa.String(length=255), nullable=True),
    )

    op.add_column(
        'delivery_routes',
        sa.Column('navigation_steps_json', sa.Text(), nullable=True),
    )

    with op.batch_alter_table('delivery_assignments') as batch_op:
        batch_op.add_column(sa.Column('workflow_stage', sa.String(length=48), server_default='ASSIGNED', nullable=False))
        batch_op.add_column(sa.Column('workflow_version', sa.Integer(), server_default='1', nullable=False))
        batch_op.add_column(sa.Column('pickup_nav_started_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('arrived_at_pickup_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('pickup_arrival_lat', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('pickup_arrival_lng', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('pickup_qr_verified_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('picked_up_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('pickup_confirmed_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('pickup_lat', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('pickup_lng', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('next_destination_type', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('next_destination_branch_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('next_destination_label', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('next_destination_address', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('next_destination_lat', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('next_destination_lng', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('next_destination_distance_km', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('next_destination_duration_min', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('transport_started_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('destination_arrived_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('destination_arrival_lat', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('destination_arrival_lng', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('active_route_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('handover_verification_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('current_custody_scan_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            'fk_assignment_pickup_confirmer', 'users', ['pickup_confirmed_by_id'], ['id'], ondelete='SET NULL'
        )
        batch_op.create_foreign_key(
            'fk_assignment_next_branch', 'branches', ['next_destination_branch_id'], ['id'], ondelete='SET NULL'
        )
        batch_op.create_foreign_key(
            'fk_assignment_active_route', 'delivery_routes', ['active_route_id'], ['id'], ondelete='SET NULL'
        )
        batch_op.create_foreign_key(
            'fk_assignment_handover', 'custody_handovers', ['handover_verification_id'], ['id'], ondelete='SET NULL'
        )
        batch_op.create_foreign_key(
            'fk_assignment_custody_scan', 'custody_scans', ['current_custody_scan_id'], ['id'], ondelete='SET NULL'
        )

    op.create_index(op.f('ix_delivery_assignments_workflow_stage'), 'delivery_assignments', ['workflow_stage'], unique=False)
    op.create_index(op.f('ix_delivery_assignments_active_route_id'), 'delivery_assignments', ['active_route_id'], unique=False)


def downgrade() -> None:
    """Revert pickup, destination selection, and navigation workflow columns cleanly."""
    op.drop_index(op.f('ix_delivery_assignments_active_route_id'), table_name='delivery_assignments')
    op.drop_index(op.f('ix_delivery_assignments_workflow_stage'), table_name='delivery_assignments')
    with op.batch_alter_table('delivery_assignments') as batch_op:
        batch_op.drop_constraint('fk_assignment_custody_scan', type_='foreignkey')
        batch_op.drop_constraint('fk_assignment_handover', type_='foreignkey')
        batch_op.drop_constraint('fk_assignment_active_route', type_='foreignkey')
        batch_op.drop_constraint('fk_assignment_next_branch', type_='foreignkey')
        batch_op.drop_constraint('fk_assignment_pickup_confirmer', type_='foreignkey')
        batch_op.drop_column('current_custody_scan_id')
        batch_op.drop_column('handover_verification_id')
        batch_op.drop_column('active_route_id')
        batch_op.drop_column('destination_arrival_lng')
        batch_op.drop_column('destination_arrival_lat')
        batch_op.drop_column('destination_arrived_at')
        batch_op.drop_column('transport_started_at')
        batch_op.drop_column('next_destination_duration_min')
        batch_op.drop_column('next_destination_distance_km')
        batch_op.drop_column('next_destination_lng')
        batch_op.drop_column('next_destination_lat')
        batch_op.drop_column('next_destination_address')
        batch_op.drop_column('next_destination_label')
        batch_op.drop_column('next_destination_branch_id')
        batch_op.drop_column('next_destination_type')
        batch_op.drop_column('pickup_lng')
        batch_op.drop_column('pickup_lat')
        batch_op.drop_column('pickup_confirmed_by_id')
        batch_op.drop_column('picked_up_at')
        batch_op.drop_column('pickup_qr_verified_at')
        batch_op.drop_column('pickup_arrival_lng')
        batch_op.drop_column('pickup_arrival_lat')
        batch_op.drop_column('arrived_at_pickup_at')
        batch_op.drop_column('pickup_nav_started_at')
        batch_op.drop_column('workflow_version')
        batch_op.drop_column('workflow_stage')

    op.drop_column('delivery_routes', 'navigation_steps_json')
    op.drop_column('parcels', 'direct_delivery_reason')
    op.drop_column('parcels', 'direct_delivery_authorized')
    op.drop_column('dispatch_policies', 'allow_direct_delivery')
