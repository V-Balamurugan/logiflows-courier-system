from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Enum as SQLEnum, Text, Boolean
from sqlalchemy.orm import relationship
from app.database.session import Base
from app.models.enums import ScanType


class CustodyScan(Base):
    __tablename__ = "custody_scans"

    id = Column(Integer, primary_key=True, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    scanned_by_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True)
    previous_custodian_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_custody_prev_custodian"), nullable=True
    )
    new_custodian_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_custody_new_custodian"), nullable=True
    )
    previous_location = Column(String(255), nullable=True)
    new_location = Column(String(255), nullable=True)
    employee_role = Column(String(64), nullable=True)
    vehicle_id = Column(
        Integer, ForeignKey("vehicles.id", ondelete="SET NULL", use_alter=True, name="fk_custody_vehicle"), nullable=True
    )
    scan_reference = Column(String(120), unique=True, index=True, nullable=True)
    evidence_reference = Column(String(255), nullable=True)
    scan_type = Column(SQLEnum(ScanType), nullable=False)
    is_successful = Column(Boolean, default=True, nullable=False)
    failure_reason = Column(String(255), nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    previous_hash = Column(String(64), nullable=True)
    record_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    parcel = relationship("Parcel", back_populates="custody_scans")
    scanned_by = relationship("User", foreign_keys=[scanned_by_id])
    branch = relationship("Branch", foreign_keys=[branch_id])
    previous_custodian = relationship("User", foreign_keys=[previous_custodian_id])
    new_custodian = relationship("User", foreign_keys=[new_custodian_id])
    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])

