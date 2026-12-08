"""GPFD intelligent auto-dispatch models: policies, durable requests, batch offers, fairness stats, job queue & outbox."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


class DispatchPolicy(Base):
    """Configurable per-organization or platform-default GPFD auto-dispatch policy."""

    __tablename__ = "dispatch_policies"
    __table_args__ = (
        CheckConstraint("initial_radius_meters > 0", name="ck_dp_initial_radius_pos"),
        CheckConstraint("max_radius_meters >= initial_radius_meters", name="ck_dp_max_radius_ge_init"),
        CheckConstraint("offer_batch_size >= 1", name="ck_dp_batch_pos"),
        CheckConstraint("offer_timeout_seconds >= 5", name="ck_dp_timeout_min"),
        CheckConstraint("eta_weight >= 0 AND workload_weight >= 0 AND idle_weight >= 0 AND fairness_weight >= 0", name="ck_dp_weights_nonneg"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, unique=True, index=True
    )
    policy_version = Column(Integer, default=1, server_default="1", nullable=False)
    auto_dispatch_enabled = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    initial_radius_meters = Column(Integer, default=1000, server_default="1000", nullable=False)
    radius_steps_meters = Column(String(120), default="1000,2000,3000,5000", server_default="1000,2000,3000,5000", nullable=False)
    max_radius_meters = Column(Integer, default=5000, server_default="5000", nullable=False)
    offer_batch_size = Column(Integer, default=5, server_default="5", nullable=False)
    offer_timeout_seconds = Column(Integer, default=15, server_default="15", nullable=False)
    max_dispatch_duration_seconds = Column(Integer, default=900, server_default="900", nullable=False)
    last_mile_auto_dispatch_enabled = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    location_max_age_seconds = Column(Integer, default=60, server_default="60", nullable=False)
    location_max_accuracy_meters = Column(Float, default=50.0, server_default="50.0", nullable=False)
    heartbeat_timeout_seconds = Column(Integer, default=180, server_default="180", nullable=False)
    retry_cooldown_seconds = Column(Integer, default=15, server_default="15", nullable=False)
    max_offers_per_agent = Column(Integer, default=3, server_default="3", nullable=False)
    max_agent_workload = Column(Integer, default=3, server_default="3", nullable=False)
    eta_cap_seconds = Column(Integer, default=1800, server_default="1800", nullable=False)
    idle_cap_seconds = Column(Integer, default=3600, server_default="3600", nullable=False)
    scheduled_pickup_lead_minutes = Column(Integer, default=45, server_default="45", nullable=False)
    eta_weight = Column(Float, default=0.40, server_default="0.40", nullable=False)
    workload_weight = Column(Float, default=0.30, server_default="0.30", nullable=False)
    idle_weight = Column(Float, default=0.20, server_default="0.20", nullable=False)
    fairness_weight = Column(Float, default=0.10, server_default="0.10", nullable=False)
    allow_cross_branch = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    allow_cross_company = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    allow_direct_delivery = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    workflow_mode_override = Column(String(32), default="MANUAL_FIRST", server_default="MANUAL_FIRST", nullable=False)
    operating_hours_start = Column(String(8), default="06:00", server_default="06:00", nullable=False)
    operating_hours_end = Column(String(8), default="22:00", server_default="22:00", nullable=False)
    escalation_notify_roles_json = Column(Text, nullable=True)
    customer_eta_visibility = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    linehaul_auto_recommend = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    notification_channels_json = Column(Text, nullable=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class DispatchRequest(Base):
    """Durable orchestration state machine for automatic proximity-based fair dispatch."""

    __tablename__ = "dispatch_requests"
    __table_args__ = (
        CheckConstraint("current_search_radius_m > 0", name="ck_dr_radius_pos"),
        CheckConstraint("current_wave_number >= 0", name="ck_dr_wave_nonneg"),
        CheckConstraint("attempt_count >= 0", name="ck_dr_attempt_nonneg"),
        Index(
            "uq_active_dispatch_request_parcel_stage",
            "parcel_id",
            "assignment_type",
            unique=True,
            postgresql_where=text(
                "dispatch_status IN ('PENDING', 'SEARCHING', 'OFFERING', 'COLLECTING_RESPONSES', 'FINALIZING', 'RETRY_PENDING')"
            ),
            sqlite_where=text(
                "dispatch_status IN ('PENDING', 'SEARCHING', 'OFFERING', 'COLLECTING_RESPONSES', 'FINALIZING', 'RETRY_PENDING')"
            ),
        ),
        Index(
            "uq_dr_confirmed_assignment_id",
            "confirmed_assignment_id",
            unique=True,
            postgresql_where=text("confirmed_assignment_id IS NOT NULL"),
            sqlite_where=text("confirmed_assignment_id IS NOT NULL"),
        ),
        Index("ix_dr_status_next_exec", "dispatch_status", "next_execution_at"),
        Index("ix_dr_org_branch_status", "organization_id", "origin_branch_id", "dispatch_status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    origin_branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    assignment_type = Column(String(24), default="PICKUP", server_default="PICKUP", nullable=False)
    pickup_latitude = Column(Float, nullable=False)
    pickup_longitude = Column(Float, nullable=False)
    pickup_coordinate_version = Column(Integer, default=1, server_default="1", nullable=False)
    pickup_accuracy_m = Column(Float, nullable=True)
    pickup_coordinate_source = Column(String(48), default="CUSTOMER_PIN", server_default="CUSTOMER_PIN", nullable=False)
    dispatch_status = Column(String(40), default="PENDING", server_default="PENDING", nullable=False, index=True)
    current_search_radius_m = Column(Integer, default=1000, server_default="1000", nullable=False)
    current_wave_number = Column(Integer, default=0, server_default="0", nullable=False)
    attempt_count = Column(Integer, default=0, server_default="0", nullable=False)
    next_execution_at = Column(DateTime(timezone=True), nullable=True, index=True)
    overall_deadline_at = Column(DateTime(timezone=True), nullable=True)
    winning_agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    confirmed_assignment_id = Column(
        Integer, ForeignKey("delivery_assignments.id", ondelete="SET NULL"), nullable=True
    )
    policy_version = Column(Integer, default=1, server_default="1", nullable=False)
    policy_snapshot_json = Column(Text, nullable=True)
    decision_summary = Column(Text, nullable=True)
    decision_details_json = Column(Text, nullable=True)
    failure_reason = Column(String(500), nullable=True)
    idempotency_key = Column(String(120), unique=True, nullable=True, index=True)
    version_number = Column(Integer, default=1, server_default="1", nullable=False)
    finalized_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    origin_branch = relationship("Branch", foreign_keys=[origin_branch_id])
    winning_agent = relationship("User", foreign_keys=[winning_agent_id])
    offers = relationship(
        "DispatchOffer",
        back_populates="dispatch_request",
        cascade="all, delete-orphan",
        order_by="DispatchOffer.decision_score.desc()",
    )


class DispatchOffer(Base):
    """Individual agent offer emitted in a bounded GPFD batch wave."""

    __tablename__ = "dispatch_offers"
    __table_args__ = (
        UniqueConstraint("dispatch_request_id", "agent_user_id", "wave_number", name="uq_dispatch_offer_req_agent_wave"),
        CheckConstraint("straight_line_distance_m >= 0", name="ck_do_dist_nonneg"),
        CheckConstraint("decision_score >= 0", name="ck_do_score_nonneg"),
        Index("ix_do_agent_status_exp", "agent_user_id", "offer_status", "expires_at"),
        Index("ix_do_req_wave_status", "dispatch_request_id", "wave_number", "offer_status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    dispatch_request_id = Column(
        Integer, ForeignKey("dispatch_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    eligible_vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    wave_number = Column(Integer, default=1, server_default="1", nullable=False)
    straight_line_distance_m = Column(Float, default=0.0, nullable=False)
    road_distance_m = Column(Float, nullable=True)
    pickup_eta_seconds = Column(Float, nullable=True)
    eta_source = Column(String(32), default="OSRM_TABLE", server_default="OSRM_TABLE", nullable=False)
    is_degraded_estimate = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    workload_snapshot = Column(Integer, default=0, server_default="0", nullable=False)
    idle_time_snapshot_seconds = Column(Float, default=0.0, server_default="0.0", nullable=False)
    fairness_snapshot_rate = Column(Float, default=0.0, server_default="0.0", nullable=False)
    eta_score = Column(Float, default=0.0, server_default="0.0", nullable=False)
    workload_score = Column(Float, default=0.0, server_default="0.0", nullable=False)
    idle_score = Column(Float, default=0.0, server_default="0.0", nullable=False)
    fairness_score = Column(Float, default=0.0, server_default="0.0", nullable=False)
    decision_score = Column(Float, default=0.0, server_default="0.0", nullable=False)
    tie_breaker_key = Column(String(120), nullable=True)
    offer_status = Column(String(40), default="PENDING", server_default="PENDING", nullable=False, index=True)
    decline_reason = Column(String(255), nullable=True)
    closure_reason = Column(String(255), nullable=True)
    offered_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    responded_at = Column(DateTime(timezone=True), nullable=True)
    version_number = Column(Integer, default=1, server_default="1", nullable=False)

    dispatch_request = relationship("DispatchRequest", back_populates="offers")
    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    agent = relationship("User", foreign_keys=[agent_user_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    vehicle = relationship("Vehicle", foreign_keys=[eligible_vehicle_id])


class AgentDispatchStatistics(Base):
    """Rolling operational availability & assignment fairness statistics per agent."""

    __tablename__ = "agent_dispatch_statistics"

    id = Column(Integer, primary_key=True, index=True)
    agent_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recent_available_working_seconds = Column(Float, default=0.0, server_default="0.0", nullable=False)
    recent_confirmed_assignments = Column(Integer, default=0, server_default="0", nullable=False)
    recent_completed_assignments = Column(Integer, default=0, server_default="0", nullable=False)
    last_confirmed_assignment_at = Column(DateTime(timezone=True), nullable=True)
    available_waiting_seconds = Column(Float, default=0.0, server_default="0.0", nullable=False)
    current_workload = Column(Integer, default=0, server_default="0", nullable=False)
    policy_version = Column(Integer, default=1, server_default="1", nullable=False)
    stats_window_start_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    agent = relationship("User", foreign_keys=[agent_user_id])


class DispatchJob(Base):
    """Durable DB-backed background dispatch job queue supporting SKIP LOCKED workers & lease recovery."""

    __tablename__ = "dispatch_jobs"
    __table_args__ = (
        Index("ix_dj_status_sched_lease", "status", "scheduled_at", "lease_expires_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    dispatch_request_id = Column(
        Integer, ForeignKey("dispatch_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_type = Column(String(40), nullable=False)  # DISPATCH_WAVE | FINALIZE_WAVE | SCHEDULED_ACTIVATION
    status = Column(String(24), default="QUEUED", server_default="QUEUED", nullable=False, index=True)
    scheduled_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    claimed_by = Column(String(100), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempt_count = Column(Integer, default=0, server_default="0", nullable=False)
    max_attempts = Column(Integer, default=5, server_default="5", nullable=False)
    last_error = Column(Text, nullable=True)
    idempotency_key = Column(String(140), unique=True, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class DispatchOutboxEvent(Base):
    """Transactional notification & SSE outbox published after commit for guaranteed real-time delivery."""

    __tablename__ = "dispatch_outbox_events"
    __table_args__ = (
        Index("ix_doe_status_created", "status", "created_at"),
        Index("ix_doe_org_target", "organization_id", "target_user_id", "id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    dispatch_request_id = Column(
        Integer, ForeignKey("dispatch_requests.id", ondelete="CASCADE"), nullable=True, index=True
    )
    offer_id = Column(Integer, nullable=True)
    event_type = Column(String(64), nullable=False, index=True)
    payload_json = Column(Text, nullable=False)
    status = Column(String(24), default="PENDING", server_default="PENDING", nullable=False, index=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
