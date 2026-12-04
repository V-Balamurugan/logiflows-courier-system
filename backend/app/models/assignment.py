from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Enum as SQLEnum, Text, Index, text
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
    version_id = Column(Integer, default=1, server_default="1", nullable=False)
    notes = Column(Text, nullable=True)
    assigned_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    parcel = relationship("Parcel", back_populates="assignments")
    employee = relationship("User", back_populates="assignments", foreign_keys=[employee_id])
    vehicle = relationship("Vehicle", back_populates="assignments")

