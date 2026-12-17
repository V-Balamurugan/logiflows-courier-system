"""ORM model for Tamil Nadu registered logistics & courier companies with GPS provenance and verification."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, text
from app.database.session import Base


class LogisticsCompany(Base):
    """Registered logistics company record preserving source CSV fields alongside verified operational coordinates."""

    __tablename__ = "logistics_companies"

    id = Column(Integer, primary_key=True, index=True)
    cin = Column(String(32), unique=True, index=True, nullable=False)
    company_name = Column(String(500), index=True, nullable=False)
    service_category = Column(String(64), index=True, nullable=False)
    cin_activity_code = Column(String(20), nullable=False)
    registration_date = Column(String(32), nullable=False)
    registered_address = Column(String(1000), nullable=False)
    normalized_address = Column(String(1000), nullable=True)
    pincode = Column(String(20), index=True, nullable=False)
    is_valid_pincode = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    state = Column(String(100), index=True, nullable=False, default="Tamil Nadu")
    district = Column(String(100), index=True, nullable=True)
    status = Column(String(50), index=True, nullable=False, default="Active")
    roc = Column(String(100), nullable=False)
    authorized_capital_inr = Column(Float, nullable=False, default=0.0)
    paidup_capital_inr = Column(Float, nullable=False, default=0.0)
    data_source = Column(String(100), nullable=False)
    classification_method = Column(String(100), nullable=False)
    location_verification = Column(String(50), index=True, nullable=False, default="not_geocoded")
    demo_city = Column(String(100), index=True, nullable=False)

    # Original dataset coordinates (preserved immutably)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)

    # Verified / operational coordinates resolved via geocoding or manual pin confirmation
    resolved_latitude = Column(Float, nullable=True)
    resolved_longitude = Column(Float, nullable=True)
    operational_label = Column(String(255), nullable=True)
    coordinate_source = Column(String(64), nullable=False, default="DEMO_DATASET", server_default="DEMO_DATASET")
    verification_status = Column(String(32), index=True, nullable=False, default="APPROXIMATE", server_default="APPROXIMATE")
    geocoding_confidence = Column(Float, nullable=False, default=0.4, server_default="0.4")
    last_verified_at = Column(DateTime, nullable=True)
    verified_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    duplicate_coord_group_size = Column(Integer, nullable=False, default=1, server_default="1")
    validation_issues = Column(Text, nullable=True)

    gps_accuracy = Column(String(64), nullable=False, default="regional_demo_only")
    gps_is_synthetic = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    gps_method = Column(String(100), index=True, nullable=False)
    is_demo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    is_fallback_location = Column(Boolean, index=True, nullable=False, default=False, server_default=text("false"))
    source_type = Column(String(40), nullable=False, default="IMPORTED_COMPANY_MASTER", server_default="IMPORTED_COMPANY_MASTER")
    source_reference = Column(String(255), nullable=True, default="Tamil_Nadu_Logistics_GPS_Demo.csv", server_default="Tamil_Nadu_Logistics_GPS_Demo.csv")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    @property
    def effective_latitude(self) -> float:
        """Return verified operational latitude when available, else original dataset latitude."""
        return float(self.resolved_latitude if self.resolved_latitude is not None else self.latitude)

    @property
    def effective_longitude(self) -> float:
        """Return verified operational longitude when available, else original dataset longitude."""
        return float(self.resolved_longitude if self.resolved_longitude is not None else self.longitude)

    @property
    def gps_label(self) -> str:
        """Human-facing provenance badge distinguishing approximate demo coords from verified GPS."""
        if self.verification_status == "VERIFIED" and self.resolved_latitude is not None:
            return "Verified GPS Location"
        if (
            self.gps_is_synthetic
            or self.is_demo
            or self.gps_accuracy == "regional_demo_only"
            or self.location_verification == "not_geocoded"
        ):
            return "Demo GPS Location"
        return "Verified GPS Location"
