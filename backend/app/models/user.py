from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Enum as SQLEnum, Index, Text, text
from sqlalchemy.orm import relationship
from app.database.session import Base
from app.models.enums import UserRole


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_org_branch_role", "organization_id", "branch_id", "role"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    employee_code = Column(String(32), nullable=True, index=True)
    designation = Column(String(64), nullable=True)
    employee_role_type = Column(String(40), nullable=True, index=True)
    department = Column(String(64), nullable=True)
    availability_status = Column(String(32), default="AVAILABLE", server_default="AVAILABLE", nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    phone = Column(String(50), nullable=True)
    role = Column(SQLEnum(UserRole), default=UserRole.CUSTOMER, nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    email_verified = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    is_demo_branch_login = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    must_change_password = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    last_login_at = Column(DateTime, nullable=True)
    tokens_valid_after = Column(DateTime, nullable=True)
    licensed_vehicle_types = Column(String(255), nullable=True)
    shift_start = Column(String(8), nullable=True)  # e.g. "09:00:00"
    shift_end = Column(String(8), nullable=True)    # e.g. "18:00:00"
    source_type = Column(String(40), default="VERIFIED_OPERATIONAL", server_default="VERIFIED_OPERATIONAL", nullable=False)
    source_reference = Column(String(255), nullable=True)
    verification_status = Column(String(32), default="VERIFIED", server_default="VERIFIED", nullable=False)
    preferred_language = Column(String(8), default="en", server_default="en", nullable=False)
    firebase_uid = Column(String(128), unique=True, nullable=True, index=True)
    firebase_email_verified = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    auth_provider = Column(String(24), default="jwt", server_default="jwt", nullable=False)
    firebase_linked_at = Column(DateTime(timezone=True), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    organization = relationship("Organization", back_populates="users", foreign_keys=[organization_id])
    branch = relationship("Branch", back_populates="employees", foreign_keys=[branch_id])
    customer_profile = relationship("CustomerProfile", uselist=False, back_populates="user", cascade="all, delete-orphan")
    booked_parcels = relationship("Parcel", back_populates="customer", foreign_keys="Parcel.customer_id")
    assignments = relationship("DeliveryAssignment", back_populates="employee", foreign_keys="DeliveryAssignment.employee_id")


class CustomerProfile(Base):
    __tablename__ = "customer_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    company_name = Column(String(255), nullable=True)
    gst_number = Column(String(50), nullable=True)
    default_pickup_address = Column(Text, nullable=True)
    default_delivery_address = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    user = relationship("User", back_populates="customer_profile")


class AccountInvitation(Base):
    """Expiring invitation & password-reset audit record for individual account provisioning."""

    __tablename__ = "account_invitations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    email = Column(String(255), nullable=False, index=True)
    token_jti = Column(String(64), unique=True, nullable=False, index=True)
    purpose = Column(String(32), default="INVITE", server_default="INVITE", nullable=False)
    invited_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    expires_at = Column(DateTime, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    user = relationship("User", foreign_keys=[user_id])
    invited_by = relationship("User", foreign_keys=[invited_by_id])


