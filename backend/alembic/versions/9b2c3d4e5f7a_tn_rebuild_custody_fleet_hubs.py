"""TN rebuild schema: complete Track & Custody audit fields, expanded vehicles/statuses, hub capacity metrics, and AuditLog.

Revision ID: b2c3d4e5f6a7
Revises: 9a1b2c3d4e5f
Create Date: 2026-12-01 19:45:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = "9b2c3d4e5f7a"
down_revision = "9a1b2c3d4e5f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    # Expand PostgreSQL enum types cleanly in autocommit block
    if dialect == "postgresql":
        with op.get_context().autocommit_block():
            for val in ("LIGHT_COMMERCIAL", "MEDIUM_TRUCK", "HEAVY_TRUCK", "CONTAINER_TRUCK"):
                op.execute(sa.text(f"ALTER TYPE vehicletype ADD VALUE IF NOT EXISTS '{val}'"))
            for val in (
                "PICKUP_FAILED",
                "SORTED",
                "AT_ORIGIN_HUB",
                "AT_DESTINATION_HUB",
                "RETURN_IN_TRANSIT",
                "RETURNED_TO_SENDER",
            ):
                op.execute(sa.text(f"ALTER TYPE parcelstatus ADD VALUE IF NOT EXISTS '{val}'"))
            for val in (
                "SORTING",
                "ORIGIN_HUB_INWARD",
                "DEST_HUB_INWARD",
                "BRANCH_OUTWARD",
                "RETURN_SCAN",
            ):
                op.execute(sa.text(f"ALTER TYPE scantype ADD VALUE IF NOT EXISTS '{val}'"))

    # Branches: sorting/storage/loading capacity and service area fields
    op.add_column("branches", sa.Column("sorting_capacity_per_hr", sa.Float(), nullable=True))
    op.add_column("branches", sa.Column("storage_capacity_kg", sa.Float(), nullable=True))
    op.add_column("branches", sa.Column("loading_capacity_kg", sa.Float(), nullable=True))
    op.add_column(
        "branches",
        sa.Column("operating_hours", sa.String(length=64), server_default="08:00-22:00", nullable=True),
    )
    op.add_column("branches", sa.Column("serviceable_pincodes", sa.String(length=1000), nullable=True))

    # Vehicles: fleet codes, current load, fuel efficiency metadata
    op.add_column("vehicles", sa.Column("vehicle_code", sa.String(length=50), nullable=True))
    op.add_column(
        "vehicles",
        sa.Column("current_load_kg", sa.Float(), server_default="0.0", nullable=False),
    )
    op.add_column(
        "vehicles",
        sa.Column("fuel_type", sa.String(length=32), server_default="DIESEL", nullable=False),
    )
    op.add_column("vehicles", sa.Column("mileage_kmpl", sa.Float(), nullable=True))
    op.create_index("ix_vehicles_vehicle_code", "vehicles", ["vehicle_code"], unique=False)

    # Parcels: active custodian pointers and parcel category/priority metadata
    with op.batch_alter_table("parcels") as batch_op:
        batch_op.add_column(sa.Column("current_custodian_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("current_branch_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("current_vehicle_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("parcel_category", sa.String(length=50), nullable=True))
        batch_op.add_column(
            sa.Column("priority", sa.String(length=32), server_default="NORMAL", nullable=False),
        )
        batch_op.create_foreign_key(
            "fk_parcels_custodian", "users", ["current_custodian_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_foreign_key(
            "fk_parcels_curr_branch", "branches", ["current_branch_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_foreign_key(
            "fk_parcels_curr_vehicle", "vehicles", ["current_vehicle_id"], ["id"], ondelete="SET NULL"
        )

    if dialect != "postgresql":
        with op.batch_alter_table("vehicles") as batch_op:
            batch_op.alter_column(
                "vehicle_type",
                existing_type=sa.VARCHAR(length=13),
                type_=sa.Enum(
                    "BIKE",
                    "MOTORCYCLE",
                    "SCOOTER",
                    "THREE_WHEELER",
                    "VAN",
                    "LIGHT_COMMERCIAL",
                    "MINI_TRUCK",
                    "MEDIUM_TRUCK",
                    "TRUCK",
                    "HEAVY_TRUCK",
                    "CONTAINER_TRUCK",
                    name="vehicletype",
                ),
                existing_nullable=False,
            )

    # Custody Scans: append-only chain-of-custody actor, location, vehicle & idempotent ref columns
    with op.batch_alter_table("custody_scans") as batch_op:
        batch_op.add_column(sa.Column("previous_custodian_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("new_custodian_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("previous_location", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("new_location", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("employee_role", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("vehicle_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("scan_reference", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("evidence_reference", sa.String(length=255), nullable=True))
        batch_op.create_index("ix_custody_scans_scan_reference", ["scan_reference"], unique=True)
        batch_op.create_foreign_key(
            "fk_custody_prev_custodian", "users", ["previous_custodian_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_foreign_key(
            "fk_custody_new_custodian", "users", ["new_custodian_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_foreign_key(
            "fk_custody_vehicle", "vehicles", ["vehicle_id"], ["id"], ondelete="SET NULL"
        )

    # Audit Logs table
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_role", sa.String(length=64), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], name="fk_audit_logs_org", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name="fk_audit_logs_actor", ondelete="SET NULL"),
    )
    op.create_index("ix_audit_logs_id", "audit_logs", ["id"], unique=False)
    op.create_index("ix_audit_logs_organization_id", "audit_logs", ["organization_id"], unique=False)
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"], unique=False)
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
    op.create_index("ix_audit_logs_resource_type", "audit_logs", ["resource_type"], unique=False)
    op.create_index("ix_audit_logs_resource_id", "audit_logs", ["resource_id"], unique=False)
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_resource_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_resource_type", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_organization_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_id", table_name="audit_logs")
    op.drop_table("audit_logs")

    with op.batch_alter_table("custody_scans") as batch_op:
        batch_op.drop_constraint("fk_custody_vehicle", type_="foreignkey")
        batch_op.drop_constraint("fk_custody_new_custodian", type_="foreignkey")
        batch_op.drop_constraint("fk_custody_prev_custodian", type_="foreignkey")
        batch_op.drop_index("ix_custody_scans_scan_reference")
        batch_op.drop_column("evidence_reference")
        batch_op.drop_column("scan_reference")
        batch_op.drop_column("vehicle_id")
        batch_op.drop_column("employee_role")
        batch_op.drop_column("new_location")
        batch_op.drop_column("previous_location")
        batch_op.drop_column("new_custodian_id")
        batch_op.drop_column("previous_custodian_id")

    with op.batch_alter_table("parcels") as batch_op:
        batch_op.drop_constraint("fk_parcels_curr_vehicle", type_="foreignkey")
        batch_op.drop_constraint("fk_parcels_curr_branch", type_="foreignkey")
        batch_op.drop_constraint("fk_parcels_custodian", type_="foreignkey")
        batch_op.drop_column("priority")
        batch_op.drop_column("parcel_category")
        batch_op.drop_column("current_vehicle_id")
        batch_op.drop_column("current_branch_id")
        batch_op.drop_column("current_custodian_id")

    op.drop_index("ix_vehicles_vehicle_code", table_name="vehicles")
    op.drop_column("vehicles", "mileage_kmpl")
    op.drop_column("vehicles", "fuel_type")
    op.drop_column("vehicles", "current_load_kg")
    op.drop_column("vehicles", "vehicle_code")

    op.drop_column("branches", "serviceable_pincodes")
    op.drop_column("branches", "operating_hours")
    op.drop_column("branches", "loading_capacity_kg")
    op.drop_column("branches", "storage_capacity_kg")
    op.drop_column("branches", "sorting_capacity_per_hr")
