"""Phase 15 extension: service areas across 38 TN districts, agent presence, Rapido offers, multi-leg journeys, geofence & delivery attempts.

Revision ID: 9c3d4e5f6a8b
Revises: 9b2c3d4e5f7a
Create Date: 2026-12-01 20:50:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = "9c3d4e5f6a8b"
down_revision = "9b2c3d4e5f7a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Extend parcels with doorstep booking windows & district confirmation metadata
    op.add_column("parcels", sa.Column("sender_district", sa.String(length=100), nullable=True))
    op.add_column("parcels", sa.Column("receiver_district", sa.String(length=100), nullable=True))
    op.add_column("parcels", sa.Column("pickup_window_start", sa.DateTime(), nullable=True))
    op.add_column("parcels", sa.Column("pickup_window_end", sa.DateTime(), nullable=True))
    op.add_column("parcels", sa.Column("delivery_window_start", sa.DateTime(), nullable=True))
    op.add_column("parcels", sa.Column("delivery_window_end", sa.DateTime(), nullable=True))
    op.add_column("parcels", sa.Column("special_instructions", sa.String(length=500), nullable=True))
    op.add_column(
        "parcels",
        sa.Column("location_confirmed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )

    op.create_table(
        "service_areas",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=True),
        sa.Column("district", sa.String(length=100), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("pincode", sa.String(length=20), nullable=True),
        sa.Column("primary_hub_id", sa.Integer(), nullable=True),
        sa.Column("fallback_hub_id", sa.Integer(), nullable=True),
        sa.Column("is_serviceable", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("unavailable_reason", sa.String(length=255), nullable=True),
        sa.Column("service_radius_km", sa.Float(), server_default="35.0", nullable=False),
        sa.Column("polygon_geojson", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["primary_hub_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["fallback_hub_id"], ["branches.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_service_areas_id", "service_areas", ["id"], unique=False)
    op.create_index("ix_service_areas_organization_id", "service_areas", ["organization_id"], unique=False)
    op.create_index("ix_service_areas_district", "service_areas", ["district"], unique=False)
    op.create_index("ix_service_areas_city", "service_areas", ["city"], unique=False)
    op.create_index("ix_service_areas_pincode", "service_areas", ["pincode"], unique=False)
    op.create_index("ix_service_areas_primary_hub_id", "service_areas", ["primary_hub_id"], unique=False)
    op.create_index("ix_service_areas_fallback_hub_id", "service_areas", ["fallback_hub_id"], unique=False)

    op.create_table(
        "agent_presences",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=True),
        sa.Column("is_online", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_available", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("auto_accept_dedicated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("current_latitude", sa.Float(), nullable=True),
        sa.Column("current_longitude", sa.Float(), nullable=True),
        sa.Column("gps_accuracy_m", sa.Float(), nullable=True),
        sa.Column("heading_deg", sa.Float(), nullable=True),
        sa.Column("speed_kmh", sa.Float(), nullable=True),
        sa.Column("last_gps_at", sa.DateTime(), nullable=True),
        sa.Column("active_task_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_concurrent_tasks", sa.Integer(), server_default="5", nullable=False),
        sa.Column("reliability_score", sa.Float(), server_default="0.85", nullable=False),
        sa.Column("is_simulated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index("ix_agent_presences_id", "agent_presences", ["id"], unique=False)
    op.create_index("ix_agent_presences_organization_id", "agent_presences", ["organization_id"], unique=False)
    op.create_index("ix_agent_presences_user_id", "agent_presences", ["user_id"], unique=True)
    op.create_index("ix_agent_presences_branch_id", "agent_presences", ["branch_id"], unique=False)
    op.create_index("ix_agent_presences_is_online", "agent_presences", ["is_online"], unique=False)
    op.create_index("ix_agent_presences_current_latitude", "agent_presences", ["current_latitude"], unique=False)
    op.create_index("ix_agent_presences_current_longitude", "agent_presences", ["current_longitude"], unique=False)
    op.create_index("ix_agent_presences_last_gps_at", "agent_presences", ["last_gps_at"], unique=False)

    op.create_table(
        "pickup_requests",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("parcel_id", sa.Integer(), nullable=False),
        sa.Column("selected_branch_id", sa.Integer(), nullable=True),
        sa.Column("branch_selection_reason", sa.Text(), nullable=True),
        sa.Column("branch_candidates_json", sa.Text(), nullable=True),
        sa.Column("sender_latitude", sa.Float(), nullable=False),
        sa.Column("sender_longitude", sa.Float(), nullable=False),
        sa.Column("pickup_window_start", sa.DateTime(), nullable=True),
        sa.Column("pickup_window_end", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=40), server_default="REQUESTED", nullable=False),
        sa.Column("assigned_agent_id", sa.Integer(), nullable=True),
        sa.Column("assigned_vehicle_id", sa.Integer(), nullable=True),
        sa.Column("current_search_radius_km", sa.Float(), server_default="5.0", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("escalated_reason", sa.String(length=500), nullable=True),
        sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["selected_branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_agent_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_vehicle_id"], ["vehicles.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("parcel_id"),
    )
    op.create_index("ix_pickup_requests_id", "pickup_requests", ["id"], unique=False)
    op.create_index("ix_pickup_requests_organization_id", "pickup_requests", ["organization_id"], unique=False)
    op.create_index("ix_pickup_requests_parcel_id", "pickup_requests", ["parcel_id"], unique=True)
    op.create_index("ix_pickup_requests_selected_branch_id", "pickup_requests", ["selected_branch_id"], unique=False)
    op.create_index("ix_pickup_requests_status", "pickup_requests", ["status"], unique=False)
    op.create_index("ix_pickup_requests_assigned_agent_id", "pickup_requests", ["assigned_agent_id"], unique=False)
    op.create_index("ix_pickup_requests_idempotency_key", "pickup_requests", ["idempotency_key"], unique=True)

    op.create_table(
        "assignment_offers",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("pickup_request_id", sa.Integer(), nullable=True),
        sa.Column("parcel_id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=True),
        sa.Column("offer_type", sa.String(length=24), server_default="PICKUP", nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("pickup_eta_min", sa.Float(), nullable=False),
        sa.Column("sender_to_branch_min", sa.Float(), nullable=False),
        sa.Column("workload_score", sa.Float(), nullable=False),
        sa.Column("capacity_score", sa.Float(), nullable=False),
        sa.Column("reliability_score", sa.Float(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("score_breakdown_json", sa.Text(), nullable=True),
        sa.Column("exclusion_reason", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="CANDIDATE", nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("responded_at", sa.DateTime(), nullable=True),
        sa.Column("rejection_reason", sa.String(length=255), nullable=True),
        sa.Column("arrived_at", sa.DateTime(), nullable=True),
        sa.Column("picked_up_at", sa.DateTime(), nullable=True),
        sa.Column("handed_over_at", sa.DateTime(), nullable=True),
        sa.Column("version_id", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pickup_request_id"], ["pickup_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_assignment_offers_id", "assignment_offers", ["id"], unique=False)
    op.create_index("ix_assignment_offers_organization_id", "assignment_offers", ["organization_id"], unique=False)
    op.create_index("ix_assignment_offers_pickup_request_id", "assignment_offers", ["pickup_request_id"], unique=False)
    op.create_index("ix_assignment_offers_parcel_id", "assignment_offers", ["parcel_id"], unique=False)
    op.create_index("ix_assignment_offers_agent_id", "assignment_offers", ["agent_id"], unique=False)
    op.create_index("ix_assignment_offers_offer_type", "assignment_offers", ["offer_type"], unique=False)
    op.create_index("ix_assignment_offers_status", "assignment_offers", ["status"], unique=False)
    op.create_index("ix_assignment_offers_expires_at", "assignment_offers", ["expires_at"], unique=False)
    op.create_index(
        "uq_active_offer_parcel_type",
        "assignment_offers",
        ["parcel_id", "offer_type"],
        unique=True,
        sqlite_where=sa.text("status = 'ACCEPTED'"),
        postgresql_where=sa.text("status = 'ACCEPTED'"),
    )

    op.create_table(
        "shipment_journeys",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("parcel_id", sa.Integer(), nullable=False),
        sa.Column("origin_branch_id", sa.Integer(), nullable=True),
        sa.Column("origin_hub_id", sa.Integer(), nullable=True),
        sa.Column("dest_hub_id", sa.Integer(), nullable=True),
        sa.Column("dest_branch_id", sa.Integer(), nullable=True),
        sa.Column("bypass_hub", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("current_leg_sequence", sa.Integer(), server_default="1", nullable=False),
        sa.Column("journey_status", sa.String(length=32), server_default="PLANNED", nullable=False),
        sa.Column("selected_route_summary_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["origin_branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["origin_hub_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dest_hub_id"], ["branches.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dest_branch_id"], ["branches.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("parcel_id"),
    )
    op.create_index("ix_shipment_journeys_id", "shipment_journeys", ["id"], unique=False)
    op.create_index("ix_shipment_journeys_organization_id", "shipment_journeys", ["organization_id"], unique=False)
    op.create_index("ix_shipment_journeys_parcel_id", "shipment_journeys", ["parcel_id"], unique=True)
    op.create_index("ix_shipment_journeys_journey_status", "shipment_journeys", ["journey_status"], unique=False)

    op.create_table(
        "shipment_legs",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("journey_id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("sequence_order", sa.Integer(), nullable=False),
        sa.Column("leg_type", sa.String(length=48), nullable=False),
        sa.Column("source_label", sa.String(length=255), nullable=False),
        sa.Column("source_lat", sa.Float(), nullable=True),
        sa.Column("source_lng", sa.Float(), nullable=True),
        sa.Column("dest_label", sa.String(length=255), nullable=False),
        sa.Column("dest_lat", sa.Float(), nullable=True),
        sa.Column("dest_lng", sa.Float(), nullable=True),
        sa.Column("assigned_agent_id", sa.Integer(), nullable=True),
        sa.Column("assigned_vehicle_id", sa.Integer(), nullable=True),
        sa.Column("selected_alternative_id", sa.String(length=64), nullable=True),
        sa.Column("alternatives_json", sa.Text(), nullable=True),
        sa.Column("estimated_distance_km", sa.Float(), nullable=True),
        sa.Column("estimated_duration_min", sa.Float(), nullable=True),
        sa.Column("actual_distance_km", sa.Float(), nullable=True),
        sa.Column("actual_duration_min", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="PENDING", nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["journey_id"], ["shipment_journeys.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_agent_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_vehicle_id"], ["vehicles.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_shipment_legs_id", "shipment_legs", ["id"], unique=False)
    op.create_index("ix_shipment_legs_journey_id", "shipment_legs", ["journey_id"], unique=False)
    op.create_index("ix_shipment_legs_organization_id", "shipment_legs", ["organization_id"], unique=False)
    op.create_index("ix_shipment_legs_leg_type", "shipment_legs", ["leg_type"], unique=False)
    op.create_index("ix_shipment_legs_status", "shipment_legs", ["status"], unique=False)

    op.create_table(
        "geofence_events",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("parcel_id", sa.Integer(), nullable=True),
        sa.Column("pickup_request_id", sa.Integer(), nullable=True),
        sa.Column("route_id", sa.Integer(), nullable=True),
        sa.Column("agent_id", sa.Integer(), nullable=True),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("distance_to_target_m", sa.Float(), nullable=False),
        sa.Column("geofence_radius_m", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["pickup_request_id"], ["pickup_requests.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["route_id"], ["delivery_routes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["agent_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_geofence_events_id", "geofence_events", ["id"], unique=False)
    op.create_index("ix_geofence_events_organization_id", "geofence_events", ["organization_id"], unique=False)
    op.create_index("ix_geofence_events_parcel_id", "geofence_events", ["parcel_id"], unique=False)
    op.create_index("ix_geofence_events_event_type", "geofence_events", ["event_type"], unique=False)

    op.create_table(
        "delivery_attempts",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("parcel_id", sa.Integer(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=True),
        sa.Column("vehicle_id", sa.Integer(), nullable=True),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("attempted_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["agent_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_delivery_attempts_id", "delivery_attempts", ["id"], unique=False)
    op.create_index("ix_delivery_attempts_organization_id", "delivery_attempts", ["organization_id"], unique=False)
    op.create_index("ix_delivery_attempts_parcel_id", "delivery_attempts", ["parcel_id"], unique=False)
    op.create_index("ix_delivery_attempts_status", "delivery_attempts", ["status"], unique=False)


def downgrade() -> None:
    for tbl in (
        "delivery_attempts",
        "geofence_events",
        "shipment_legs",
        "shipment_journeys",
        "assignment_offers",
        "pickup_requests",
        "agent_presences",
        "service_areas",
    ):
        op.drop_table(tbl)

    for col in (
        "location_confirmed",
        "special_instructions",
        "delivery_window_end",
        "delivery_window_start",
        "pickup_window_end",
        "pickup_window_start",
        "receiver_district",
        "sender_district",
    ):
        op.drop_column("parcels", col)
