"""Multi-leg shipment journeys, service areas across 38 TN districts, Rapido-style agent offers, geofencing, and delivery attempts."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import relationship

from app.database.session import Base


class ServiceArea(Base):
    """Configures Tamil Nadu 38-district serviceability, primary/fallback hubs, and PIN coverage."""

    __tablename__ = "service_areas"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    district = Column(String(100), nullable=False, index=True)
    city = Column(String(100), nullable=True, index=True)
    pincode = Column(String(20), nullable=True, index=True)
    primary_hub_id = Column(
        Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    fallback_hub_id = Column(
        Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_serviceable = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    unavailable_reason = Column(String(255), nullable=True)
    service_radius_km = Column(Float, default=35.0, server_default="35.0", nullable=False)
    polygon_geojson = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    primary_hub = relationship("Branch", foreign_keys=[primary_hub_id])
    fallback_hub = relationship("Branch", foreign_keys=[fallback_hub_id])


class AgentPresence(Base):
    """Real-time availability, GPS coordinates, and workload capacity for field pickup/delivery agents."""

    __tablename__ = "agent_presences"
    __table_args__ = (
        Index(
            "ix_ap_org_avail_lat_lng",
            "organization_id",
            "availability_state",
            "current_latitude",
            "current_longitude",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    is_online = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    is_available = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    availability_state = Column(String(24), default="OFFLINE", server_default="OFFLINE", nullable=False, index=True)
    auto_accept_dedicated = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    shift_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    current_latitude = Column(Float, nullable=True, index=True)
    current_longitude = Column(Float, nullable=True, index=True)
    gps_accuracy_m = Column(Float, default=15.0, nullable=True)
    heading_deg = Column(Float, nullable=True)
    speed_kmh = Column(Float, nullable=True)
    device_recorded_at = Column(DateTime(timezone=True), nullable=True)
    server_received_at = Column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True, index=True)
    available_since_at = Column(DateTime(timezone=True), nullable=True)
    location_source = Column(String(40), default="BROWSER_GPS", server_default="BROWSER_GPS", nullable=False)
    location_anomaly_flag = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    location_anomaly_reason = Column(String(255), nullable=True)
    last_gps_at = Column(DateTime, nullable=True, index=True)
    active_task_count = Column(Integer, default=0, server_default="0", nullable=False)
    max_concurrent_tasks = Column(Integer, default=5, server_default="5", nullable=False)
    reliability_score = Column(Float, default=0.85, server_default="0.85", nullable=False)
    is_simulated = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    agent = relationship("User", foreign_keys=[user_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])


class PickupRequest(Base):
    """Doorstep pickup orchestration state anchored to automatic branch selection and Rapido-style offers."""

    __tablename__ = "pickup_requests"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(
        Integer, ForeignKey("parcels.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    selected_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    branch_selection_reason = Column(Text, nullable=True)
    branch_candidates_json = Column(Text, nullable=True)
    sender_latitude = Column(Float, nullable=False)
    sender_longitude = Column(Float, nullable=False)
    pickup_window_start = Column(DateTime, nullable=True)
    pickup_window_end = Column(DateTime, nullable=True)
    status = Column(String(40), default="REQUESTED", server_default="REQUESTED", nullable=False, index=True)
    assigned_agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    current_search_radius_km = Column(Float, default=5.0, server_default="5.0", nullable=False)
    attempt_count = Column(Integer, default=0, server_default="0", nullable=False)
    escalated_reason = Column(String(500), nullable=True)
    idempotency_key = Column(String(120), unique=True, nullable=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    selected_branch = relationship("Branch", foreign_keys=[selected_branch_id])
    assigned_agent = relationship("User", foreign_keys=[assigned_agent_id])
    assigned_vehicle = relationship("Vehicle", foreign_keys=[assigned_vehicle_id])
    offers = relationship(
        "AssignmentOffer",
        back_populates="pickup_request",
        cascade="all, delete-orphan",
        order_by="AssignmentOffer.score.desc()",
    )


class AssignmentOffer(Base):
    """Ranked agent offer & temporary reservation preventing double-accept race conditions."""

    __tablename__ = "assignment_offers"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pickup_request_id = Column(
        Integer, ForeignKey("pickup_requests.id", ondelete="CASCADE"), nullable=True, index=True
    )
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    offer_type = Column(String(24), default="PICKUP", server_default="PICKUP", nullable=False, index=True)
    score = Column(Float, default=0.0, nullable=False)
    pickup_eta_min = Column(Float, default=0.0, nullable=False)
    sender_to_branch_min = Column(Float, default=0.0, nullable=False)
    workload_score = Column(Float, default=0.0, nullable=False)
    capacity_score = Column(Float, default=0.0, nullable=False)
    reliability_score = Column(Float, default=0.85, nullable=False)
    distance_km = Column(Float, default=0.0, nullable=False)
    score_breakdown_json = Column(Text, nullable=True)
    exclusion_reason = Column(String(255), nullable=True)
    status = Column(String(32), default="CANDIDATE", server_default="CANDIDATE", nullable=False, index=True)
    expires_at = Column(DateTime, nullable=True, index=True)
    responded_at = Column(DateTime, nullable=True)
    rejection_reason = Column(String(255), nullable=True)
    arrived_at = Column(DateTime, nullable=True)
    picked_up_at = Column(DateTime, nullable=True)
    handed_over_at = Column(DateTime, nullable=True)
    version_id = Column(Integer, default=1, server_default="1", nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    pickup_request = relationship("PickupRequest", back_populates="offers")
    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    agent = relationship("User", foreign_keys=[agent_id])
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])


Index(
    "uq_active_offer_parcel_type",
    AssignmentOffer.parcel_id,
    AssignmentOffer.offer_type,
    unique=True,
    sqlite_where=AssignmentOffer.status == "ACCEPTED",
    postgresql_where=AssignmentOffer.status == "ACCEPTED",
)


class ShipmentJourney(Base):
    """End-to-end connected shipment journey decomposed into auditable legs."""

    __tablename__ = "shipment_journeys"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(
        Integer, ForeignKey("parcels.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    origin_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    origin_hub_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    dest_hub_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    dest_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    bypass_hub = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    current_leg_sequence = Column(Integer, default=1, server_default="1", nullable=False)
    journey_status = Column(String(32), default="PLANNED", server_default="PLANNED", nullable=False, index=True)
    selected_route_summary_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    legs = relationship(
        "ShipmentLeg",
        back_populates="journey",
        cascade="all, delete-orphan",
        order_by="ShipmentLeg.sequence_order.asc()",
    )


class ShipmentLeg(Base):
    """Single movement leg with selected route + up to 3 alternative road routes and actual/estimated telemetry."""

    __tablename__ = "shipment_legs"

    id = Column(Integer, primary_key=True, index=True)
    journey_id = Column(
        Integer, ForeignKey("shipment_journeys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sequence_order = Column(Integer, nullable=False)
    leg_type = Column(String(48), nullable=False, index=True)
    source_label = Column(String(255), nullable=False)
    source_lat = Column(Float, nullable=True)
    source_lng = Column(Float, nullable=True)
    dest_label = Column(String(255), nullable=False)
    dest_lat = Column(Float, nullable=True)
    dest_lng = Column(Float, nullable=True)
    assigned_agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assigned_vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    selected_alternative_id = Column(String(64), nullable=True)
    alternatives_json = Column(Text, nullable=True)
    estimated_distance_km = Column(Float, nullable=True)
    estimated_duration_min = Column(Float, nullable=True)
    actual_distance_km = Column(Float, nullable=True)
    actual_duration_min = Column(Float, nullable=True)
    status = Column(String(32), default="PENDING", server_default="PENDING", nullable=False, index=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    journey = relationship("ShipmentJourney", back_populates="legs")
    assigned_agent = relationship("User", foreign_keys=[assigned_agent_id])
    assigned_vehicle = relationship("Vehicle", foreign_keys=[assigned_vehicle_id])


class GeofenceEvent(Base):
    """Records arrival/departure geofence crossings without auto-transferring custody unverified."""

    __tablename__ = "geofence_events"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True, index=True)
    pickup_request_id = Column(Integer, ForeignKey("pickup_requests.id", ondelete="SET NULL"), nullable=True)
    route_id = Column(Integer, ForeignKey("delivery_routes.id", ondelete="SET NULL"), nullable=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    event_type = Column(String(48), nullable=False, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    distance_to_target_m = Column(Float, nullable=False)
    geofence_radius_m = Column(Float, default=75.0, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)


class DeliveryAttempt(Base):
    """Structured record of last-mile delivery attempts, failures, reschedules, and returns."""

    __tablename__ = "delivery_attempts"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    attempt_number = Column(Integer, default=1, nullable=False)
    status = Column(String(32), nullable=False, index=True)
    failure_reason = Column(String(255), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    attempted_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
