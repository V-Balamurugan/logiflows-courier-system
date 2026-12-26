"""Extended Phase 20 operational, warehouse, workforce, fleet, SLA, bulk booking, and offline sync models."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


class RescheduleRequest(Base):
    """Structured pickup/delivery rescheduling request supporting NDR and customer self-service."""

    __tablename__ = "reschedule_requests"
    __table_args__ = (
        Index("ix_resched_org_status", "organization_id", "status"),
        Index("ix_resched_parcel_type", "parcel_id", "request_type"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    requested_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    requester_role = Column(String(32), nullable=False)
    request_type = Column(String(24), default="DELIVERY", server_default="DELIVERY", nullable=False)
    status = Column(String(24), default="REQUESTED", server_default="REQUESTED", nullable=False, index=True)
    requested_date = Column(Date, nullable=False)
    time_window = Column(String(32), default="MORNING_09_12", server_default="MORNING_09_12", nullable=False)
    reason = Column(Text, nullable=False)
    updated_address = Column(Text, nullable=True)
    reviewed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    requested_by = relationship("User", foreign_keys=[requested_by_id])
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_id])


class ShipmentIncident(Base):
    """Formal investigation case for lost, damaged, custody-discrepancy, or transportation incidents."""

    __tablename__ = "shipment_incidents"
    __table_args__ = (
        Index("ix_inc_org_status_cat", "organization_id", "status", "category"),
    )

    id = Column(Integer, primary_key=True, index=True)
    incident_code = Column(String(48), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True)
    reported_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    investigator_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    category = Column(String(48), nullable=False, index=True)
    severity = Column(String(24), default="HIGH", server_default="HIGH", nullable=False, index=True)
    status = Column(String(32), default="REPORTED", server_default="REPORTED", nullable=False, index=True)
    last_known_custody = Column(String(255), nullable=True)
    description = Column(Text, nullable=False)
    evidence_json = Column(Text, nullable=True)
    investigation_notes = Column(Text, nullable=True)
    resolution_summary = Column(Text, nullable=True)
    liability_party = Column(String(64), nullable=True)
    liability_approved = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    parcel = relationship("Parcel", foreign_keys=[parcel_id])
    investigator = relationship("User", foreign_keys=[investigator_id])
    claims = relationship("IncidentClaim", back_populates="incident", cascade="all, delete-orphan")


class IncidentClaim(Base):
    """Monetary compensation claim linked to a shipment incident requiring authorized adjudication."""

    __tablename__ = "incident_claims"

    id = Column(Integer, primary_key=True, index=True)
    claim_code = Column(String(48), unique=True, nullable=False, index=True)
    incident_id = Column(Integer, ForeignKey("shipment_incidents.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    claimant_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    claimed_amount_inr = Column(Numeric(12, 2), nullable=False)
    approved_amount_inr = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    status = Column(String(24), default="SUBMITTED", server_default="SUBMITTED", nullable=False, index=True)
    justification = Column(Text, nullable=False)
    reviewed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_notes = Column(Text, nullable=True)
    refund_id = Column(Integer, ForeignKey("refunds.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    incident = relationship("ShipmentIncident", back_populates="claims")
    parcel = relationship("Parcel", foreign_keys=[parcel_id])


class WeightDiscrepancy(Base):
    """Auditable branch weight verification vs customer declaration and billing adjustment."""

    __tablename__ = "weight_discrepancies"
    __table_args__ = (
        Index("ix_wdisc_org_status", "organization_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    recorded_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    declared_weight_kg = Column(Float, nullable=False)
    measured_weight_kg = Column(Float, nullable=False)
    volumetric_weight_kg = Column(Float, nullable=False)
    chargeable_weight_kg = Column(Float, nullable=False)
    additional_charge_inr = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    evidence_notes = Column(Text, nullable=True)
    status = Column(String(24), default="DETECTED", server_default="DETECTED", nullable=False, index=True)
    disputed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    dispute_reason = Column(Text, nullable=True)
    reviewed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    parcel = relationship("Parcel", foreign_keys=[parcel_id])


class WarehouseStorageLocation(Base):
    """Physical rack/bin/zone slot within a branch or regional hub warehouse."""

    __tablename__ = "warehouse_storage_locations"
    __table_args__ = (
        UniqueConstraint("branch_id", "location_code", name="uq_wh_loc_branch_code"),
        CheckConstraint("capacity_parcels > 0", name="ck_wh_loc_positive_cap"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True)
    zone_code = Column(String(32), nullable=False, index=True)
    rack_code = Column(String(32), nullable=False)
    bin_code = Column(String(32), nullable=False)
    location_code = Column(String(64), nullable=False)
    capacity_parcels = Column(Integer, default=50, server_default="50", nullable=False)
    current_occupancy = Column(Integer, default=0, server_default="0", nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    notes = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class InventoryReconciliation(Base):
    """Non-destructive physical warehouse inventory audit comparing scanned vs recorded hub custody."""

    __tablename__ = "inventory_reconciliations"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True)
    reconciled_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(32), default="COMPLETED", server_default="COMPLETED", nullable=False, index=True)
    expected_count = Column(Integer, default=0, nullable=False)
    scanned_count = Column(Integer, default=0, nullable=False)
    missing_tracking_numbers_json = Column(Text, nullable=True)
    unexpected_tracking_numbers_json = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class SLAPolicy(Base):
    """Configurable per-organization and per-service-type stage deadline policy."""

    __tablename__ = "sla_policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "service_type", name="uq_sla_org_service"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    service_type = Column(String(32), nullable=False)
    pickup_hours = Column(Integer, default=6, server_default="6", nullable=False)
    origin_processing_hours = Column(Integer, default=4, server_default="4", nullable=False)
    sorting_hours = Column(Integer, default=4, server_default="4", nullable=False)
    linehaul_hours = Column(Integer, default=18, server_default="18", nullable=False)
    dest_processing_hours = Column(Integer, default=4, server_default="4", nullable=False)
    delivery_hours = Column(Integer, default=8, server_default="8", nullable=False)
    return_hours = Column(Integer, default=48, server_default="48", nullable=False)
    support_response_hours = Column(Integer, default=4, server_default="4", nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class SLAViolation(Base):
    """Recorded SLA deadline breach or approaching-breach alert for shipments or support tickets."""

    __tablename__ = "sla_violations"
    __table_args__ = (
        Index("ix_slav_org_status_sev", "organization_id", "status", "severity"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=True, index=True)
    ticket_id = Column(Integer, ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=True, index=True)
    sla_policy_id = Column(Integer, ForeignKey("sla_policies.id", ondelete="SET NULL"), nullable=True)
    stage_name = Column(String(48), nullable=False, index=True)
    deadline_at = Column(DateTime(timezone=True), nullable=False)
    breached_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    delay_minutes = Column(Integer, default=0, nullable=False)
    severity = Column(String(24), default="HIGH", server_default="HIGH", nullable=False)
    status = Column(String(24), default="OPEN", server_default="OPEN", nullable=False, index=True)
    delay_reason = Column(Text, nullable=True)
    escalated_to_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolution_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class EmployeeShift(Base):
    """Scheduled working shift for operational employees."""

    __tablename__ = "employee_shifts"
    __table_args__ = (
        Index("ix_eshift_emp_date", "employee_id", "shift_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    shift_date = Column(Date, nullable=False, index=True)
    shift_name = Column(String(64), default="DAY_SHIFT", server_default="DAY_SHIFT", nullable=False)
    start_time = Column(String(16), default="08:00:00", server_default="08:00:00", nullable=False)
    end_time = Column(String(16), default="20:00:00", server_default="20:00:00", nullable=False)
    status = Column(String(24), default="SCHEDULED", server_default="SCHEDULED", nullable=False)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class EmployeeLeaveRequest(Base):
    """Employee leave application & manager approval governing dispatch eligibility."""

    __tablename__ = "employee_leave_requests"
    __table_args__ = (
        Index("ix_eleave_emp_status", "employee_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    leave_type = Column(String(32), default="CASUAL", server_default="CASUAL", nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String(24), default="PENDING", server_default="PENDING", nullable=False, index=True)
    reviewed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    review_notes = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class EmployeeAttendance(Base):
    """Daily employee check-in / attendance status."""

    __tablename__ = "employee_attendance"
    __table_args__ = (
        UniqueConstraint("employee_id", "attendance_date", name="uq_emp_att_day"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    employee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    attendance_date = Column(Date, default=date.today, nullable=False)
    status = Column(String(24), default="PRESENT", server_default="PRESENT", nullable=False)
    check_in_at = Column(DateTime(timezone=True), nullable=True)
    check_out_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(String(500), nullable=True)


class VehicleMaintenanceRecord(Base):
    """Fleet maintenance schedule and service completion history."""

    __tablename__ = "vehicle_maintenance_records"
    __table_args__ = (
        Index("ix_vmaint_veh_status", "vehicle_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    maintenance_type = Column(String(48), default="ROUTINE_SERVICE", server_default="ROUTINE_SERVICE", nullable=False)
    status = Column(String(24), default="SCHEDULED", server_default="SCHEDULED", nullable=False, index=True)
    scheduled_date = Column(Date, nullable=False)
    completed_date = Column(Date, nullable=True)
    odometer_km = Column(Float, nullable=True)
    cost_inr = Column(Numeric(12, 2), default=Decimal("0.00"), server_default="0.00", nullable=False)
    vendor_name = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class VehicleBreakdownReport(Base):
    """Operational breakdown event supporting emergency replacement vehicle assignment."""

    __tablename__ = "vehicle_breakdown_reports"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True)
    severity = Column(String(24), default="HIGH", server_default="HIGH", nullable=False)
    status = Column(String(24), default="REPORTED", server_default="REPORTED", nullable=False, index=True)
    location_text = Column(String(255), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    description = Column(Text, nullable=False)
    replacement_vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    replacement_assigned_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class BulkBookingJob(Base):
    """CSV/XLSX bulk parcel import batch with preview/commit row audit."""

    __tablename__ = "bulk_booking_jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_code = Column(String(48), unique=True, nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    uploaded_by_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name = Column(String(200), nullable=False)
    status = Column(String(32), default="PREVIEWED", server_default="PREVIEWED", nullable=False, index=True)
    total_rows = Column(Integer, default=0, nullable=False)
    valid_rows = Column(Integer, default=0, nullable=False)
    created_count = Column(Integer, default=0, nullable=False)
    failed_count = Column(Integer, default=0, nullable=False)
    summary_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    rows = relationship("BulkBookingRow", back_populates="job", cascade="all, delete-orphan")


class BulkBookingRow(Base):
    """Individual row result inside a bulk booking job."""

    __tablename__ = "bulk_booking_rows"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("bulk_booking_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    row_number = Column(Integer, nullable=False)
    status = Column(String(24), nullable=False)
    tracking_number = Column(String(48), nullable=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True)
    quoted_total_inr = Column(Numeric(12, 2), nullable=True)
    error_message = Column(Text, nullable=True)
    payload_json = Column(Text, nullable=False)

    job = relationship("BulkBookingJob", back_populates="rows")


class OfflineSyncEvent(Base):
    """Auditable idempotent batch synchronization record for offline delivery agents."""

    __tablename__ = "offline_sync_events"
    __table_args__ = (
        UniqueConstraint("agent_id", "idempotency_key", name="uq_offline_sync_agent_idem"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    client_event_id = Column(String(80), nullable=False)
    idempotency_key = Column(String(120), nullable=False)
    event_type = Column(String(48), nullable=False)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True)
    payload_json = Column(Text, nullable=False)
    client_timestamp = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(24), nullable=False, index=True)
    result_detail = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
