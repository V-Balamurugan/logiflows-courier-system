"""Driver location breadcrumb history and dynamic route alerts."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Enum as SQLEnum, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import relationship

from app.database.session import Base
from app.models.enums import AlertSeverity, RouteAlertType


class DriverLocation(Base):
    __tablename__ = "driver_locations"
    __table_args__ = (
        Index("ix_driver_locations_driver_recorded", "driver_id", "recorded_at"),
        Index("ix_driver_locations_route_recorded", "route_id", "recorded_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    driver_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    route_id = Column(
        Integer, ForeignKey("delivery_routes.id", ondelete="SET NULL"), nullable=True, index=True
    )

    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    matched_latitude = Column(Float, nullable=True)
    matched_longitude = Column(Float, nullable=True)
    speed_kmh = Column(Float, default=0.0, nullable=False)
    heading = Column(Float, default=0.0, nullable=False)
    accuracy_m = Column(Float, nullable=True)
    battery_pct = Column(Float, nullable=True)
    is_charging = Column(Boolean, default=False, nullable=False)
    telemetry_source = Column(String(50), default="REAL_DEVICE_GPS", server_default="REAL_DEVICE_GPS", nullable=False)
    is_simulated = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    recorded_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    organization = relationship("Organization")
    driver = relationship("User", foreign_keys=[driver_id])
    route = relationship("DeliveryRoute")


class RouteAlert(Base):
    __tablename__ = "route_alerts"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    route_id = Column(
        Integer, ForeignKey("delivery_routes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    driver_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    alert_type = Column(SQLEnum(RouteAlertType), nullable=False, index=True)
    severity = Column(SQLEnum(AlertSeverity), default=AlertSeverity.WARNING, nullable=False)
    message = Column(String(500), nullable=False)
    metadata_json = Column(Text, nullable=True)
    is_resolved = Column(Boolean, default=False, nullable=False, index=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    organization = relationship("Organization")
    route = relationship("DeliveryRoute")
    driver = relationship("User", foreign_keys=[driver_id])
