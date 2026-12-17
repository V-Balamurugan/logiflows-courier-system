"""phase18_1_regional_architecture

Revision ID: 4d5e6f7a8b9c
Revises: 3c4d5e6f7a8b
Create Date: 2026-12-11 13:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "4d5e6f7a8b9c"
down_revision: Union[str, Sequence[str], None] = "3c4d5e6f7a8b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create Phase 18.1 regional geographic hierarchy, policies, and extend branches cleanly."""
    op.create_table(
        "geo_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("country_code", sa.String(length=8), server_default="IN", nullable=False),
        sa.Column("country_name", sa.String(length=100), server_default="India", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("bbox_min_lat", sa.Float(), nullable=True),
        sa.Column("bbox_max_lat", sa.Float(), nullable=True),
        sa.Column("bbox_min_lng", sa.Float(), nullable=True),
        sa.Column("bbox_max_lng", sa.Float(), nullable=True),
        sa.Column("boundary_geojson", sa.Text(), nullable=True),
        sa.Column("data_source", sa.String(length=150), nullable=True),
        sa.Column("license_info", sa.String(length=150), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_geo_states_id", "geo_states", ["id"])
    op.create_index("ix_geo_states_code", "geo_states", ["code"], unique=True)
    op.create_index("ix_geo_states_is_active", "geo_states", ["is_active"])

    op.create_table(
        "geo_districts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state_id", sa.Integer(), sa.ForeignKey("geo_states.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("lgd_code", sa.String(length=32), nullable=True),
        sa.Column("headquarters_city", sa.String(length=120), nullable=True),
        sa.Column("center_lat", sa.Float(), nullable=True),
        sa.Column("center_lng", sa.Float(), nullable=True),
        sa.Column("bbox_min_lat", sa.Float(), nullable=True),
        sa.Column("bbox_max_lat", sa.Float(), nullable=True),
        sa.Column("bbox_min_lng", sa.Float(), nullable=True),
        sa.Column("bbox_max_lng", sa.Float(), nullable=True),
        sa.Column("geometry_type", sa.String(length=32), server_default="Polygon", nullable=False),
        sa.Column("boundary_geojson", sa.Text(), nullable=True),
        sa.Column("crs", sa.String(length=32), server_default="EPSG:4326", nullable=False),
        sa.Column("data_source", sa.String(length=200), nullable=True),
        sa.Column("dataset_date", sa.String(length=40), nullable=True),
        sa.Column("license_info", sa.String(length=150), nullable=True),
        sa.Column("vertex_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_operational", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("activation_status", sa.String(length=24), server_default="INACTIVE", nullable=False),
        sa.Column("allow_pickup", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("allow_delivery", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_geo_districts_id", "geo_districts", ["id"])
    op.create_index("ix_geo_districts_state_id", "geo_districts", ["state_id"])
    op.create_index("ix_geo_districts_code", "geo_districts", ["code"], unique=True)
    op.create_index("ix_geo_districts_name", "geo_districts", ["name"])
    op.create_index("ix_geo_districts_is_operational", "geo_districts", ["is_operational"])
    op.create_index("ix_geo_districts_activation_status", "geo_districts", ["activation_status"])
    op.create_index("ix_geo_districts_state_operational", "geo_districts", ["state_id", "is_operational", "activation_status"])

    op.create_table(
        "service_zones",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("district_id", sa.Integer(), sa.ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("zone_type", sa.String(length=32), server_default="URBAN_COMMERCIAL", nullable=False),
        sa.Column("center_lat", sa.Float(), nullable=True),
        sa.Column("center_lng", sa.Float(), nullable=True),
        sa.Column("radius_km", sa.Float(), server_default="15.0", nullable=False),
        sa.Column("priority_tier", sa.Integer(), server_default="1", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_service_zones_id", "service_zones", ["id"])
    op.create_index("ix_service_zones_district_id", "service_zones", ["district_id"])
    op.create_index("ix_service_zones_code", "service_zones", ["code"], unique=True)
    op.create_index("ix_service_zones_is_active", "service_zones", ["is_active"])

    op.create_table(
        "geo_localities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("district_id", sa.Integer(), sa.ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_zone_id", sa.Integer(), sa.ForeignKey("service_zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("normalized_name", sa.String(length=120), nullable=False),
        sa.Column("postal_code", sa.String(length=16), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("place_type", sa.String(length=32), server_default="town", nullable=False),
        sa.Column("coord_source", sa.String(length=120), server_default="OSM Nominatim", nullable=False),
        sa.Column("in_verified_polygon", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_serviceable", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("district_id", "normalized_name", name="uq_geo_locality_district_name"),
    )
    op.create_index("ix_geo_localities_id", "geo_localities", ["id"])
    op.create_index("ix_geo_localities_district_id", "geo_localities", ["district_id"])
    op.create_index("ix_geo_localities_service_zone_id", "geo_localities", ["service_zone_id"])
    op.create_index("ix_geo_localities_name", "geo_localities", ["name"])
    op.create_index("ix_geo_localities_normalized_name", "geo_localities", ["normalized_name"])
    op.create_index("ix_geo_localities_postal_code", "geo_localities", ["postal_code"])
    op.create_index("ix_geo_localities_is_serviceable", "geo_localities", ["is_serviceable"])

    op.create_table(
        "region_activation_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("policy_key", sa.String(length=40), nullable=False),
        sa.Column("deployment_profile", sa.String(length=64), nullable=False),
        sa.Column("active_state_code", sa.String(length=16), nullable=False),
        sa.Column("active_district_codes_json", sa.Text(), nullable=False),
        sa.Column("allow_inter_district_shipments", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("enforcement_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("inactive_region_message_en", sa.String(length=400), nullable=False),
        sa.Column("inactive_region_message_ta", sa.String(length=400), nullable=False),
        sa.Column("workflow_mode", sa.String(length=24), server_default="manual", nullable=False),
        sa.Column("auto_pickup_assignment_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("auto_last_mile_assignment_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("updated_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_region_activation_policies_id", "region_activation_policies", ["id"])
    op.create_index("ix_region_activation_policies_policy_key", "region_activation_policies", ["policy_key"], unique=True)

    op.create_table(
        "organization_service_regions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("district_id", sa.Integer(), sa.ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("allow_pickup", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("allow_delivery", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("effective_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "district_id", name="uq_org_service_region"),
    )
    op.create_index("ix_organization_service_regions_id", "organization_service_regions", ["id"])
    op.create_index("ix_organization_service_regions_organization_id", "organization_service_regions", ["organization_id"])
    op.create_index("ix_organization_service_regions_district_id", "organization_service_regions", ["district_id"])
    op.create_index("ix_organization_service_regions_is_active", "organization_service_regions", ["is_active"])

    op.create_table(
        "branch_service_areas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("district_id", sa.Integer(), sa.ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service_zone_id", sa.Integer(), sa.ForeignKey("service_zones.id", ondelete="SET NULL"), nullable=True),
        sa.Column("locality_name", sa.String(length=120), nullable=True),
        sa.Column("postal_code", sa.String(length=16), nullable=True),
        sa.Column("coverage_radius_km", sa.Float(), server_default="15.0", nullable=False),
        sa.Column("is_primary_for_locality", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_branch_service_areas_id", "branch_service_areas", ["id"])
    op.create_index("ix_branch_service_areas_branch_id", "branch_service_areas", ["branch_id"])
    op.create_index("ix_branch_service_areas_district_id", "branch_service_areas", ["district_id"])
    op.create_index("ix_branch_service_areas_service_zone_id", "branch_service_areas", ["service_zone_id"])
    op.create_index("ix_branch_service_areas_locality_name", "branch_service_areas", ["locality_name"])
    op.create_index("ix_branch_service_areas_postal_code", "branch_service_areas", ["postal_code"])
    op.create_index("ix_branch_sa_branch_district", "branch_service_areas", ["branch_id", "district_id"])

    with op.batch_alter_table("branches") as batch_op:
        batch_op.add_column(sa.Column("district_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("service_zone_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("facility_type", sa.String(length=32), nullable=True))
        batch_op.create_index("ix_branches_district_id", ["district_id"])
        batch_op.create_index("ix_branches_service_zone_id", ["service_zone_id"])
        batch_op.create_foreign_key(
            "fk_branches_district_id",
            "geo_districts",
            ["district_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_branches_service_zone_id",
            "service_zones",
            ["service_zone_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("branches") as batch_op:
        batch_op.drop_constraint("fk_branches_service_zone_id", type_="foreignkey")
        batch_op.drop_constraint("fk_branches_district_id", type_="foreignkey")
        batch_op.drop_index("ix_branches_service_zone_id")
        batch_op.drop_index("ix_branches_district_id")
        batch_op.drop_column("facility_type")
        batch_op.drop_column("service_zone_id")
        batch_op.drop_column("district_id")

    op.drop_table("branch_service_areas")
    op.drop_table("organization_service_regions")
    op.drop_table("region_activation_policies")
    op.drop_table("geo_localities")
    op.drop_table("service_zones")
    op.drop_table("geo_districts")
    op.drop_table("geo_states")
