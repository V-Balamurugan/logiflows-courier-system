"""Geography API endpoints for Tamil Nadu GeoJSON boundary, 38 districts, and boundary validation."""
from typing import Any, Dict
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import get_current_active_user
from app.models.user import User
from app.services import geography_service
from app.services.regional_service import RegionalActivationService

router = APIRouter(prefix="/geography", tags=["Tamil Nadu Geography"])


@router.get("/tamil-nadu-boundary", response_model=Dict[str, Any])
def get_tamil_nadu_boundary(
    current_user: User = Depends(get_current_active_user),
):
    """Return Tamil Nadu boundary polygon, exterior state mask, and 38 district GeoJSON features."""
    return geography_service.get_tamil_nadu_geojson()


@router.get("/regional-boundary", response_model=Dict[str, Any])
def get_regional_boundary(
    include_inactive_centroids: bool = Query(True),
    db: Session = Depends(get_db),
):
    """Return GeoJSON FeatureCollection for currently activated district polygon(s) and TN context."""
    policy = RegionalActivationService.get_effective_policy(db)
    return geography_service.get_regional_boundary_geojson(
        active_district_codes=policy["active_districts"],
        include_inactive_centroids=include_inactive_centroids,
        db=db,
    )


@router.get("/validate-point", response_model=Dict[str, Any])
def validate_point_in_tamil_nadu(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Validate whether a geographic point falls inside Tamil Nadu and activated district boundaries."""
    inside = geography_service.point_in_tamil_nadu(lat, lng)
    district = (
        geography_service.resolve_tamil_nadu_district(lat=lat, lng=lng, db=db) if inside else None
    )
    svc = RegionalActivationService.validate_point_serviceable(db, lat, lng, role_label="Selected pin")
    return {
        "latitude": lat,
        "longitude": lng,
        "inside_tamil_nadu": inside,
        "nearest_district": district,
        "serviceable": svc["serviceable"],
        "district_code": svc["district_code"],
        "enforcement_enabled": svc["enforcement_enabled"],
        "message_en": svc["message_en"],
        "message_ta": svc["message_ta"],
    }
