from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, text
from sqlalchemy.orm import relationship
from app.database.session import Base


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    code = Column(String(50), unique=True, index=True, nullable=False)
    company_cin = Column(
        String(32),
        ForeignKey("logistics_companies.cin", ondelete="SET NULL", use_alter=True, name="fk_organizations_company_cin"),
        nullable=True,
        index=True,
    )
    contact_email = Column(String(255), nullable=False)
    contact_phone = Column(String(50), nullable=True)
    address = Column(String(500), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    source_type = Column(String(40), default="VERIFIED_OPERATIONAL", server_default="VERIFIED_OPERATIONAL", nullable=False)
    source_reference = Column(String(255), nullable=True)
    verification_status = Column(String(32), default="VERIFIED", server_default="VERIFIED", nullable=False)
    onboarding_status = Column(String(40), default="ACTIVE", server_default="ACTIVE", nullable=False, index=True)
    representative_name = Column(String(150), nullable=True)
    representative_verified = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    serviceable_districts = Column(Text, nullable=True)
    supported_service_types = Column(String(255), default="STANDARD,EXPRESS", server_default="STANDARD,EXPRESS", nullable=False)
    verified_at = Column(DateTime, nullable=True)
    verified_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_org_verified_by"),
        nullable=True,
    )
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    branches = relationship("Branch", back_populates="organization", cascade="all, delete-orphan")
    users = relationship("User", back_populates="organization", foreign_keys="User.organization_id")
    verified_by = relationship("User", foreign_keys=[verified_by_id])
    vehicles = relationship("Vehicle", back_populates="organization")
    logistics_company = relationship("LogisticsCompany", foreign_keys=[company_cin], lazy="joined")

