"""Geography API endpoints for Tamil Nadu GeoJSON boundary, 38 districts, and boundary validation."""
from typing import Any, Dict
from fastapi import APIRouter, Depends, Query

from app.dependencies.auth_deps import get_current_active_user
from app.models.user import User
from app.services import geography_service

router = APIRouter(prefix="/geography", tags=["Tamil Nadu Geography"])


@router.get("/tamil-nadu-boundary", response_model=Dict[str, Any])
def get_tamil_nadu_boundary(
    current_user: User = Depends(get_current_active_user),
):
    """Return Tamil Nadu boundary polygon, exterior state mask, and 38 district GeoJSON features."""
    return geography_service.get_tamil_nadu_geojson()


@router.get("/validate-point", response_model=Dict[str, Any])
def validate_point_in_tamil_nadu(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    current_user: User = Depends(get_current_active_user),
):
    """Validate whether a geographic point falls inside the Tamil Nadu boundary polygon."""
    inside = geography_service.point_in_tamil_nadu(lat, lng)
    district = (
        geography_service.resolve_tamil_nadu_district(lat=lat, lng=lng) if inside else None
    )
    return {
        "latitude": lat,
        "longitude": lng,
        "inside_tamil_nadu": inside,
        "nearest_district": district,
    }
