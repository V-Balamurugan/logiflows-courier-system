"""Regional geographic master hierarchy & activation policy models (Country -> State -> District -> Zone -> Locality)."""
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


class GeoState(Base):
    """State/Province master entity owning district boundaries (default TN = Tamil Nadu, India)."""

    __tablename__ = "geo_states"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(16), unique=True, index=True, nullable=False)
    name = Column(String(120), nullable=False)
    country_code = Column(String(8), default="IN", server_default="IN", nullable=False)
    country_name = Column(String(100), default="India", server_default="India", nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    bbox_min_lat = Column(Float, nullable=True)
    bbox_max_lat = Column(Float, nullable=True)
    bbox_min_lng = Column(Float, nullable=True)
    bbox_max_lng = Column(Float, nullable=True)
    boundary_geojson = Column(Text, nullable=True)
    data_source = Column(String(150), nullable=True)
    license_info = Column(String(150), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    districts = relationship("GeoDistrict", back_populates="state", cascade="all, delete-orphan")


class GeoDistrict(Base):
    """District master boundary with Polygon/MultiPolygon GeoJSON and independent operational activation state."""

    __tablename__ = "geo_districts"
    __table_args__ = (
        Index("ix_geo_districts_state_operational", "state_id", "is_operational", "activation_status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    state_id = Column(Integer, ForeignKey("geo_states.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(40), unique=True, index=True, nullable=False)  # e.g. VIRUDHUNAGAR, MADURAI
    name = Column(String(120), nullable=False, index=True)
    lgd_code = Column(String(32), nullable=True)
    headquarters_city = Column(String(120), nullable=True)
    center_lat = Column(Float, nullable=True)
    center_lng = Column(Float, nullable=True)
    bbox_min_lat = Column(Float, nullable=True)
    bbox_max_lat = Column(Float, nullable=True)
    bbox_min_lng = Column(Float, nullable=True)
    bbox_max_lng = Column(Float, nullable=True)
    geometry_type = Column(String(32), default="Polygon", server_default="Polygon", nullable=False)
    boundary_geojson = Column(Text, nullable=True)
    crs = Column(String(32), default="EPSG:4326", server_default="EPSG:4326", nullable=False)
    data_source = Column(String(200), nullable=True)
    dataset_date = Column(String(40), nullable=True)
    license_info = Column(String(150), nullable=True)
    vertex_count = Column(Integer, default=0, server_default="0", nullable=False)
    is_operational = Column(Boolean, default=False, server_default=text("false"), nullable=False, index=True)
    activation_status = Column(String(24), default="INACTIVE", server_default="INACTIVE", nullable=False, index=True)
    allow_pickup = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    allow_delivery = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    activated_at = Column(DateTime(timezone=True), nullable=True)
    deactivated_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    state = relationship("GeoState", back_populates="districts")
    service_zones = relationship("ServiceZone", back_populates="district", cascade="all, delete-orphan")
    localities = relationship("GeoLocality", back_populates="district", cascade="all, delete-orphan")


class ServiceZone(Base):
    """Sub-district operational corridor / logistics service zone."""

    __tablename__ = "service_zones"

    id = Column(Integer, primary_key=True, index=True)
    district_id = Column(Integer, ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(48), unique=True, index=True, nullable=False)
    name = Column(String(150), nullable=False)
    zone_type = Column(String(32), default="URBAN_COMMERCIAL", server_default="URBAN_COMMERCIAL", nullable=False)
    center_lat = Column(Float, nullable=True)
    center_lng = Column(Float, nullable=True)
    radius_km = Column(Float, default=15.0, server_default="15.0", nullable=False)
    priority_tier = Column(Integer, default=1, server_default="1", nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    district = relationship("GeoDistrict", back_populates="service_zones")
    localities = relationship("GeoLocality", back_populates="service_zone")


class GeoLocality(Base):
    """Verified town/locality inside a district with polygon membership and postal metadata."""

    __tablename__ = "geo_localities"
    __table_args__ = (
        UniqueConstraint("district_id", "normalized_name", name="uq_geo_locality_district_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    district_id = Column(Integer, ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False, index=True)
    service_zone_id = Column(Integer, ForeignKey("service_zones.id", ondelete="SET NULL"), nullable=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    normalized_name = Column(String(120), nullable=False, index=True)
    postal_code = Column(String(16), nullable=True, index=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    place_type = Column(String(32), default="town", server_default="town", nullable=False)
    coord_source = Column(String(120), default="OSM Nominatim", server_default="OSM Nominatim", nullable=False)
    in_verified_polygon = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    is_serviceable = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    district = relationship("GeoDistrict", back_populates="localities")
    service_zone = relationship("ServiceZone", back_populates="localities")


class RegionActivationPolicy(Base):
    """Authoritative database-backed regional activation & inter-district boundary enforcement policy."""

    __tablename__ = "region_activation_policies"

    id = Column(Integer, primary_key=True, index=True)
    policy_key = Column(String(40), unique=True, index=True, default="default", nullable=False)
    deployment_profile = Column(String(64), default="virudhunagar_prototype", nullable=False)
    active_state_code = Column(String(16), default="TN", nullable=False)
    active_district_codes_json = Column(Text, default='["VIRUDHUNAGAR"]', nullable=False)
    allow_inter_district_shipments = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    enforcement_enabled = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    inactive_region_message_en = Column(
        String(400),
        default="LogiFlows currently provides courier services within Virudhunagar district. Additional districts will be introduced in future releases.",
        nullable=False,
    )
    inactive_region_message_ta = Column(
        String(400),
        default="LogiFlows தற்போது விருதுநகர் மாவட்டத்திற்குள் மட்டுமே கூரியர் சேவைகளை வழங்குகிறது. கூடுதல் மாவட்டங்கள் எதிர்கால வெளியீடுகளில் சேர்க்கப்படும்.",
        nullable=False,
    )
    workflow_mode = Column(String(24), default="manual", server_default="manual", nullable=False)
    auto_pickup_assignment_enabled = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    auto_last_mile_assignment_enabled = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class OrganizationServiceRegion(Base):
    """Maps courier organizations to the verified districts they are authorized to serve."""

    __tablename__ = "organization_service_regions"
    __table_args__ = (
        UniqueConstraint("organization_id", "district_id", name="uq_org_service_region"),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    district_id = Column(Integer, ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False, index=True)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False, index=True)
    allow_pickup = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    allow_delivery = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    effective_from = Column(DateTime(timezone=True), nullable=True)
    effective_to = Column(DateTime(timezone=True), nullable=True)
    is_demo = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    organization = relationship("Organization")
    district = relationship("GeoDistrict")


class BranchServiceArea(Base):
    """Maps operational hubs/branches to districts, service zones, and covered localities/PIN codes."""

    __tablename__ = "branch_service_areas"
    __table_args__ = (
        Index("ix_branch_sa_branch_district", "branch_id", "district_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    branch_id = Column(Integer, ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, index=True)
    district_id = Column(Integer, ForeignKey("geo_districts.id", ondelete="CASCADE"), nullable=False, index=True)
    service_zone_id = Column(Integer, ForeignKey("service_zones.id", ondelete="SET NULL"), nullable=True, index=True)
    locality_name = Column(String(120), nullable=True, index=True)
    postal_code = Column(String(16), nullable=True, index=True)
    coverage_radius_km = Column(Float, default=15.0, server_default="15.0", nullable=False)
    is_primary_for_locality = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    is_active = Column(Boolean, default=True, server_default=text("true"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    branch = relationship("Branch")
    district = relationship("GeoDistrict")
    service_zone = relationship("ServiceZone")
