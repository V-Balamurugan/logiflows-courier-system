"""Phase 20: IELOE Journey Versions, Hub Network Graph, Hub Inventory, FFD Dispatch Batches & Reservations."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7b8c9d0e1f2a"
down_revision: Union[str, Sequence[str], None] = "6a7b8c9d0e1f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Parcel pickup OTP & zone sorting attributes
    with op.batch_alter_table("parcels") as batch_op:
        batch_op.add_column(sa.Column("pickup_otp_hash", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("pickup_otp_salt", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("pickup_otp_expires_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column("pickup_otp_attempts", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.add_column(sa.Column("pickup_otp_verified_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("pickup_otp_locked_until", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("pickup_verified_weight_kg", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("pickup_condition_notes", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("delivery_zone_key", sa.String(length=64), nullable=True))
        batch_op.create_index("ix_parcels_delivery_zone_key", ["delivery_zone_key"])

    # 2. ShipmentJourney versioning, distance/cost & replanning audit trail
    with op.batch_alter_table("shipment_journeys") as batch_op:
        batch_op.add_column(sa.Column("journey_version", sa.Integer(), server_default="1", nullable=False))
        batch_op.add_column(
            sa.Column("delivery_priority", sa.String(length=32), server_default="NORMAL", nullable=False)
        )
        batch_op.add_column(sa.Column("planned_distance_km", sa.Float(), server_default="0.0", nullable=False))
        batch_op.add_column(
            sa.Column("planned_cost_inr", sa.Numeric(precision=12, scale=2), server_default="0.00", nullable=False)
        )
        batch_op.add_column(sa.Column("estimated_pickup_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("estimated_delivery_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("replanning_history_json", sa.Text(), nullable=True))

    # 3. Hub network directed edges
    op.create_table(
        "hub_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("origin_hub_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dest_hub_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("road_distance_km", sa.Float(), nullable=False),
        sa.Column("estimated_duration_min", sa.Float(), nullable=False),
        sa.Column("transportation_cost_inr", sa.Numeric(precision=10, scale=2), server_default="0.00", nullable=False),
        sa.Column("handling_delay_min", sa.Float(), server_default="20.0", nullable=False),
        sa.Column("departure_times_json", sa.Text(), nullable=True),
        sa.Column("max_weight_kg", sa.Float(), server_default="1500.0", nullable=False),
        sa.Column("max_volume_cbm", sa.Float(), server_default="12.0", nullable=False),
        sa.Column("allowed_vehicle_types_json", sa.Text(), nullable=True),
        sa.Column("reliability_score", sa.Float(), server_default="0.95", nullable=False),
        sa.Column("operational_restrictions", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("organization_id", "origin_hub_id", "dest_hub_id", name="uq_hub_conn_org_orig_dest"),
    )
    op.create_index("ix_hub_connections_id", "hub_connections", ["id"])
    op.create_index("ix_hub_connections_organization_id", "hub_connections", ["organization_id"])
    op.create_index("ix_hub_connections_origin_hub_id", "hub_connections", ["origin_hub_id"])
    op.create_index("ix_hub_connections_dest_hub_id", "hub_connections", ["dest_hub_id"])
    op.create_index("ix_hub_connections_is_active", "hub_connections", ["is_active"])
    op.create_index("ix_hub_conn_org_orig_active", "hub_connections", ["organization_id", "origin_hub_id", "is_active"])

    # 4. Hub inventory & deterministic sortation bins
    op.create_table(
        "hub_inventory",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hub_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("next_hub_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sortation_bin", sa.String(length=64), nullable=False),
        sa.Column("staging_zone", sa.String(length=48), server_default="GENERAL", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="RECEIVED", nullable=False),
        sa.Column("received_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sorted_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sorted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_hub_inventory_id", "hub_inventory", ["id"])
    op.create_index("ix_hub_inventory_organization_id", "hub_inventory", ["organization_id"])
    op.create_index("ix_hub_inventory_hub_id", "hub_inventory", ["hub_id"])
    op.create_index("ix_hub_inventory_parcel_id", "hub_inventory", ["parcel_id"])
    op.create_index("ix_hub_inventory_next_hub_id", "hub_inventory", ["next_hub_id"])
    op.create_index("ix_hub_inventory_sortation_bin", "hub_inventory", ["sortation_bin"])
    op.create_index("ix_hub_inventory_staging_zone", "hub_inventory", ["staging_zone"])
    op.create_index("ix_hub_inventory_status", "hub_inventory", ["status"])
    op.create_index("ix_hub_inv_hub_zone_status", "hub_inventory", ["hub_id", "staging_zone", "status"])
    op.create_index(
        "uq_hub_inv_active_parcel",
        "hub_inventory",
        ["parcel_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('RECEIVED', 'SORTED', 'STAGED', 'BATCHED')"),
        sqlite_where=sa.text("status IN ('RECEIVED', 'SORTED', 'STAGED', 'BATCHED')"),
    )

    # 5. FFD consolidation dispatch batches + items + vehicle/driver capacity reservations
    op.create_table(
        "dispatch_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch_code", sa.String(length=64), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("origin_hub_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("next_hub_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("final_dest_hub_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("delivery_priority", sa.String(length=32), server_default="NORMAL", nullable=False),
        sa.Column("status", sa.String(length=32), server_default="OPEN", nullable=False),
        sa.Column("total_parcel_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_weight_kg", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("total_volume_cbm", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("capacity_utilization_pct", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("earliest_deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("planned_departure_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("allocated_vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("allocated_driver_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("manifest_id", sa.Integer(), sa.ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("audit_notes_json", sa.Text(), nullable=True),
        sa.Column("version_id", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_dispatch_batches_id", "dispatch_batches", ["id"])
    op.create_index("ix_dispatch_batches_batch_code", "dispatch_batches", ["batch_code"], unique=True)
    op.create_index("ix_dispatch_batches_organization_id", "dispatch_batches", ["organization_id"])
    op.create_index("ix_dispatch_batches_origin_hub_id", "dispatch_batches", ["origin_hub_id"])
    op.create_index("ix_dispatch_batches_next_hub_id", "dispatch_batches", ["next_hub_id"])
    op.create_index("ix_dispatch_batches_final_dest_hub_id", "dispatch_batches", ["final_dest_hub_id"])
    op.create_index("ix_dispatch_batches_status", "dispatch_batches", ["status"])
    op.create_index("ix_dispatch_batches_allocated_vehicle_id", "dispatch_batches", ["allocated_vehicle_id"])
    op.create_index("ix_dispatch_batches_allocated_driver_id", "dispatch_batches", ["allocated_driver_id"])
    op.create_index("ix_dispatch_batches_manifest_id", "dispatch_batches", ["manifest_id"])
    op.create_index("ix_db_org_hub_status", "dispatch_batches", ["organization_id", "origin_hub_id", "status"])

    op.create_table(
        "dispatch_batch_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch_id", sa.Integer(), sa.ForeignKey("dispatch_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parcel_id", sa.Integer(), sa.ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("weight_kg", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("volume_cbm", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="ACTIVE", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("batch_id", "parcel_id", name="uq_dbi_batch_parcel"),
    )
    op.create_index("ix_dispatch_batch_items_id", "dispatch_batch_items", ["id"])
    op.create_index("ix_dispatch_batch_items_batch_id", "dispatch_batch_items", ["batch_id"])
    op.create_index("ix_dispatch_batch_items_parcel_id", "dispatch_batch_items", ["parcel_id"])
    op.create_index("ix_dispatch_batch_items_organization_id", "dispatch_batch_items", ["organization_id"])
    op.create_index("ix_dispatch_batch_items_status", "dispatch_batch_items", ["status"])
    op.create_index(
        "uq_dbi_active_parcel",
        "dispatch_batch_items",
        ["parcel_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('ACTIVE', 'LOADED')"),
        sqlite_where=sa.text("status IN ('ACTIVE', 'LOADED')"),
    )

    op.create_table(
        "vehicle_capacity_reservations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), sa.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("driver_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("batch_id", sa.Integer(), sa.ForeignKey("dispatch_batches.id", ondelete="SET NULL"), nullable=True),
        sa.Column("manifest_id", sa.Integer(), sa.ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reserved_weight_kg", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("reserved_volume_cbm", sa.Float(), server_default="0.0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="ACTIVE", nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_vehicle_capacity_reservations_id", "vehicle_capacity_reservations", ["id"])
    op.create_index("ix_vehicle_capacity_reservations_organization_id", "vehicle_capacity_reservations", ["organization_id"])
    op.create_index("ix_vehicle_capacity_reservations_vehicle_id", "vehicle_capacity_reservations", ["vehicle_id"])
    op.create_index("ix_vehicle_capacity_reservations_driver_id", "vehicle_capacity_reservations", ["driver_id"])
    op.create_index("ix_vehicle_capacity_reservations_batch_id", "vehicle_capacity_reservations", ["batch_id"])
    op.create_index("ix_vehicle_capacity_reservations_manifest_id", "vehicle_capacity_reservations", ["manifest_id"])
    op.create_index("ix_vehicle_capacity_reservations_status", "vehicle_capacity_reservations", ["status"])
    op.create_index(
        "uq_vcr_active_vehicle",
        "vehicle_capacity_reservations",
        ["vehicle_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('ACTIVE', 'IN_TRANSIT')"),
        sqlite_where=sa.text("status IN ('ACTIVE', 'IN_TRANSIT')"),
    )
    op.create_index(
        "uq_vcr_active_driver",
        "vehicle_capacity_reservations",
        ["driver_id"],
        unique=True,
        postgresql_where=sa.text("driver_id IS NOT NULL AND status IN ('ACTIVE', 'IN_TRANSIT')"),
        sqlite_where=sa.text("driver_id IS NOT NULL AND status IN ('ACTIVE', 'IN_TRANSIT')"),
    )

    # 6. Extend ShipmentLeg after dispatch_batches exists
    with op.batch_alter_table("shipment_legs") as batch_op:
        batch_op.add_column(sa.Column("leg_version", sa.Integer(), server_default="1", nullable=False))
        batch_op.add_column(
            sa.Column(
                "origin_branch_id",
                sa.Integer(),
                sa.ForeignKey("branches.id", ondelete="SET NULL", name="fk_leg_origin_branch"),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                "dest_branch_id",
                sa.Integer(),
                sa.ForeignKey("branches.id", ondelete="SET NULL", name="fk_leg_dest_branch"),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                "linehaul_manifest_id",
                sa.Integer(),
                sa.ForeignKey("linehaul_manifests.id", ondelete="SET NULL", name="fk_leg_manifest"),
                nullable=True,
            )
        )
        batch_op.add_column(
            sa.Column(
                "batch_id",
                sa.Integer(),
                sa.ForeignKey("dispatch_batches.id", ondelete="SET NULL", name="fk_leg_batch"),
                nullable=True,
            )
        )
        batch_op.add_column(sa.Column("scheduled_departure_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("scheduled_arrival_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("shipment_legs") as batch_op:
        batch_op.drop_column("scheduled_arrival_at")
        batch_op.drop_column("scheduled_departure_at")
        batch_op.drop_column("batch_id")
        batch_op.drop_column("linehaul_manifest_id")
        batch_op.drop_column("dest_branch_id")
        batch_op.drop_column("origin_branch_id")
        batch_op.drop_column("leg_version")

    op.drop_table("vehicle_capacity_reservations")
    op.drop_table("dispatch_batch_items")
    op.drop_table("dispatch_batches")
    op.drop_table("hub_inventory")
    op.drop_table("hub_connections")

    with op.batch_alter_table("shipment_journeys") as batch_op:
        batch_op.drop_column("replanning_history_json")
        batch_op.drop_column("estimated_delivery_at")
        batch_op.drop_column("estimated_pickup_at")
        batch_op.drop_column("planned_cost_inr")
        batch_op.drop_column("planned_distance_km")
        batch_op.drop_column("delivery_priority")
        batch_op.drop_column("journey_version")

    with op.batch_alter_table("parcels") as batch_op:
        batch_op.drop_index("ix_parcels_delivery_zone_key")
        batch_op.drop_column("delivery_zone_key")
        batch_op.drop_column("pickup_condition_notes")
        batch_op.drop_column("pickup_verified_weight_kg")
        batch_op.drop_column("pickup_otp_locked_until")
        batch_op.drop_column("pickup_otp_verified_at")
        batch_op.drop_column("pickup_otp_attempts")
        batch_op.drop_column("pickup_otp_expires_at")
        batch_op.drop_column("pickup_otp_salt")
        batch_op.drop_column("pickup_otp_hash")
