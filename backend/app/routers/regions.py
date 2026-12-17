"""Regional activation, serviceability check, and administrative expansion endpoints (/api/v1/regions/*)."""
from __future__ import annotations

from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import require_staff, require_super_admin
from app.models.user import User
from app.services.location_service import TamilNaduLocationService
from app.services.regional_service import (
    INACTIVE_REGION_MESSAGE_EN,
    INACTIVE_REGION_MESSAGE_TA,
    RegionalActivationService,
)

router = APIRouter(prefix="/regions", tags=["Regional Prototype & Serviceability"])


class RegionPolicyUpdateRequest(BaseModel):
    allow_inter_district_shipments: Optional[bool] = None
    enforcement_enabled: Optional[bool] = None
    deployment_profile: Optional[str] = None


class DistrictDeactivateRequest(BaseModel):
    mode: str = "strict"  # "strict" | "drain"


@router.get("/active", response_model=Dict[str, Any])
def get_active_region_summary(db: Session = Depends(get_db)):
    """Public/customer-safe summary of currently active districts, localities, and prototype profile."""
    overview = RegionalActivationService.get_regions_overview(db)
    localities = TamilNaduLocationService.list_prototype_localities("VIRUDHUNAGAR")
    return {
        "deployment_profile": overview["policy"]["deployment_profile"],
        "active_state": overview["policy"]["active_state"],
        "active_districts": overview["policy"]["active_districts"],
        "allow_inter_district_shipments": overview["policy"]["allow_inter_district_shipments"],
        "enforcement_enabled": overview["policy"]["enforcement_enabled"],
        "inactive_region_message_en": overview["policy"]["inactive_region_message_en"],
        "inactive_region_message_ta": overview["policy"]["inactive_region_message_ta"],
        "active_regions": overview["active_regions"],
        "supported_localities": localities,
        "operational_counts": overview["operational_counts"],
    }


@router.get("/check-serviceability", response_model=Dict[str, Any])
def check_serviceability(
    lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    lng: Optional[float] = Query(None, ge=-180.0, le=180.0),
    city: Optional[str] = Query(None),
    pincode: Optional[str] = Query(None),
    district: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Customer-facing serviceability check using point-in-polygon when coords supplied or verified locality lookup."""
    policy = RegionalActivationService.get_effective_policy(db)
    if lat is not None and lng is not None:
        return RegionalActivationService.validate_point_serviceable(db, lat, lng, role_label="Location")

    geo = TamilNaduLocationService.geocode(
        address=city or district or pincode or "",
        city=city or "",
        district=district or "",
        pincode=pincode or "",
        db=db,
    )
    g_lat, g_lng = geo.get("latitude"), geo.get("longitude")
    if g_lat is not None and g_lng is not None:
        res = RegionalActivationService.validate_point_serviceable(
            db, float(g_lat), float(g_lng), role_label=city or pincode or "Location"
        )
        res["resolved_locality"] = geo.get("locality")
        res["resolved_pincode"] = geo.get("pincode")
        res["latitude"] = g_lat
        res["longitude"] = g_lng
        return res

    return {
        "inside_tamil_nadu": False,
        "serviceable": False,
        "enforcement_enabled": policy["enforcement_enabled"],
        "district_code": None,
        "district_name": district,
        "message_en": INACTIVE_REGION_MESSAGE_EN,
        "message_ta": INACTIVE_REGION_MESSAGE_TA,
    }


@router.get("/overview", response_model=Dict[str, Any])
def get_regions_admin_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Staff/Admin overview showing active districts, provenance, and inactive future expansion districts."""
    return RegionalActivationService.get_regions_overview(db)


@router.post("/districts/{district_code}/activate", response_model=Dict[str, Any])
def activate_district_endpoint(
    district_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Activate a verified district for parcel operations (Super Admin only)."""
    return RegionalActivationService.activate_district(db, district_code, actor=current_user)


@router.post("/districts/{district_code}/deactivate", response_model=Dict[str, Any])
def deactivate_district_endpoint(
    district_code: str,
    payload: Optional[DistrictDeactivateRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Safely deactivate or drain a district after verifying in-flight shipments (Super Admin only)."""
    mode = payload.mode if payload else "strict"
    return RegionalActivationService.deactivate_district(db, district_code, actor=current_user, mode=mode)


@router.patch("/policy", response_model=Dict[str, Any])
def update_region_policy_endpoint(
    payload: RegionPolicyUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Update regional activation / inter-district shipment policy dynamically (Super Admin only)."""
    return RegionalActivationService.update_policy(
        db,
        actor=current_user,
        allow_inter_district_shipments=payload.allow_inter_district_shipments,
        enforcement_enabled=payload.enforcement_enabled,
        deployment_profile=payload.deployment_profile,
    )
