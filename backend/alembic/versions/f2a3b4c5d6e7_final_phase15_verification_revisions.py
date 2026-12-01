"""add verification pipeline fields route revisions and matched telemetry

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
Create Date: 2026-12-01 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2a3b4c5d6e7'
down_revision: Union[str, Sequence[str], None] = 'e1f2a3b4c5d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('logistics_companies', schema=None) as batch_op:
        batch_op.add_column(sa.Column('normalized_address', sa.String(length=1000), nullable=True))
        batch_op.add_column(
            sa.Column('is_valid_pincode', sa.Boolean(), server_default=sa.text('true'), nullable=False)
        )
        batch_op.add_column(sa.Column('district', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('resolved_latitude', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('resolved_longitude', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('operational_label', sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column('coordinate_source', sa.String(length=64), server_default='DEMO_DATASET', nullable=False)
        )
        batch_op.add_column(
            sa.Column('verification_status', sa.String(length=32), server_default='APPROXIMATE', nullable=False)
        )
        batch_op.add_column(
            sa.Column('geocoding_confidence', sa.Float(), server_default='0.4', nullable=False)
        )
        batch_op.add_column(sa.Column('last_verified_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('verified_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column('duplicate_coord_group_size', sa.Integer(), server_default='1', nullable=False)
        )
        batch_op.add_column(sa.Column('validation_issues', sa.Text(), nullable=True))
        batch_op.create_index(batch_op.f('ix_logistics_companies_district'), ['district'], unique=False)
        batch_op.create_index(
            batch_op.f('ix_logistics_companies_verification_status'), ['verification_status'], unique=False
        )
        batch_op.create_foreign_key(
            'fk_logistics_companies_verified_by', 'users', ['verified_by_id'], ['id'], ondelete='SET NULL'
        )

    with op.batch_alter_table('delivery_routes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('original_eta_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('current_eta_at', sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column('eta_delay_minutes', sa.Float(), server_default='0', nullable=False)
        )
        batch_op.add_column(
            sa.Column('distance_travelled_km', sa.Float(), server_default='0', nullable=False)
        )
        batch_op.add_column(
            sa.Column('remaining_distance_km', sa.Float(), server_default='0', nullable=False)
        )
        batch_op.add_column(
            sa.Column('remaining_duration_min', sa.Float(), server_default='0', nullable=False)
        )
        batch_op.add_column(
            sa.Column('consecutive_off_route_count', sa.Integer(), server_default='0', nullable=False)
        )
        batch_op.add_column(sa.Column('last_reroute_at', sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column('deviation_status', sa.String(length=32), server_default='ON_ROUTE', nullable=False)
        )

    with op.batch_alter_table('route_stops', schema=None) as batch_op:
        batch_op.add_column(sa.Column('company_cin', sa.String(length=32), nullable=True))
        batch_op.add_column(
            sa.Column('is_locked', sa.Boolean(), server_default=sa.text('false'), nullable=False)
        )
        batch_op.create_index(batch_op.f('ix_route_stops_company_cin'), ['company_cin'], unique=False)

    with op.batch_alter_table('driver_locations', schema=None) as batch_op:
        batch_op.add_column(sa.Column('matched_latitude', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('matched_longitude', sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column('telemetry_source', sa.String(length=50), server_default='REAL_DEVICE_GPS', nullable=False)
        )
        batch_op.add_column(
            sa.Column('is_simulated', sa.Boolean(), server_default=sa.text('false'), nullable=False)
        )

    op.create_table(
        'route_revisions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('route_id', sa.Integer(), nullable=False),
        sa.Column('revision_number', sa.Integer(), nullable=False),
        sa.Column('previous_geometry', sa.Text(), nullable=True),
        sa.Column('updated_geometry', sa.Text(), nullable=True),
        sa.Column('recalculation_reason', sa.String(length=255), nullable=False),
        sa.Column('trigger_source', sa.String(length=64), nullable=False),
        sa.Column('previous_distance_km', sa.Float(), nullable=False),
        sa.Column('updated_distance_km', sa.Float(), nullable=False),
        sa.Column('previous_eta_min', sa.Float(), nullable=False),
        sa.Column('updated_eta_min', sa.Float(), nullable=False),
        sa.Column('created_by_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['route_id'], ['delivery_routes.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_route_revisions_created_at'), 'route_revisions', ['created_at'], unique=False)
    op.create_index(op.f('ix_route_revisions_id'), 'route_revisions', ['id'], unique=False)
    op.create_index(op.f('ix_route_revisions_route_id'), 'route_revisions', ['route_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_route_revisions_route_id'), table_name='route_revisions')
    op.drop_index(op.f('ix_route_revisions_id'), table_name='route_revisions')
    op.drop_index(op.f('ix_route_revisions_created_at'), table_name='route_revisions')
    op.drop_table('route_revisions')

    with op.batch_alter_table('driver_locations', schema=None) as batch_op:
        batch_op.drop_column('is_simulated')
        batch_op.drop_column('telemetry_source')
        batch_op.drop_column('matched_longitude')
        batch_op.drop_column('matched_latitude')

    with op.batch_alter_table('route_stops', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_route_stops_company_cin'))
        batch_op.drop_column('is_locked')
        batch_op.drop_column('company_cin')

    with op.batch_alter_table('delivery_routes', schema=None) as batch_op:
        batch_op.drop_column('deviation_status')
        batch_op.drop_column('last_reroute_at')
        batch_op.drop_column('consecutive_off_route_count')
        batch_op.drop_column('remaining_duration_min')
        batch_op.drop_column('remaining_distance_km')
        batch_op.drop_column('distance_travelled_km')
        batch_op.drop_column('eta_delay_minutes')
        batch_op.drop_column('current_eta_at')
        batch_op.drop_column('original_eta_at')

    with op.batch_alter_table('logistics_companies', schema=None) as batch_op:
        batch_op.drop_constraint('fk_logistics_companies_verified_by', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_logistics_companies_verification_status'))
        batch_op.drop_index(batch_op.f('ix_logistics_companies_district'))
        batch_op.drop_column('validation_issues')
        batch_op.drop_column('duplicate_coord_group_size')
        batch_op.drop_column('verified_by_id')
        batch_op.drop_column('last_verified_at')
        batch_op.drop_column('geocoding_confidence')
        batch_op.drop_column('verification_status')
        batch_op.drop_column('coordinate_source')
        batch_op.drop_column('operational_label')
        batch_op.drop_column('resolved_longitude')
        batch_op.drop_column('resolved_latitude')
        batch_op.drop_column('district')
        batch_op.drop_column('is_valid_pincode')
        batch_op.drop_column('normalized_address')
