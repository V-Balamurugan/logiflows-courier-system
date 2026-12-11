from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, Float, DateTime, ForeignKey, Enum as SQLEnum, Index, text
from sqlalchemy.orm import relationship
from app.database.session import Base
from app.models.enums import OperatingStatus


class Branch(Base):
    __tablename__ = "branches"
    __table_args__ = (
        Index("ix_branches_org_district_city", "organization_id", "district", "city"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    branch_code = Column(String(50), unique=True, index=True, nullable=False)
    source_branch_id = Column(String(64), unique=True, index=True, nullable=True)
    branch_name = Column(String(255), nullable=False)
    is_hub = Column(Boolean, default=False, server_default=text("false"), nullable=False, index=True)
    hub_type = Column(String(40), nullable=True)
    parent_hub_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    manager_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_branches_manager"),
        nullable=True,
    )
    handling_capacity_kg = Column(Float, nullable=True)
    sorting_capacity_per_hr = Column(Float, nullable=True)
    storage_capacity_kg = Column(Float, nullable=True)
    loading_capacity_kg = Column(Float, nullable=True)
    operating_hours = Column(String(64), default="08:00-22:00", server_default="08:00-22:00", nullable=True)
    serviceable_pincodes = Column(String(1000), nullable=True)
    address = Column(String(500), nullable=False)
    pincode = Column(String(20), nullable=False, index=True)
    city = Column(String(100), nullable=False, index=True)
    district = Column(String(100), nullable=True)
    state = Column(String(100), nullable=False)
    country = Column(String(100), default="India", nullable=False)
    district_id = Column(Integer, ForeignKey("geo_districts.id", ondelete="SET NULL"), nullable=True, index=True)
    service_zone_id = Column(Integer, ForeignKey("service_zones.id", ondelete="SET NULL"), nullable=True, index=True)
    facility_type = Column(String(32), nullable=True)  # "HUB" | "BRANCH" | "RELAY"
    contact_email = Column(String(255), nullable=False)
    contact_phone = Column(String(50), nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    operating_status = Column(SQLEnum(OperatingStatus), default=OperatingStatus.ACTIVE, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    source_type = Column(String(40), default="VERIFIED_OPERATIONAL", server_default="VERIFIED_OPERATIONAL", nullable=False)
    source_reference = Column(String(255), nullable=True)
    verification_status = Column(String(32), default="VERIFIED", server_default="VERIFIED", nullable=False)
    credentials_is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization", back_populates="branches")
    parent_hub = relationship("Branch", remote_side=[id], backref="connected_branches", foreign_keys=[parent_hub_id])
    manager = relationship("User", foreign_keys=[manager_id])
    employees = relationship("User", back_populates="branch", foreign_keys="User.branch_id")
    origin_parcels = relationship("Parcel", foreign_keys="Parcel.origin_branch_id", back_populates="origin_branch")
    dest_parcels = relationship("Parcel", foreign_keys="Parcel.dest_branch_id", back_populates="dest_branch")
    vehicles = relationship("Vehicle", back_populates="branch")

