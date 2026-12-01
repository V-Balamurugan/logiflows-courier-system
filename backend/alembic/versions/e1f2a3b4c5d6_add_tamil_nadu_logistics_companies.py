"""add tamil nadu logistics companies table

Revision ID: e1f2a3b4c5d6
Revises: d9e8f7a6b5c4
Create Date: 2026-12-01 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e1f2a3b4c5d6'
down_revision: Union[str, Sequence[str], None] = 'd9e8f7a6b5c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'logistics_companies',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('cin', sa.String(length=32), nullable=False),
        sa.Column('company_name', sa.String(length=500), nullable=False),
        sa.Column('service_category', sa.String(length=64), nullable=False),
        sa.Column('cin_activity_code', sa.String(length=20), nullable=False),
        sa.Column('registration_date', sa.String(length=32), nullable=False),
        sa.Column('registered_address', sa.String(length=1000), nullable=False),
        sa.Column('pincode', sa.String(length=20), nullable=False),
        sa.Column('state', sa.String(length=100), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('roc', sa.String(length=100), nullable=False),
        sa.Column('authorized_capital_inr', sa.Float(), nullable=False),
        sa.Column('paidup_capital_inr', sa.Float(), nullable=False),
        sa.Column('data_source', sa.String(length=100), nullable=False),
        sa.Column('classification_method', sa.String(length=100), nullable=False),
        sa.Column('location_verification', sa.String(length=50), nullable=False),
        sa.Column('demo_city', sa.String(length=100), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=False),
        sa.Column('longitude', sa.Float(), nullable=False),
        sa.Column('gps_accuracy', sa.String(length=64), nullable=False),
        sa.Column('gps_is_synthetic', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('gps_method', sa.String(length=100), nullable=False),
        sa.Column('is_demo', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('is_fallback_location', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_logistics_companies_cin'), 'logistics_companies', ['cin'], unique=True)
    op.create_index(op.f('ix_logistics_companies_company_name'), 'logistics_companies', ['company_name'], unique=False)
    op.create_index(op.f('ix_logistics_companies_demo_city'), 'logistics_companies', ['demo_city'], unique=False)
    op.create_index(op.f('ix_logistics_companies_gps_method'), 'logistics_companies', ['gps_method'], unique=False)
    op.create_index(op.f('ix_logistics_companies_id'), 'logistics_companies', ['id'], unique=False)
    op.create_index(op.f('ix_logistics_companies_is_fallback_location'), 'logistics_companies', ['is_fallback_location'], unique=False)
    op.create_index(op.f('ix_logistics_companies_location_verification'), 'logistics_companies', ['location_verification'], unique=False)
    op.create_index(op.f('ix_logistics_companies_pincode'), 'logistics_companies', ['pincode'], unique=False)
    op.create_index(op.f('ix_logistics_companies_service_category'), 'logistics_companies', ['service_category'], unique=False)
    op.create_index(op.f('ix_logistics_companies_state'), 'logistics_companies', ['state'], unique=False)
    op.create_index(op.f('ix_logistics_companies_status'), 'logistics_companies', ['status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_logistics_companies_status'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_state'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_service_category'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_pincode'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_location_verification'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_is_fallback_location'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_id'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_gps_method'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_demo_city'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_company_name'), table_name='logistics_companies')
    op.drop_index(op.f('ix_logistics_companies_cin'), table_name='logistics_companies')
    op.drop_table('logistics_companies')
