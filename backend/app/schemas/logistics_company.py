"""Pydantic schemas for Tamil Nadu logistics companies, spatial verification, routing, and dispatch simulation."""
from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import VehicleType
from app.schemas.route_plan import AlternativeRouteResult, RouteStep


class LogisticsCompanyOut(BaseModel):
    """Serialized Tamil Nadu logistics company with original and verified operational GPS provenance."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    cin: str
    company_name: str
    service_category: str
    cin_activity_code: str
    registration_date: str
    registered_address: str
    normalized_address: Optional[str] = None
    pincode: str
    is_valid_pincode: bool = True
    state: str
    district: Optional[str] = None
    status: str
    roc: str
    authorized_capital_inr: float
    paidup_capital_inr: float
    data_source: str
    classification_method: str
    location_verification: str
    demo_city: str
    latitude: float
    longitude: float
    resolved_latitude: Optional[float] = None
    resolved_longitude: Optional[float] = None
    effective_latitude: float
    effective_longitude: float
    operational_label: Optional[str] = None
    coordinate_source: str = "DEMO_DATASET"
    verification_status: str = "APPROXIMATE"
    geocoding_confidence: float = 0.4
    last_verified_at: Optional[datetime] = None
    duplicate_coord_group_size: int = 1
    validation_issues: List[str] = Field(default_factory=list)
    gps_accuracy: str
    gps_is_synthetic: bool
    gps_method: str
    is_demo: bool
    is_fallback_location: bool
    gps_label: str


class PaginatedCompaniesResponse(BaseModel):
    """Paginated directory response for Tamil Nadu logistics companies."""

    items: List[LogisticsCompanyOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class CityCountItem(BaseModel):
    city: str
    count: int
    fallback_count: int = 0
    verified_count: int = 0


class CategoryCountItem(BaseModel):
    category: str
    count: int


class CityClusterGroup(BaseModel):
    """Grouped coordinate hub for city-level or identical-coord company markers (no random offsets)."""

    city: str
    district: Optional[str] = None
    latitude: float
    longitude: float
    company_count: int
    verified_count: int
    approximate_count: int
    unverified_count: int
    sample_company_name: str
    sample_cin: str


class TamilNaduStatsResponse(BaseModel):
    """Dynamic database-computed KPI and filter counts for Tamil Nadu dataset."""

    total_companies: int
    active_companies: int
    demo_gps_count: int
    verified_gps_count: int
    approximate_count: int
    unverified_count: int
    failed_verification_count: int
    invalid_pincode_count: int
    fallback_location_count: int
    address_matched_count: int
    unique_coordinate_hubs: int
    cities_count: int
    bounds: Dict[str, float]
    cities: List[CityCountItem]
    categories: List[CategoryCountItem]


class CompanyVerifyLocationRequest(BaseModel):
    """Authorized manual pin verification or separate operational warehouse location assignment."""

    latitude: float = Field(..., ge=7.5, le=14.0)
    longitude: float = Field(..., ge=75.8, le=80.8)
    operational_label: Optional[str] = Field(None, max_length=255)
    verification_status: str = Field(
        default="VERIFIED",
        pattern="^(VERIFIED|APPROXIMATE|UNVERIFIED|FAILED)$",
    )
    coordinate_source: str = Field(default="MANUAL_MAP_PIN", max_length=64)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class NearestCompanyItem(BaseModel):
    """Nearest company candidate ordered by geodesic Haversine distance."""

    company: LogisticsCompanyOut
    distance_km: float
    estimated_road_km: float


class NearestCompaniesResponse(BaseModel):
    """Response for nearest-company geospatial lookup inside Tamil Nadu."""

    origin_latitude: float
    origin_longitude: float
    origin_company_id: Optional[int] = None
    excluded_fallback: bool
    total_candidates_evaluated: int
    results: List[NearestCompanyItem]


class CompanyRouteRequest(BaseModel):
    """Request to compute road-network route distance, ETA, alternatives, and transport cost in Tamil Nadu."""

    source_company_id: int
    destination_company_id: int
    waypoint_company_ids: List[int] = Field(default_factory=list, max_length=15)
    vehicle_type: VehicleType = VehicleType.VAN
    objective: str = Field(
        default="FASTEST",
        pattern="^(FASTEST|SHORTEST|SHORTEST_DISTANCE|BALANCED)$",
    )
    provider: str = Field(default="osrm", pattern="^(osrm|openrouteservice|local)$")
    allow_fallback_simulation: bool = False
    strict_tamil_nadu: bool = True
    optimize_waypoints: bool = True


class CostBreakdown(BaseModel):
    """Itemized INR transport cost calculation for the planned corridor."""

    vehicle_type: VehicleType
    base_dispatch_inr: float
    distance_charge_inr: float
    per_km_rate_inr: float
    estimated_toll_inr: float
    fuel_surcharge_inr: float
    total_cost_inr: float
    currency: str = "INR"


class CompanyRouteStop(BaseModel):
    sequence: int
    role: str  # SOURCE | WAYPOINT | DESTINATION
    company: LogisticsCompanyOut


class MultiStopComparison(BaseModel):
    """Actual baseline vs optimized stop sequence comparison metrics."""

    original_stop_order: List[int]
    optimized_stop_order: List[int]
    original_distance_km: float
    optimized_distance_km: float
    distance_saved_km: float
    original_duration_min: float
    optimized_duration_min: float
    time_saved_min: float
    fuel_saved_liters: float = 0.0
    cost_saved_inr: float = 0.0
    optimization_runtime_ms: float
    matrix_source: str


class CompanyRouteResponse(BaseModel):
    """Road-network or fallback-corridor optimization result between Tamil Nadu companies."""

    source_company: LogisticsCompanyOut
    destination_company: LogisticsCompanyOut
    ordered_stops: List[CompanyRouteStop]
    distance_km: float
    estimated_travel_time_min: float
    cost_breakdown: CostBreakdown
    provider_used: str
    distance_basis: str
    objective_used: str = "FASTEST"
    fallback_used: bool
    fallback_reason: Optional[str] = None
    uses_fallback_locations: bool
    is_demo_coordinates: bool
    tamil_nadu_compliant: bool = True
    geometry: List[List[float]]
    geometry_is_straight_line_estimate: bool
    steps: List[RouteStep] = Field(default_factory=list)
    alternatives: List[AlternativeRouteResult] = Field(default_factory=list)
    comparison: Optional[MultiStopComparison] = None
    algorithm_notes: Optional[str] = None
    warnings: List[str] = Field(default_factory=list)


class SimulateDispatchRequest(BaseModel):
    """Request to allocate a simulated vehicle and generate non-live tracking checkpoints."""

    source_company_id: int
    destination_company_id: int
    waypoint_company_ids: List[int] = Field(default_factory=list, max_length=15)
    vehicle_type: VehicleType = VehicleType.VAN
    cargo_weight_kg: float = Field(default=150.0, gt=0.0, le=50000.0)
    provider: str = Field(default="osrm", pattern="^(osrm|openrouteservice|local)$")
    allow_fallback_simulation: bool = False
    steps: int = Field(default=8, ge=3, le=30)


class AllocatedVehiclePreview(BaseModel):
    """Allocated vehicle summary explicitly flagged as simulated dispatch."""

    vehicle_id: Optional[int] = None
    vehicle_number: str
    vehicle_type: VehicleType
    model: str
    max_weight_kg: float
    capacity_utilization_pct: float
    allocation_source: str
    is_simulated_allocation: bool = True


class SimulatedCheckpoint(BaseModel):
    """Single step along a simulated shipment tracking playback timeline."""

    step_index: int
    progress_pct: float
    latitude: float
    longitude: float
    status: str
    location_label: str
    distance_covered_km: float
    eta_remaining_min: float
    is_live_gps: bool = False


class SimulateDispatchResponse(BaseModel):
    """Simulated vehicle allocation + shipment tracking trajectory."""

    simulation_id: str
    is_simulation: bool = True
    telemetry_source: str = "SIMULATED_ROUTE_PLAYBACK"
    position_disclaimer: str = (
        "Simulated vehicle allocation and trajectory playback only. "
        "Does not represent verified company coordinates or live vehicle GPS telemetry."
    )
    allocated_vehicle: AllocatedVehiclePreview
    route: CompanyRouteResponse
    checkpoints: List[SimulatedCheckpoint]


class ImportDatasetResponse(BaseModel):
    """Summary returned after importing & validating the Tamil Nadu CSV dataset."""

    csv_path: str
    dry_run: bool = False
    total_rows_read: int
    inserted: int
    updated: int
    skipped_duplicates: int = 0
    outside_tn_count: int = 0
    total_in_database: int
    invalid_pincode_count: int = 0
    duplicate_coord_hubs: int = 0
    errors: List[str] = Field(default_factory=list)
