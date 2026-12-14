from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, Integer, String, DateTime, Float, ForeignKey, Enum as SQLEnum, Text, Index, text
from sqlalchemy.orm import relationship
from app.database.session import Base
from app.models.enums import AssignmentType, AssignmentStatus


class DeliveryAssignment(Base):
    __tablename__ = "delivery_assignments"
    __table_args__ = (
        Index(
            "uq_active_parcel_assignment",
            "parcel_id",
            unique=True,
            postgresql_where=text("status IN ('ASSIGNED', 'IN_PROGRESS')"),
            sqlite_where=text("status IN ('ASSIGNED', 'IN_PROGRESS')")
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True)
    assignment_type = Column(SQLEnum(AssignmentType), default=AssignmentType.LAST_MILE, nullable=False)
    assignment_source = Column(
        String(32), default="MANUAL_ASSIGNMENT", server_default="MANUAL_ASSIGNMENT", nullable=False
    )
    dispatch_request_id = Column(
        Integer,
        ForeignKey("dispatch_requests.id", ondelete="SET NULL", use_alter=True, name="fk_assignment_dispatch_request"),
        nullable=True,
        index=True,
    )
    status = Column(SQLEnum(AssignmentStatus), default=AssignmentStatus.ASSIGNED, nullable=False, index=True)
    workflow_stage = Column(
        String(48), default="ASSIGNED", server_default="ASSIGNED", nullable=False, index=True
    )
    workflow_version = Column(Integer, default=1, server_default="1", nullable=False)
    version_id = Column(Integer, default=1, server_default="1", nullable=False)
    pickup_nav_started_at = Column(DateTime(timezone=True), nullable=True)
    arrived_at_pickup_at = Column(DateTime(timezone=True), nullable=True)
    pickup_arrival_lat = Column(Float, nullable=True)
    pickup_arrival_lng = Column(Float, nullable=True)
    pickup_qr_verified_at = Column(DateTime(timezone=True), nullable=True)
    picked_up_at = Column(DateTime(timezone=True), nullable=True)
    pickup_confirmed_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_assignment_pickup_confirmer"), nullable=True
    )
    pickup_lat = Column(Float, nullable=True)
    pickup_lng = Column(Float, nullable=True)
    next_destination_type = Column(String(32), nullable=True)
    next_destination_branch_id = Column(
        Integer, ForeignKey("branches.id", ondelete="SET NULL", use_alter=True, name="fk_assignment_next_branch"), nullable=True
    )
    next_destination_label = Column(String(255), nullable=True)
    next_destination_address = Column(Text, nullable=True)
    next_destination_lat = Column(Float, nullable=True)
    next_destination_lng = Column(Float, nullable=True)
    next_destination_distance_km = Column(Float, nullable=True)
    next_destination_duration_min = Column(Float, nullable=True)
    transport_started_at = Column(DateTime(timezone=True), nullable=True)
    destination_arrived_at = Column(DateTime(timezone=True), nullable=True)
    destination_arrival_lat = Column(Float, nullable=True)
    destination_arrival_lng = Column(Float, nullable=True)
    active_route_id = Column(
        Integer, ForeignKey("delivery_routes.id", ondelete="SET NULL", use_alter=True, name="fk_assignment_active_route"), nullable=True, index=True
    )
    handover_verification_id = Column(
        Integer, ForeignKey("custody_handovers.id", ondelete="SET NULL", use_alter=True, name="fk_assignment_handover"), nullable=True
    )
    current_custody_scan_id = Column(
        Integer, ForeignKey("custody_scans.id", ondelete="SET NULL", use_alter=True, name="fk_assignment_custody_scan"), nullable=True
    )
    assigned_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_assignment_assigned_by"), nullable=True
    )
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    declined_at = Column(DateTime(timezone=True), nullable=True)
    decline_reason = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    assigned_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    parcel = relationship("Parcel", back_populates="assignments")
    employee = relationship("User", back_populates="assignments", foreign_keys=[employee_id])
    vehicle = relationship("Vehicle", back_populates="assignments")

