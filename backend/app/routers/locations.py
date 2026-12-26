"""Locations API for Tamil Nadu forward/reverse geocoding and district metadata."""
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import get_current_active_user
from app.models.user import User
from app.services.location_service import TamilNaduLocationService

router = APIRouter(prefix="/locations", tags=["Locations & Geocoding"])


class GeocodeRequest(BaseModel):
    address: str = Field(..., min_length=2, max_length=300)
    city: str = ""
    district: str = ""
    pincode: str = ""


class ReverseGeocodeRequest(BaseModel):
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)


@router.get("/districts", response_model=Dict[str, Any])
def list_tn_districts(
    current_user: User = Depends(get_current_active_user),
):
    """Return all 38 official Tamil Nadu districts with headquarters coordinates."""
    districts = TamilNaduLocationService.list_districts()
    return {"count": len(districts), "districts": districts}


@router.get("/localities", response_model=Dict[str, Any])
def list_district_localities(
    district: str = Query("VIRUDHUNAGAR"),
):
    """Return verified prototype localities for the requested district."""
    locs = TamilNaduLocationService.list_prototype_localities(district)
    return {"district": district.strip().upper(), "count": len(locs), "localities": locs}


@router.post("/geocode", response_model=Dict[str, Any])
def geocode_address(
    payload: GeocodeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Forward-geocode a Tamil Nadu street/locality/pincode to coordinates and confidence."""
    return TamilNaduLocationService.geocode(
        address=payload.address,
        city=payload.city,
        district=payload.district,
        pincode=payload.pincode,
        db=db,
    )


@router.get("/geocode", response_model=Dict[str, Any])
def geocode_address_query(
    address: str = Query(..., min_length=2),
    city: Optional[str] = Query(None),
    district: Optional[str] = Query(None),
    pincode: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """GET variant of forward geocoding for interactive UI lookups."""
    return TamilNaduLocationService.geocode(
        address=address,
        city=city or "",
        district=district or "",
        pincode=pincode or "",
        db=db,
    )


@router.post("/reverse-geocode", response_model=Dict[str, Any])
def reverse_geocode_pin(
    payload: ReverseGeocodeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Reverse-geocode coordinates inside Tamil Nadu to locality, district, and PIN."""
    return TamilNaduLocationService.reverse_geocode(payload.latitude, payload.longitude, db=db)


@router.get("/reverse-geocode", response_model=Dict[str, Any])
def reverse_geocode_pin_query(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lng: float = Query(..., ge=-180.0, le=180.0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """GET variant of reverse geocoding for draggable map pins."""
    return TamilNaduLocationService.reverse_geocode(lat, lng, db=db)
