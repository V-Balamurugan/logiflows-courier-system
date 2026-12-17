"""manual_first_workflow_review_plan

Revision ID: 9c4d3e0f2b55
Revises: 8b3c2d9e1a44
Create Date: 2026-12-04 21:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9c4d3e0f2b55'
down_revision: Union[str, Sequence[str], None] = '8b3c2d9e1a44'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add manual booking review, branch hub plan, sorting/receiving attribution, assignment accept/decline, and manifest driver metadata."""
    with op.batch_alter_table('parcels') as batch_op:
        batch_op.add_column(sa.Column('review_status', sa.String(length=32), server_default='PENDING_REVIEW', nullable=False))
        batch_op.add_column(sa.Column('reviewed_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('approved_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('review_notes', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('shipment_plan_confirmed', sa.Boolean(), server_default=sa.text('false'), nullable=False))
        batch_op.add_column(sa.Column('origin_hub_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('dest_hub_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('sorted_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('sorted_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('origin_received_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('origin_received_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('dest_received_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('dest_received_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key('fk_parcels_reviewed_by', 'users', ['reviewed_by_id'], ['id'], ondelete='SET NULL')
        batch_op.create_foreign_key('fk_parcels_approved_by', 'users', ['approved_by_id'], ['id'], ondelete='SET NULL')
        batch_op.create_foreign_key('fk_parcels_origin_hub', 'branches', ['origin_hub_id'], ['id'], ondelete='SET NULL')
        batch_op.create_foreign_key('fk_parcels_dest_hub', 'branches', ['dest_hub_id'], ['id'], ondelete='SET NULL')
        batch_op.create_foreign_key('fk_parcels_sorted_by', 'users', ['sorted_by_id'], ['id'], ondelete='SET NULL')
        batch_op.create_foreign_key('fk_parcels_origin_received_by', 'users', ['origin_received_by_id'], ['id'], ondelete='SET NULL')
        batch_op.create_foreign_key('fk_parcels_dest_received_by', 'users', ['dest_received_by_id'], ['id'], ondelete='SET NULL')

    op.create_index(op.f('ix_parcels_review_status'), 'parcels', ['review_status'], unique=False)

    with op.batch_alter_table('delivery_assignments') as batch_op:
        batch_op.add_column(sa.Column('assigned_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('declined_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('decline_reason', sa.String(length=255), nullable=True))
        batch_op.create_foreign_key('fk_assignment_assigned_by', 'users', ['assigned_by_id'], ['id'], ondelete='SET NULL')

    with op.batch_alter_table('linehaul_manifests') as batch_op:
        batch_op.add_column(sa.Column('allocated_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('loaded_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('driver_accepted_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('planned_departure_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('qr_code_data', sa.Text(), nullable=True))
        batch_op.create_foreign_key('fk_manifest_allocated_by', 'users', ['allocated_by_id'], ['id'], ondelete='SET NULL')
        batch_op.create_foreign_key('fk_manifest_loaded_by', 'users', ['loaded_by_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    """Revert manual-first workflow review, assignment, and manifest attribution columns."""
    with op.batch_alter_table('linehaul_manifests') as batch_op:
        batch_op.drop_constraint('fk_manifest_loaded_by', type_='foreignkey')
        batch_op.drop_constraint('fk_manifest_allocated_by', type_='foreignkey')
        batch_op.drop_column('qr_code_data')
        batch_op.drop_column('planned_departure_at')
        batch_op.drop_column('driver_accepted_at')
        batch_op.drop_column('loaded_by_id')
        batch_op.drop_column('allocated_by_id')

    with op.batch_alter_table('delivery_assignments') as batch_op:
        batch_op.drop_constraint('fk_assignment_assigned_by', type_='foreignkey')
        batch_op.drop_column('decline_reason')
        batch_op.drop_column('declined_at')
        batch_op.drop_column('accepted_at')
        batch_op.drop_column('assigned_by_id')

    op.drop_index(op.f('ix_parcels_review_status'), table_name='parcels')
    with op.batch_alter_table('parcels') as batch_op:
        batch_op.drop_constraint('fk_parcels_dest_received_by', type_='foreignkey')
        batch_op.drop_constraint('fk_parcels_origin_received_by', type_='foreignkey')
        batch_op.drop_constraint('fk_parcels_sorted_by', type_='foreignkey')
        batch_op.drop_constraint('fk_parcels_dest_hub', type_='foreignkey')
        batch_op.drop_constraint('fk_parcels_origin_hub', type_='foreignkey')
        batch_op.drop_constraint('fk_parcels_approved_by', type_='foreignkey')
        batch_op.drop_constraint('fk_parcels_reviewed_by', type_='foreignkey')
        batch_op.drop_column('dest_received_at')
        batch_op.drop_column('dest_received_by_id')
        batch_op.drop_column('origin_received_at')
        batch_op.drop_column('origin_received_by_id')
        batch_op.drop_column('sorted_at')
        batch_op.drop_column('sorted_by_id')
        batch_op.drop_column('dest_hub_id')
        batch_op.drop_column('origin_hub_id')
        batch_op.drop_column('shipment_plan_confirmed')
        batch_op.drop_column('review_notes')
        batch_op.drop_column('approved_at')
        batch_op.drop_column('approved_by_id')
        batch_op.drop_column('reviewed_at')
        batch_op.drop_column('reviewed_by_id')
        batch_op.drop_column('review_status')
