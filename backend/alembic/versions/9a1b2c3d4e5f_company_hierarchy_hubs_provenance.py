"""add company hierarchy, hubs, employee designations, vehicle telemetry and provenance fields

Revision ID: 9a1b2c3d4e5f
Revises: f2a3b4c5d6e7
Create Date: 2026-12-01 18:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9a1b2c3d4e5f"
down_revision: Union[str, Sequence[str], None] = "f2a3b4c5d6e7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for enum_val in ("MOTORCYCLE", "SCOOTER", "THREE_WHEELER", "MINI_TRUCK"):
                op.execute(sa.text(f"ALTER TYPE vehicletype ADD VALUE IF NOT EXISTS '{enum_val}'"))

    with op.batch_alter_table("logistics_companies", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "source_type",
                sa.String(length=40),
                server_default="IMPORTED_COMPANY_MASTER",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "source_reference",
                sa.String(length=255),
                server_default="Tamil_Nadu_Logistics_GPS_Demo.csv",
                nullable=True,
            )
        )

    with op.batch_alter_table("organizations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("company_cin", sa.String(length=32), nullable=True))
        batch_op.add_column(
            sa.Column(
                "source_type",
                sa.String(length=40),
                server_default="VERIFIED_OPERATIONAL",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("source_reference", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=32),
                server_default="VERIFIED",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )
        batch_op.create_index(batch_op.f("ix_organizations_company_cin"), ["company_cin"], unique=False)
        batch_op.create_foreign_key(
            "fk_organizations_company_cin",
            "logistics_companies",
            ["company_cin"],
            ["cin"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("branches", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("is_hub", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )
        batch_op.add_column(sa.Column("hub_type", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("parent_hub_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("manager_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("handling_capacity_kg", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("district", sa.String(length=100), nullable=True))
        batch_op.add_column(
            sa.Column(
                "source_type",
                sa.String(length=40),
                server_default="VERIFIED_OPERATIONAL",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("source_reference", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=32),
                server_default="VERIFIED",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )
        batch_op.create_index(batch_op.f("ix_branches_is_hub"), ["is_hub"], unique=False)
        batch_op.create_index(batch_op.f("ix_branches_parent_hub_id"), ["parent_hub_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_branches_parent_hub", "branches", ["parent_hub_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_foreign_key(
            "fk_branches_manager", "users", ["manager_id"], ["id"], ondelete="SET NULL"
        )

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("employee_code", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("designation", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("department", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column(
                "availability_status",
                sa.String(length=32),
                server_default="AVAILABLE",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "source_type",
                sa.String(length=40),
                server_default="VERIFIED_OPERATIONAL",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("source_reference", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=32),
                server_default="VERIFIED",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )
        batch_op.create_index(batch_op.f("ix_users_employee_code"), ["employee_code"], unique=False)

    with op.batch_alter_table("vehicles", schema=None) as batch_op:
        if bind.dialect.name != "postgresql":
            batch_op.alter_column(
                "vehicle_type",
                existing_type=sa.Enum("BIKE", "VAN", "TRUCK", name="vehicletype"),
                type_=sa.Enum(
                    "BIKE",
                    "MOTORCYCLE",
                    "SCOOTER",
                    "THREE_WHEELER",
                    "VAN",
                    "MINI_TRUCK",
                    "TRUCK",
                    name="vehicletype",
                ),
                existing_nullable=False,
            )
        batch_op.add_column(sa.Column("current_latitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("current_longitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("last_telemetry_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "source_type",
                sa.String(length=40),
                server_default="VERIFIED_OPERATIONAL",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("source_reference", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=32),
                server_default="VERIFIED",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )

    with op.batch_alter_table("parcels", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "source_type",
                sa.String(length=40),
                server_default="VERIFIED_OPERATIONAL",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("source_reference", sa.String(length=255), nullable=True))
        batch_op.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=32),
                server_default="VERIFIED",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("parcels", schema=None) as batch_op:
        batch_op.drop_column("is_demo")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("source_reference")
        batch_op.drop_column("source_type")

    with op.batch_alter_table("vehicles", schema=None) as batch_op:
        batch_op.drop_column("is_demo")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("source_reference")
        batch_op.drop_column("source_type")
        batch_op.drop_column("last_telemetry_at")
        batch_op.drop_column("current_longitude")
        batch_op.drop_column("current_latitude")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_users_employee_code"))
        batch_op.drop_column("is_demo")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("source_reference")
        batch_op.drop_column("source_type")
        batch_op.drop_column("availability_status")
        batch_op.drop_column("department")
        batch_op.drop_column("designation")
        batch_op.drop_column("employee_code")

    with op.batch_alter_table("branches", schema=None) as batch_op:
        batch_op.drop_constraint("fk_branches_manager", type_="foreignkey")
        batch_op.drop_constraint("fk_branches_parent_hub", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_branches_parent_hub_id"))
        batch_op.drop_index(batch_op.f("ix_branches_is_hub"))
        batch_op.drop_column("is_demo")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("source_reference")
        batch_op.drop_column("source_type")
        batch_op.drop_column("district")
        batch_op.drop_column("handling_capacity_kg")
        batch_op.drop_column("manager_id")
        batch_op.drop_column("parent_hub_id")
        batch_op.drop_column("hub_type")
        batch_op.drop_column("is_hub")

    with op.batch_alter_table("organizations", schema=None) as batch_op:
        batch_op.drop_constraint("fk_organizations_company_cin", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_organizations_company_cin"))
        batch_op.drop_column("is_demo")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("source_reference")
        batch_op.drop_column("source_type")
        batch_op.drop_column("company_cin")

    with op.batch_alter_table("logistics_companies", schema=None) as batch_op:
        batch_op.drop_column("source_reference")
        batch_op.drop_column("source_type")
