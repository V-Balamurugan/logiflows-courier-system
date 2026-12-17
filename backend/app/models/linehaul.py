from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    Enum as SQLEnum,
    Text,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship
from app.database.session import Base
from app.models.enums import (
    ManifestStatus,
    BagStatus,
    ManifestItemStatus,
    DiscrepancyType,
    DiscrepancySeverity,
    DiscrepancyStatus,
)


class LinehaulManifest(Base):
    """Represents a branch-to-branch linehaul vehicle transfer manifest."""

    __tablename__ = "linehaul_manifests"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    manifest_number = Column(String(64), unique=True, index=True, nullable=False)
    origin_branch_id = Column(
        Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    dest_branch_id = Column(
        Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    vehicle_id = Column(
        Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    driver_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    seal_number = Column(String(64), nullable=True)
    status = Column(
        SQLEnum(ManifestStatus), default=ManifestStatus.DRAFT, nullable=False, index=True
    )
    expected_parcel_count = Column(Integer, default=0, nullable=False)
    received_parcel_count = Column(Integer, default=0, nullable=False)
    total_weight_kg = Column(Float, default=0.0, nullable=False)
    notes = Column(Text, nullable=True)

    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    allocated_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_manifest_allocated_by"), nullable=True
    )
    loaded_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL", use_alter=True, name="fk_manifest_loaded_by"), nullable=True
    )
    dispatched_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    received_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    driver_accepted_at = Column(DateTime(timezone=True), nullable=True)
    planned_departure_at = Column(DateTime(timezone=True), nullable=True)
    qr_code_data = Column(Text, nullable=True)
    dispatched_at = Column(DateTime, nullable=True)
    arrived_at = Column(DateTime, nullable=True)
    reconciled_at = Column(DateTime, nullable=True)
    loading_completed_at = Column(DateTime, nullable=True)
    unloading_completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    organization = relationship("Organization")
    origin_branch = relationship("Branch", foreign_keys=[origin_branch_id])
    dest_branch = relationship("Branch", foreign_keys=[dest_branch_id])
    vehicle = relationship("Vehicle")
    driver = relationship("User", foreign_keys=[driver_id])
    created_by = relationship("User", foreign_keys=[created_by_id])
    dispatched_by = relationship("User", foreign_keys=[dispatched_by_id])
    received_by = relationship("User", foreign_keys=[received_by_id])
    bags = relationship("ConsolidationBag", back_populates="manifest")
    items = relationship(
        "LinehaulManifestItem", back_populates="manifest", cascade="all, delete-orphan"
    )
    discrepancies = relationship(
        "TransferDiscrepancy", back_populates="manifest", cascade="all, delete-orphan"
    )


class ConsolidationBag(Base):
    """Represents a sealed consolidation bag grouping parcels for a shared destination branch."""

    __tablename__ = "consolidation_bags"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bag_code = Column(String(64), unique=True, index=True, nullable=False)
    origin_branch_id = Column(
        Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    dest_branch_id = Column(
        Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    manifest_id = Column(
        Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True, index=True
    )
    seal_number = Column(String(64), nullable=True)
    status = Column(SQLEnum(BagStatus), default=BagStatus.OPEN, nullable=False, index=True)
    total_weight_kg = Column(Float, default=0.0, nullable=False)
    parcel_count = Column(Integer, default=0, nullable=False)
    notes = Column(Text, nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sealed_at = Column(DateTime, nullable=True)
    received_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    organization = relationship("Organization")
    origin_branch = relationship("Branch", foreign_keys=[origin_branch_id])
    dest_branch = relationship("Branch", foreign_keys=[dest_branch_id])
    manifest = relationship("LinehaulManifest", back_populates="bags")
    created_by = relationship("User", foreign_keys=[created_by_id])
    bag_items = relationship("BagItem", back_populates="bag", cascade="all, delete-orphan")


class BagItem(Base):
    """Tracks parcel membership inside a consolidation bag with active uniqueness protection."""

    __tablename__ = "bag_items"
    __table_args__ = (
        UniqueConstraint("bag_id", "parcel_id", name="uq_bag_parcel"),
        Index(
            "uq_active_parcel_in_bag",
            "parcel_id",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
            sqlite_where=text("is_active = 1"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    bag_id = Column(
        Integer, ForeignKey("consolidation_bags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(
        Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    is_active = Column(Boolean, default=True, nullable=False)
    added_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    debagged_at = Column(DateTime, nullable=True)

    bag = relationship("ConsolidationBag", back_populates="bag_items")
    parcel = relationship("Parcel")


class LinehaulManifestItem(Base):
    """Links expected consignments (loose or bagged) to a linehaul manifest and tracks inward receipt."""

    __tablename__ = "linehaul_manifest_items"
    __table_args__ = (
        UniqueConstraint("manifest_id", "parcel_id", name="uq_manifest_parcel"),
        Index(
            "uq_active_parcel_on_manifest",
            "parcel_id",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
            sqlite_where=text("is_active = 1"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    manifest_id = Column(
        Integer, ForeignKey("linehaul_manifests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(
        Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bag_id = Column(
        Integer, ForeignKey("consolidation_bags.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status = Column(
        SQLEnum(ManifestItemStatus),
        default=ManifestItemStatus.EXPECTED,
        nullable=False,
        index=True,
    )
    is_active = Column(Boolean, default=True, nullable=False)
    loaded_verified = Column(Boolean, default=False, server_default=text("false"), nullable=False)
    loaded_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL", name="fk_lmi_loaded_by"), nullable=True)
    scanned_out_at = Column(DateTime, nullable=True)
    scanned_in_at = Column(DateTime, nullable=True)
    scanned_in_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    remarks = Column(Text, nullable=True)

    manifest = relationship("LinehaulManifest", back_populates="items")
    parcel = relationship("Parcel")
    bag = relationship("ConsolidationBag")
    loaded_by = relationship("User", foreign_keys=[loaded_by_id])
    scanned_in_by = relationship("User", foreign_keys=[scanned_in_by_id])


class TransferDiscrepancy(Base):
    """Audit record for missing, damaged, excess, or seal-tampered transfer incidents."""

    __tablename__ = "transfer_discrepancies"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    manifest_id = Column(
        Integer, ForeignKey("linehaul_manifests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parcel_id = Column(
        Integer, ForeignKey("parcels.id", ondelete="SET NULL"), nullable=True, index=True
    )
    bag_id = Column(
        Integer, ForeignKey("consolidation_bags.id", ondelete="SET NULL"), nullable=True
    )
    discrepancy_type = Column(SQLEnum(DiscrepancyType), nullable=False, index=True)
    severity = Column(
        SQLEnum(DiscrepancySeverity), default=DiscrepancySeverity.HIGH, nullable=False
    )
    status = Column(
        SQLEnum(DiscrepancyStatus), default=DiscrepancyStatus.OPEN, nullable=False, index=True
    )
    description = Column(Text, nullable=False)
    resolution_notes = Column(Text, nullable=True)
    reported_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reported_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    resolved_at = Column(DateTime, nullable=True)

    organization = relationship("Organization")
    manifest = relationship("LinehaulManifest", back_populates="discrepancies")
    parcel = relationship("Parcel")
    bag = relationship("ConsolidationBag")
    reported_by = relationship("User", foreign_keys=[reported_by_id])
    resolved_by = relationship("User", foreign_keys=[resolved_by_id])


class DispatchBatch(Base):
    """FFD weight- and volume-constrained shipment consolidation batch at an origin/intermediate hub."""

    __tablename__ = "dispatch_batches"
    __table_args__ = (
        Index("ix_db_org_hub_status", "organization_id", "origin_hub_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    batch_code = Column(String(64), unique=True, index=True, nullable=False)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    origin_hub_id = Column(Integer, ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False, index=True)
    next_hub_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    final_dest_hub_id = Column(Integer, ForeignKey("branches.id", ondelete="SET NULL"), nullable=True, index=True)
    delivery_priority = Column(String(32), default="NORMAL", server_default="NORMAL", nullable=False)
    status = Column(String(32), default="OPEN", server_default="OPEN", nullable=False, index=True)
    total_parcel_count = Column(Integer, default=0, server_default="0", nullable=False)
    total_weight_kg = Column(Float, default=0.0, server_default="0.0", nullable=False)
    total_volume_cbm = Column(Float, default=0.0, server_default="0.0", nullable=False)
    capacity_utilization_pct = Column(Float, default=0.0, server_default="0.0", nullable=False)
    earliest_deadline_at = Column(DateTime(timezone=True), nullable=True)
    planned_departure_at = Column(DateTime(timezone=True), nullable=True)
    allocated_vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True)
    allocated_driver_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True, index=True)
    audit_notes_json = Column(Text, nullable=True)
    version_id = Column(Integer, default=1, server_default="1", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    origin_hub = relationship("Branch", foreign_keys=[origin_hub_id])
    next_hub = relationship("Branch", foreign_keys=[next_hub_id])
    final_dest_hub = relationship("Branch", foreign_keys=[final_dest_hub_id])
    allocated_vehicle = relationship("Vehicle", foreign_keys=[allocated_vehicle_id])
    allocated_driver = relationship("User", foreign_keys=[allocated_driver_id])
    manifest = relationship("LinehaulManifest", foreign_keys=[manifest_id])
    items = relationship("DispatchBatchItem", back_populates="batch", cascade="all, delete-orphan")


class DispatchBatchItem(Base):
    """Parcel membership inside a consolidation batch preventing duplicate conflicting active batch assignment."""

    __tablename__ = "dispatch_batch_items"
    __table_args__ = (
        UniqueConstraint("batch_id", "parcel_id", name="uq_dbi_batch_parcel"),
        Index(
            "uq_dbi_active_parcel",
            "parcel_id",
            unique=True,
            postgresql_where=text("status IN ('ACTIVE', 'LOADED')"),
            sqlite_where=text("status IN ('ACTIVE', 'LOADED')"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("dispatch_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    parcel_id = Column(Integer, ForeignKey("parcels.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    weight_kg = Column(Float, default=0.0, server_default="0.0", nullable=False)
    volume_cbm = Column(Float, default=0.0, server_default="0.0", nullable=False)
    status = Column(String(24), default="ACTIVE", server_default="ACTIVE", nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    batch = relationship("DispatchBatch", back_populates="items")
    parcel = relationship("Parcel")


class VehicleCapacityReservation(Base):
    """Atomic vehicle & driver reservation preventing double-booking and capacity overcommit."""

    __tablename__ = "vehicle_capacity_reservations"
    __table_args__ = (
        Index(
            "uq_vcr_active_vehicle",
            "vehicle_id",
            unique=True,
            postgresql_where=text("status IN ('ACTIVE', 'IN_TRANSIT')"),
            sqlite_where=text("status IN ('ACTIVE', 'IN_TRANSIT')"),
        ),
        Index(
            "uq_vcr_active_driver",
            "driver_id",
            unique=True,
            postgresql_where=text("driver_id IS NOT NULL AND status IN ('ACTIVE', 'IN_TRANSIT')"),
            sqlite_where=text("driver_id IS NOT NULL AND status IN ('ACTIVE', 'IN_TRANSIT')"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    vehicle_id = Column(Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    batch_id = Column(Integer, ForeignKey("dispatch_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    manifest_id = Column(Integer, ForeignKey("linehaul_manifests.id", ondelete="SET NULL"), nullable=True, index=True)
    reserved_weight_kg = Column(Float, default=0.0, server_default="0.0", nullable=False)
    reserved_volume_cbm = Column(Float, default=0.0, server_default="0.0", nullable=False)
    status = Column(String(24), default="ACTIVE", server_default="ACTIVE", nullable=False, index=True)
    window_start = Column(DateTime(timezone=True), nullable=True)
    window_end = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    released_at = Column(DateTime(timezone=True), nullable=True)

    vehicle = relationship("Vehicle", foreign_keys=[vehicle_id])
    driver = relationship("User", foreign_keys=[driver_id])


