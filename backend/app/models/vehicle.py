from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime, ForeignKey, Enum as SQLEnum, Index, text
from sqlalchemy.orm import relationship
from app.database.session import Base
from app.models.enums import VehicleType, VehicleStatus


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        Index("ix_vehicles_org_branch_status", "organization_id", "branch_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    vehicle_number = Column(String(50), unique=True, index=True, nullable=False)
    vehicle_code = Column(String(50), index=True, nullable=True)
    vehicle_type = Column(SQLEnum(VehicleType), default=VehicleType.VAN, nullable=False)
    model = Column(String(100), nullable=True)
    max_weight_kg = Column(Float, default=500.0, nullable=False)
    max_volume_cbm = Column(Float, default=5.0, nullable=True)
    current_load_kg = Column(Float, default=0.0, server_default="0.0", nullable=False)
    fuel_type = Column(String(32), default="DIESEL", server_default="DIESEL", nullable=False)
    mileage_kmpl = Column(Float, nullable=True)
    status = Column(SQLEnum(VehicleStatus), default=VehicleStatus.AVAILABLE, nullable=False, index=True)
    assigned_employee_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    current_latitude = Column(Float, nullable=True)
    current_longitude = Column(Float, nullable=True)
    last_telemetry_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    source_type = Column(String(40), default="VERIFIED_OPERATIONAL", server_default="VERIFIED_OPERATIONAL", nullable=False)
    source_reference = Column(String(255), nullable=True)
    verification_status = Column(String(32), default="VERIFIED", server_default="VERIFIED", nullable=False)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization", back_populates="vehicles")
    branch = relationship("Branch", back_populates="vehicles")
    assigned_driver = relationship("User", foreign_keys=[assigned_employee_id])
    assignments = relationship("DeliveryAssignment", back_populates="vehicle")

