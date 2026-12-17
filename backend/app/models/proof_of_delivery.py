"""Proof of delivery (POD) model capturing signatures, photos, OTP, and geolocation."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database.session import Base


class ProofOfDelivery(Base):
    __tablename__ = "proof_of_delivery"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(
        Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    route_stop_id = Column(
        Integer, ForeignKey("route_stops.id", ondelete="SET NULL"), nullable=True, index=True
    )
    route_id = Column(
        Integer, ForeignKey("delivery_routes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    driver_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confirmation_session_id = Column(
        Integer, ForeignKey("delivery_confirmation_sessions.id", ondelete="SET NULL", use_alter=True, name="fk_pod_confirm_session"), nullable=True, index=True
    )

    recipient_name = Column(String(255), nullable=False)
    signature_url = Column(Text, nullable=True)
    signature_hash = Column(String(128), nullable=True)
    photo_url = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    otp_verified = Column(Boolean, default=False, nullable=False)
    otp_verified_at = Column(DateTime(timezone=True), nullable=True)
    confirmation_method = Column(String(40), default="MANUAL_POD", server_default="MANUAL_POD", nullable=False)
    delivered_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    organization = relationship("Organization")
    parcel = relationship("Parcel")
    route_stop = relationship("RouteStop")
    route = relationship("DeliveryRoute")
    driver = relationship("User", foreign_keys=[driver_id])
