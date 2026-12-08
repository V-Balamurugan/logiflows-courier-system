"""Phase 17 reliability models: transactional domain outbox, unified background jobs, worker heartbeats, idempotency, notification preferences/templates/attempts/health, and webhook replay protection."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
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


class DomainOutboxEvent(Base):
    """Unified transactional domain outbox with versioned envelopes, leases, backoff, DLQ & SSE cursor replay."""

    __tablename__ = "domain_outbox_events"
    __table_args__ = (
        Index("ix_dom_outbox_status_next", "status", "next_attempt_at"),
        Index("ix_dom_outbox_tn_id", "tracking_number", "id"),
        Index("ix_dom_outbox_org_id", "organization_id", "id"),
        Index("ix_dom_outbox_user_id", "target_user_id", "id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(64), unique=True, nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)
    schema_version = Column(String(16), default="1.0", server_default="1.0", nullable=False)
    aggregate_type = Column(String(48), nullable=False, index=True)
    aggregate_id = Column(String(64), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    target_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    tracking_number = Column(String(64), nullable=True, index=True)
    correlation_id = Column(String(64), nullable=True, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    idempotency_key = Column(String(160), unique=True, nullable=True, index=True)
    payload_json = Column(Text, nullable=False)
    status = Column(String(24), default="PENDING", server_default="PENDING", nullable=False, index=True)
    claimed_by = Column(String(100), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    attempt_count = Column(Integer, default=0, server_default="0", nullable=False)
    max_attempts = Column(Integer, default=6, server_default="6", nullable=False)
    next_attempt_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    last_error = Column(Text, nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    dead_lettered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)


class PlatformBackgroundJob(Base):
    """Unified durable SKIP LOCKED job queue for notifications, webhooks, escalation, ETA/route recompute & cleanup."""

    __tablename__ = "platform_background_jobs"
    __table_args__ = (
        Index("ix_pbj_claim", "status", "priority", "scheduled_at", "lease_expires_at"),
        Index("ix_pbj_org_type", "organization_id", "job_type", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    job_type = Column(String(48), nullable=False, index=True)
    priority = Column(Integer, default=5, server_default="5", nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=True, index=True)
    payload_json = Column(Text, nullable=False)
    status = Column(String(24), default="QUEUED", server_default="QUEUED", nullable=False, index=True)
    scheduled_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    claimed_by = Column(String(100), nullable=True)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    timeout_seconds = Column(Integer, default=30, server_default="30", nullable=False)
    attempt_count = Column(Integer, default=0, server_default="0", nullable=False)
    max_attempts = Column(Integer, default=5, server_default="5", nullable=False)
    last_error = Column(Text, nullable=True)
    dead_letter_reason = Column(Text, nullable=True)
    idempotency_key = Column(String(160), unique=True, nullable=True, index=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class WorkerHeartbeat(Base):
    """Durable health heartbeat emitted by background worker processes for operational visibility."""

    __tablename__ = "worker_heartbeats"

    id = Column(Integer, primary_key=True, index=True)
    worker_id = Column(String(100), unique=True, nullable=False, index=True)
    worker_type = Column(String(40), default="PLATFORM", server_default="PLATFORM", nullable=False)
    hostname = Column(String(120), nullable=True)
    pid = Column(Integer, nullable=True)
    status = Column(String(24), default="ALIVE", server_default="ALIVE", nullable=False, index=True)
    processed_count = Column(Integer, default=0, server_default="0", nullable=False)
    failed_count = Column(Integer, default=0, server_default="0", nullable=False)
    last_job_id = Column(Integer, nullable=True)
    last_heartbeat_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class IdempotencyRecord(Base):
    """Actor- and payload-bound API idempotency key store preventing duplicate mutations and payload conflicts."""

    __tablename__ = "idempotency_records"

    id = Column(Integer, primary_key=True, index=True)
    lookup_key = Column(String(240), unique=True, nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    scope = Column(String(64), nullable=False, index=True)
    idempotency_key = Column(String(128), nullable=False, index=True)
    request_hash = Column(String(64), nullable=False)
    response_status = Column(Integer, default=200, nullable=False)
    response_body_json = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class NotificationPreference(Base):
    """Per-user notification channel & English/Tamil localization preference settings."""

    __tablename__ = "notification_preferences"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    preferred_language = Column(String(8), default="en", server_default="en", nullable=False)
    in_app_enabled = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    email_enabled = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    sms_enabled = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    web_push_enabled = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    n8n_enabled = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    category_preferences_json = Column(Text, nullable=True)
    quiet_hours_start = Column(String(8), nullable=True)
    quiet_hours_end = Column(String(8), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    user = relationship("User", foreign_keys=[user_id])


class NotificationTemplate(Base):
    """Versioned bilingual (English / Tamil) notification template definitions."""

    __tablename__ = "notification_templates"
    __table_args__ = (
        UniqueConstraint("template_code", "language", "version", "channel", name="uq_notif_tpl_code_lang_ver_ch"),
    )

    id = Column(Integer, primary_key=True, index=True)
    template_code = Column(String(80), nullable=False, index=True)
    language = Column(String(8), nullable=False, index=True)
    version = Column(Integer, default=1, server_default="1", nullable=False)
    channel = Column(String(24), default="IN_APP", server_default="IN_APP", nullable=False)
    title_template = Column(String(240), nullable=False)
    body_template = Column(Text, nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class NotificationDeliveryAttempt(Base):
    """Auditable per-attempt external or in-app delivery ledger separating acceptance from confirmation."""

    __tablename__ = "notification_delivery_attempts"

    id = Column(Integer, primary_key=True, index=True)
    notification_id = Column(
        Integer, ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    attempt_number = Column(Integer, nullable=False)
    channel = Column(String(24), nullable=False)
    provider = Column(String(32), nullable=False)
    status = Column(String(24), nullable=False, index=True)
    provider_message_id = Column(String(160), nullable=True, index=True)
    latency_ms = Column(Float, nullable=True)
    http_status_code = Column(Integer, nullable=True)
    error_detail = Column(Text, nullable=True)
    confirmed_delivered_at = Column(DateTime(timezone=True), nullable=True)
    attempted_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)


class NotificationProviderHealth(Base):
    """Persistent circuit breaker state & delivery telemetry per notification provider adapter."""

    __tablename__ = "notification_provider_health"

    id = Column(Integer, primary_key=True, index=True)
    provider_name = Column(String(32), unique=True, nullable=False, index=True)
    circuit_state = Column(String(16), default="CLOSED", server_default="CLOSED", nullable=False)
    failure_count = Column(Integer, default=0, server_default="0", nullable=False)
    consecutive_successes = Column(Integer, default=0, server_default="0", nullable=False)
    total_sent = Column(Integer, default=0, server_default="0", nullable=False)
    total_delivered = Column(Integer, default=0, server_default="0", nullable=False)
    total_failed = Column(Integer, default=0, server_default="0", nullable=False)
    last_error = Column(Text, nullable=True)
    open_until = Column(DateTime(timezone=True), nullable=True)
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_failure_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class WebhookReplayNonce(Base):
    """Bounded replay-protection store for signed inbound n8n and delivery provider webhooks."""

    __tablename__ = "webhook_replay_nonces"

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String(40), nullable=False, index=True)
    nonce = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
