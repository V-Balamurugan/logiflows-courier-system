"""phase18_2_parcel_district_index

Revision ID: 5e6f7a8b9c0d
Revises: 4d5e6f7a8b9c
Create Date: 2026-12-11 20:42:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "5e6f7a8b9c0d"
down_revision: Union[str, Sequence[str], None] = "4d5e6f7a8b9c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add composite district + status + created_at indexes for scalable Virudhunagar & multi-district parcel queries."""
    op.create_index(
        "ix_parcels_sender_district_status_created",
        "parcels",
        ["sender_district", "delivery_status", "created_at"],
    )
    op.create_index(
        "ix_parcels_sender_district_created",
        "parcels",
        ["sender_district", "created_at"],
    )


def downgrade() -> None:
    """Remove Phase 18.2 district parcel composite indexes cleanly."""
    op.drop_index("ix_parcels_sender_district_created", table_name="parcels")
    op.drop_index("ix_parcels_sender_district_status_created", table_name="parcels")
