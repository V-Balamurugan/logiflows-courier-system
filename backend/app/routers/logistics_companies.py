"""Unified FastAPI routers for Tamil Nadu logistics directory, verification, clustering, routing, and simulation."""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import get_db
from app.dependencies.auth_deps import (
    get_current_active_user,
    require_branch_manager_or_higher,
    require_org_admin,
)
from app.models.user import User
from app.schemas.logistics_company import (
    CityClusterGroup,
    CompanyRouteRequest,
    CompanyRouteResponse,
    CompanyVerifyLocationRequest,
    ImportDatasetResponse,
    LogisticsCompanyOut,
    NearestCompaniesResponse,
    PaginatedCompaniesResponse,
    SimulateDispatchRequest,
    SimulateDispatchResponse,
    TamilNaduStatsResponse,
)
from app.services import tamil_nadu_company_service as tn_service

router = APIRouter(prefix="/tn-companies", tags=["Tamil Nadu Logistics Network"])
companies_router = APIRouter(prefix="/companies", tags=["Tamil Nadu Companies Directory"])


@router.get("/stats", response_model=TamilNaduStatsResponse)
def get_tamil_nadu_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Dynamic KPI and filter counts computed live from database."""
    return tn_service.get_stats(db)


@router.get("", response_model=PaginatedCompaniesResponse)
@companies_router.get("", response_model=PaginatedCompaniesResponse)
@companies_router.get("/search", response_model=PaginatedCompaniesResponse)
def list_tamil_nadu_companies(
    q: Optional[str] = Query(None, description="Search by company name, CIN, address, district, PIN, or city"),
    city: Optional[str] = Query(None, description="Filter by demo_city in Tamil Nadu"),
    district: Optional[str] = Query(None, description="Filter by Tamil Nadu district"),
    service_category: Optional[str] = Query(None, description="Filter by service category"),
    verification_status: Optional[str] = Query(
        None, description="Filter by VERIFIED | APPROXIMATE | UNVERIFIED | FAILED"
    ),
    exclude_fallback: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=2500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Server-side paginated search for Tamil Nadu logistics companies."""
    return tn_service.list_companies(
        db=db,
        q=q,
        city=city,
        district=district,
        service_category=service_category,
        verification_status=verification_status,
        exclude_fallback=exclude_fallback,
        page=page,
        page_size=page_size,
    )


@router.get("/clusters", response_model=List[CityClusterGroup])
def get_tamil_nadu_city_clusters(
    q: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    service_category: Optional[str] = Query(None),
    exclude_fallback: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Grouped coordinate clusters showing exact company counts without synthetic random jitter."""
    return tn_service.list_city_clusters(
        db=db,
        q=q,
        city=city,
        service_category=service_category,
        exclude_fallback=exclude_fallback,
    )


@router.get("/map-points", response_model=List[LogisticsCompanyOut])
def get_tamil_nadu_map_points(
    q: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    district: Optional[str] = Query(None),
    service_category: Optional[str] = Query(None),
    exclude_fallback: bool = Query(False),
    min_lat: Optional[float] = Query(None),
    max_lat: Optional[float] = Query(None),
    min_lng: Optional[float] = Query(None),
    max_lng: Optional[float] = Query(None),
    limit: int = Query(2500, ge=1, le=2500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Return viewport-bounded Tamil Nadu companies for Leaflet marker clustering."""
    return tn_service.list_map_points(
        db=db,
        q=q,
        city=city,
        district=district,
        service_category=service_category,
        exclude_fallback=exclude_fallback,
        min_lat=min_lat,
        max_lat=max_lat,
        min_lng=min_lng,
        max_lng=max_lng,
        limit=limit,
    )


@router.get("/nearest", response_model=NearestCompaniesResponse)
def search_nearest_tamil_nadu_companies(
    lat: Optional[float] = Query(None, description="Target latitude within Tamil Nadu"),
    lng: Optional[float] = Query(None, description="Target longitude within Tamil Nadu"),
    company_id: Optional[int] = Query(None, description="Anchor company ID within Tamil Nadu"),
    limit: int = Query(10, ge=1, le=50),
    max_distance_km: Optional[float] = Query(None, ge=0.0, le=1000.0),
    service_category: Optional[str] = Query(None),
    exclude_fallback: bool = Query(True),
    include_self: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Find nearest Tamil Nadu logistics companies using Haversine geographical distance."""
    return tn_service.find_nearest_companies(
        db=db,
        lat=lat,
        lng=lng,
        company_id=company_id,
        limit=limit,
        max_distance_km=max_distance_km,
        service_category=service_category,
        exclude_fallback=exclude_fallback,
        include_self=include_self,
    )


@router.get("/{cin}", response_model=LogisticsCompanyOut)
@companies_router.get("/{cin}", response_model=LogisticsCompanyOut)
def get_company_by_cin(
    cin: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Retrieve a single Tamil Nadu logistics company by stable CIN identifier."""
    return tn_service.get_company_by_cin(db, cin)


@router.post("/{cin}/verify-location", response_model=LogisticsCompanyOut)
@companies_router.post("/{cin}/verify-location", response_model=LogisticsCompanyOut)
def verify_company_operational_location(
    cin: str,
    req: CompanyVerifyLocationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Verify/save operational GPS coordinates for a company without overwriting source CSV coords."""
    return tn_service.verify_company_location(db=db, cin=cin, req=req, current_user=current_user)


@router.post("/{cin}/geocode", response_model=LogisticsCompanyOut)
def geocode_single_company_record(
    cin: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    """Resolve candidate coordinates for one company using configured geocoder (remains APPROXIMATE until confirmed)."""
    return tn_service.geocode_single_company(db=db, cin=cin, current_user=current_user)


@router.post("/route-optimize", response_model=CompanyRouteResponse)
def optimize_tamil_nadu_company_route(
    req: CompanyRouteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Optimize corridor route, alternatives, turn-by-turn steps, and INR cost between Tamil Nadu companies."""
    return tn_service.compute_company_route(
        db=db,
        source_company_id=req.source_company_id,
        destination_company_id=req.destination_company_id,
        waypoint_company_ids=req.waypoint_company_ids,
        vehicle_type=req.vehicle_type,
        objective=req.objective,
        provider=req.provider,
        allow_fallback_simulation=req.allow_fallback_simulation,
        strict_tamil_nadu=req.strict_tamil_nadu,
        optimize_waypoints=req.optimize_waypoints,
    )


@router.post("/simulate-dispatch", response_model=SimulateDispatchResponse)
def simulate_tamil_nadu_dispatch(
    req: SimulateDispatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Simulate vehicle allocation and non-live shipment tracking playback along a Tamil Nadu route."""
    if not settings.simulated_gps_permitted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Simulated dispatch playback is disabled in this environment",
        )
    return tn_service.simulate_vehicle_dispatch(
        db=db,
        source_company_id=req.source_company_id,
        destination_company_id=req.destination_company_id,
        waypoint_company_ids=req.waypoint_company_ids,
        vehicle_type=req.vehicle_type,
        cargo_weight_kg=req.cargo_weight_kg,
        provider=req.provider,
        allow_fallback_simulation=req.allow_fallback_simulation,
        steps=req.steps,
    )


@router.post("/import", response_model=ImportDatasetResponse)
def trigger_tamil_nadu_import(
    dry_run: bool = Query(False, description="Validate dataset rows without writing changes to the database"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Admin-only idempotent import and validation of Tamil_Nadu_Logistics_GPS_Demo.csv."""
    return tn_service.import_tamil_nadu_companies(db, dry_run=dry_run)
