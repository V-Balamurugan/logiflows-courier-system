"""Service layer for Tamil Nadu logistics companies: cleaning, verification, spatial queries, road matrix routing, and simulation."""
from collections import Counter
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import uuid

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.models.enums import VehicleStatus, VehicleType
from app.models.logistics_company import LogisticsCompany
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.logistics_company import (
    AllocatedVehiclePreview,
    CategoryCountItem,
    CityClusterGroup,
    CityCountItem,
    CompanyRouteResponse,
    CompanyRouteStop,
    CompanyVerifyLocationRequest,
    CostBreakdown,
    ImportDatasetResponse,
    LogisticsCompanyOut,
    MultiStopComparison,
    NearestCompaniesResponse,
    NearestCompanyItem,
    PaginatedCompaniesResponse,
    SimulateDispatchResponse,
    SimulatedCheckpoint,
    TamilNaduStatsResponse,
)
from app.services import geography_service
from app.services.geocoding_service import GeocodingService, normalize_address
from app.services.routing.base import STOP_SERVICE_MINUTES, VEHICLE_SPEED_KMH, Waypoint
from app.services.routing.engine import RoutingEngine
from app.services.routing.graph_solvers import estimate_fuel_and_cost_savings
from app.services.routing.local import haversine_km
from app.services.routing.osrm import OSRMAdapter

DEFAULT_TN_CSV_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "Tamil_Nadu_Logistics_GPS_Demo.csv"
)

TN_BOUNDS = {
    "min_lat": 8.0,
    "max_lat": 13.65,
    "min_lng": 76.15,
    "max_lng": 80.45,
    "center_lat": 11.1271,
    "center_lng": 78.6569,
}

FALLBACK_GPS_METHOD = "fallback_demo_hub_not_address_matched"

TRANSPORT_TARIFF_INR: Dict[VehicleType, Dict[str, float]] = {
    VehicleType.BIKE: {
        "base": 80.0,
        "per_km": 12.0,
        "toll_per_100km": 0.0,
        "fuel_surcharge_pct": 0.05,
    },
    VehicleType.MOTORCYCLE: {
        "base": 80.0,
        "per_km": 12.0,
        "toll_per_100km": 0.0,
        "fuel_surcharge_pct": 0.05,
    },
    VehicleType.SCOOTER: {
        "base": 70.0,
        "per_km": 11.0,
        "toll_per_100km": 0.0,
        "fuel_surcharge_pct": 0.04,
    },
    VehicleType.THREE_WHEELER: {
        "base": 150.0,
        "per_km": 17.0,
        "toll_per_100km": 50.0,
        "fuel_surcharge_pct": 0.06,
    },
    VehicleType.VAN: {
        "base": 250.0,
        "per_km": 24.0,
        "toll_per_100km": 140.0,
        "fuel_surcharge_pct": 0.08,
    },
    VehicleType.LIGHT_COMMERCIAL: {
        "base": 330.0,
        "per_km": 28.0,
        "toll_per_100km": 175.0,
        "fuel_surcharge_pct": 0.09,
    },
    VehicleType.MINI_TRUCK: {
        "base": 420.0,
        "per_km": 32.0,
        "toll_per_100km": 210.0,
        "fuel_surcharge_pct": 0.10,
    },
    VehicleType.MEDIUM_TRUCK: {
        "base": 540.0,
        "per_km": 37.0,
        "toll_per_100km": 270.0,
        "fuel_surcharge_pct": 0.11,
    },
    VehicleType.TRUCK: {
        "base": 650.0,
        "per_km": 42.0,
        "toll_per_100km": 320.0,
        "fuel_surcharge_pct": 0.12,
    },
    VehicleType.HEAVY_TRUCK: {
        "base": 820.0,
        "per_km": 49.0,
        "toll_per_100km": 390.0,
        "fuel_surcharge_pct": 0.13,
    },
    VehicleType.CONTAINER_TRUCK: {
        "base": 1050.0,
        "per_km": 58.0,
        "toll_per_100km": 450.0,
        "fuel_surcharge_pct": 0.14,
    },
}


def _parse_bool(val: Any) -> bool:
    return str(val).strip().lower() in {"true", "1", "yes"}


def _parse_float(val: Any, default: float = 0.0) -> float:
    try:
        parsed = float(val)
        return parsed if math.isfinite(parsed) else default
    except (TypeError, ValueError):
        return default


def validate_tamil_nadu_point(
    lat: float,
    lng: float,
    state: Optional[str] = None,
    label: str = "Location",
) -> None:
    """Enforce Tamil Nadu geographic polygon and optional state string checks."""
    if state is not None and state.strip().lower() != "tamil nadu":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{label} state '{state}' is outside supported Tamil Nadu coverage.",
        )
    if not geography_service.point_in_tamil_nadu(lat, lng):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"{label} coordinates ({lat:.4f}, {lng:.4f}) lie outside the "
                "Tamil Nadu administrative boundary."
            ),
        )


def calculate_transport_cost(distance_km: float, vehicle_type: VehicleType) -> CostBreakdown:
    """Calculate itemized INR transportation cost based on road distance and vehicle class."""
    tariff = TRANSPORT_TARIFF_INR[vehicle_type]
    base_inr = tariff["base"]
    per_km = tariff["per_km"]
    distance_charge = round(distance_km * per_km, 2)
    estimated_toll = round(
        (distance_km / 100.0) * tariff["toll_per_100km"] if distance_km > 35.0 else 0.0,
        2,
    )
    fuel_surcharge = round((base_inr + distance_charge) * tariff["fuel_surcharge_pct"], 2)
    total = round(base_inr + distance_charge + estimated_toll + fuel_surcharge, 2)
    return CostBreakdown(
        vehicle_type=vehicle_type,
        base_dispatch_inr=base_inr,
        distance_charge_inr=distance_charge,
        per_km_rate_inr=per_km,
        estimated_toll_inr=estimated_toll,
        fuel_surcharge_inr=fuel_surcharge,
        total_cost_inr=total,
    )


def _parse_issues(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return [str(x) for x in val] if isinstance(val, list) else []
    except Exception:
        return []


def _to_out(company: LogisticsCompany) -> LogisticsCompanyOut:
    return LogisticsCompanyOut(
        id=company.id,
        cin=company.cin,
        company_name=company.company_name,
        service_category=company.service_category,
        cin_activity_code=company.cin_activity_code,
        registration_date=company.registration_date,
        registered_address=company.registered_address,
        normalized_address=company.normalized_address,
        pincode=company.pincode,
        is_valid_pincode=bool(company.is_valid_pincode),
        state=company.state,
        district=company.district,
        status=company.status,
        roc=company.roc,
        authorized_capital_inr=company.authorized_capital_inr,
        paidup_capital_inr=company.paidup_capital_inr,
        data_source=company.data_source,
        classification_method=company.classification_method,
        location_verification=company.location_verification,
        demo_city=company.demo_city,
        latitude=company.latitude,
        longitude=company.longitude,
        resolved_latitude=company.resolved_latitude,
        resolved_longitude=company.resolved_longitude,
        effective_latitude=company.effective_latitude,
        effective_longitude=company.effective_longitude,
        operational_label=company.operational_label,
        coordinate_source=company.coordinate_source or "DEMO_DATASET",
        verification_status=company.verification_status or "APPROXIMATE",
        geocoding_confidence=float(company.geocoding_confidence or 0.4),
        last_verified_at=company.last_verified_at,
        duplicate_coord_group_size=int(company.duplicate_coord_group_size or 1),
        validation_issues=_parse_issues(company.validation_issues),
        gps_accuracy=company.gps_accuracy,
        gps_is_synthetic=company.gps_is_synthetic,
        gps_method=company.gps_method,
        is_demo=company.is_demo,
        is_fallback_location=company.is_fallback_location,
        gps_label=company.gps_label,
    )


def _compute_validation_metadata(
    address: str,
    pincode: str,
    city: str,
    lat: float,
    lng: float,
    gps_is_synthetic: bool,
    is_fallback: bool,
    coord_group_size: int,
) -> Dict[str, Any]:
    """Run Steps 1–4 cleaning checks: PIN validation, address normalization, district mapping, issues."""
    valid_pin = geography_service.is_valid_tn_pincode(pincode)
    district = geography_service.resolve_tamil_nadu_district(
        city=city, address=address, lat=lat, lng=lng
    )
    norm_addr = normalize_address(address, city=city, state="Tamil Nadu", pincode=pincode if valid_pin else "")
    issues: List[str] = []
    if not valid_pin:
        issues.append("INVALID_OR_MISSING_PINCODE")
    if gps_is_synthetic:
        issues.append("SYNTHETIC_DEMO_COORDINATES")
    if is_fallback:
        issues.append("FALLBACK_HUB_NOT_ADDRESS_MATCHED")
    if coord_group_size > 1:
        issues.append(f"SHARED_REGIONAL_CENTROID_GROUP_{coord_group_size}")

    ver_status = "UNVERIFIED" if is_fallback else "APPROXIMATE"
    confidence = 0.15 if is_fallback else (0.50 if valid_pin else 0.30)

    return {
        "normalized_address": norm_addr,
        "is_valid_pincode": valid_pin,
        "district": district,
        "duplicate_coord_group_size": coord_group_size,
        "validation_issues": json.dumps(issues),
        "coordinate_source": "DEMO_DATASET",
        "verification_status": ver_status,
        "geocoding_confidence": confidence,
    }


def import_tamil_nadu_companies(
    db: Session, csv_path: Optional[str] = None, dry_run: bool = False
) -> ImportDatasetResponse:
    """Idempotently import, clean, validate, and enrich all Tamil Nadu logistics company rows."""
    target = Path(csv_path) if csv_path else DEFAULT_TN_CSV_PATH
    if not target.exists():
        raise FileNotFoundError(f"Tamil Nadu logistics dataset CSV not found at {target}")

    with open(target, mode="r", encoding="utf-8-sig", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))

    # Count shared regional centroids across valid rows
    coord_counter: Counter = Counter()
    for row in raw_rows:
        cin = " ".join((row.get("cin") or "").strip().split())
        if not cin:
            continue
        lat = _parse_float(row.get("latitude"))
        lng = _parse_float(row.get("longitude"))
        coord_counter[(round(lat, 6), round(lng, 6))] += 1

    existing_by_cin: Dict[str, LogisticsCompany] = {
        c.cin: c for c in db.query(LogisticsCompany).all()
    }

    inserted = 0
    updated = 0
    skipped_duplicates = 0
    outside_tn_count = 0
    total_rows = 0
    invalid_pin_count = 0
    seen_cins = set()
    new_objects: List[LogisticsCompany] = []
    errors: List[str] = []

    for row_idx, row in enumerate(raw_rows, start=2):
        total_rows += 1
        cin = " ".join((row.get("cin") or "").strip().split())
        company_name = " ".join((row.get("company_name") or "").strip().split())
        if not cin or not company_name:
            errors.append(f"Row {row_idx}: Missing CIN or company name")
            continue
        if cin in seen_cins:
            skipped_duplicates += 1
            errors.append(f"Row {row_idx}: Duplicate CIN {cin}")
            continue
        seen_cins.add(cin)

        lat = _parse_float(row.get("latitude"))
        lng = _parse_float(row.get("longitude"))
        state = " ".join((row.get("state") or "Tamil Nadu").strip().split())
        try:
            validate_tamil_nadu_point(lat, lng, state=state, label=f"Company {cin}")
        except HTTPException as exc:
            outside_tn_count += 1
            if not dry_run:
                raise
            errors.append(f"Row {row_idx} ({cin}): {exc.detail}")
            continue

        address = " ".join((row.get("registered_address") or "").strip().split())
        pincode = (row.get("pincode") or "").strip()
        demo_city = " ".join((row.get("demo_city") or "").strip().split())
        gps_method = (row.get("gps_method") or "").strip()
        gps_is_synthetic = _parse_bool(row.get("gps_is_synthetic", "true"))
        is_fallback = gps_method == FALLBACK_GPS_METHOD
        group_size = coord_counter[(round(lat, 6), round(lng, 6))]

        meta = _compute_validation_metadata(
            address=address,
            pincode=pincode,
            city=demo_city,
            lat=lat,
            lng=lng,
            gps_is_synthetic=gps_is_synthetic,
            is_fallback=is_fallback,
            coord_group_size=group_size,
        )
        if not meta["is_valid_pincode"]:
            invalid_pin_count += 1

        fields = {
            "cin": cin,
            "company_name": company_name,
            "service_category": (row.get("service_category_inferred") or "Logistics").strip(),
            "cin_activity_code": (row.get("cin_activity_code") or "").strip(),
            "registration_date": (row.get("registration_date") or "").strip(),
            "registered_address": address,
            "pincode": pincode,
            "state": state,
            "status": (row.get("status") or "Active").strip(),
            "roc": (row.get("roc") or "").strip(),
            "authorized_capital_inr": _parse_float(row.get("authorized_capital_inr")),
            "paidup_capital_inr": _parse_float(row.get("paidup_capital_inr")),
            "data_source": (row.get("data_source") or "uploaded_company_master").strip(),
            "classification_method": (row.get("classification_method") or "").strip(),
            "location_verification": (row.get("location_verification") or "not_geocoded").strip(),
            "demo_city": demo_city,
            "latitude": lat,
            "longitude": lng,
            "gps_accuracy": (row.get("gps_accuracy") or "regional_demo_only").strip(),
            "gps_is_synthetic": gps_is_synthetic,
            "gps_method": gps_method,
            "is_demo": _parse_bool(row.get("is_demo", "true")),
            "is_fallback_location": is_fallback,
            **meta,
        }

        existing = existing_by_cin.get(cin)
        if existing is not None:
            if not dry_run:
                # Preserve any manual operational pin already verified by an authorized user
                preserve_verified = existing.verification_status == "VERIFIED" and existing.resolved_latitude is not None
                for key, val in fields.items():
                    if preserve_verified and key in {"coordinate_source", "verification_status", "geocoding_confidence"}:
                        continue
                    setattr(existing, key, val)
            updated += 1
        else:
            if not dry_run:
                obj = LogisticsCompany(**fields)
                new_objects.append(obj)
                existing_by_cin[cin] = obj
            inserted += 1

    if not dry_run:
        if new_objects:
            db.add_all(new_objects)
        db.commit()

    total_in_db = int(db.query(func.count(LogisticsCompany.id)).scalar() or 0)
    return ImportDatasetResponse(
        csv_path=str(target),
        dry_run=dry_run,
        total_rows_read=total_rows,
        inserted=inserted,
        updated=updated,
        skipped_duplicates=skipped_duplicates,
        outside_tn_count=outside_tn_count,
        total_in_database=total_in_db,
        invalid_pincode_count=invalid_pin_count,
        duplicate_coord_hubs=sum(1 for cnt in coord_counter.values() if cnt > 1),
        errors=errors[:50],
    )


def enrich_existing_companies_metadata(db: Session) -> int:
    """Populate cleaning/district/PIN/duplicate metadata on rows loaded prior to schema upgrade."""
    all_rows = db.query(LogisticsCompany).all()
    if not all_rows:
        return 0
    coord_counter: Counter = Counter(
        (round(float(c.latitude), 6), round(float(c.longitude), 6)) for c in all_rows
    )
    updated = 0
    for c in all_rows:
        if c.district and c.normalized_address and c.validation_issues:
            continue
        group_size = coord_counter[(round(float(c.latitude), 6), round(float(c.longitude), 6))]
        meta = _compute_validation_metadata(
            address=c.registered_address,
            pincode=c.pincode,
            city=c.demo_city,
            lat=c.latitude,
            lng=c.longitude,
            gps_is_synthetic=c.gps_is_synthetic,
            is_fallback=c.is_fallback_location,
            coord_group_size=group_size,
        )
        c.normalized_address = meta["normalized_address"]
        c.is_valid_pincode = meta["is_valid_pincode"]
        c.district = meta["district"]
        c.duplicate_coord_group_size = meta["duplicate_coord_group_size"]
        c.validation_issues = meta["validation_issues"]
        if c.verification_status not in {"VERIFIED", "FAILED"}:
            c.verification_status = meta["verification_status"]
            c.geocoding_confidence = meta["geocoding_confidence"]
        updated += 1
    if updated:
        db.commit()
    return updated


def get_stats(db: Session) -> TamilNaduStatsResponse:
    """Compute live dataset statistics dynamically from database without hardcoded counts."""
    enrich_existing_companies_metadata(db)

    total = int(db.query(func.count(LogisticsCompany.id)).scalar() or 0)
    active = int(
        db.query(func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.status == "Active")
        .scalar()
        or 0
    )
    fallback_count = int(
        db.query(func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.is_fallback_location.is_(True))
        .scalar()
        or 0
    )
    verified_gps_count = int(
        db.query(func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.verification_status == "VERIFIED")
        .scalar()
        or 0
    )
    approximate_count = int(
        db.query(func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.verification_status == "APPROXIMATE")
        .scalar()
        or 0
    )
    unverified_count = int(
        db.query(func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.verification_status == "UNVERIFIED")
        .scalar()
        or 0
    )
    failed_count = int(
        db.query(func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.verification_status == "FAILED")
        .scalar()
        or 0
    )
    invalid_pin_count = int(
        db.query(func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.is_valid_pincode.is_(False))
        .scalar()
        or 0
    )
    demo_gps_count = max(0, total - verified_gps_count)
    address_matched_count = max(0, total - fallback_count)

    hubs = (
        db.query(LogisticsCompany.latitude, LogisticsCompany.longitude)
        .distinct()
        .count()
    )

    city_rows = (
        db.query(
            LogisticsCompany.demo_city,
            func.count(LogisticsCompany.id).label("cnt"),
        )
        .group_by(LogisticsCompany.demo_city)
        .order_by(func.count(LogisticsCompany.id).desc(), LogisticsCompany.demo_city.asc())
        .all()
    )
    fallback_city_rows = (
        db.query(LogisticsCompany.demo_city, func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.is_fallback_location.is_(True))
        .group_by(LogisticsCompany.demo_city)
        .all()
    )
    verified_city_rows = (
        db.query(LogisticsCompany.demo_city, func.count(LogisticsCompany.id))
        .filter(LogisticsCompany.verification_status == "VERIFIED")
        .group_by(LogisticsCompany.demo_city)
        .all()
    )
    fallback_by_city = {r[0]: int(r[1]) for r in fallback_city_rows}
    verified_by_city = {r[0]: int(r[1]) for r in verified_city_rows}

    cities = [
        CityCountItem(
            city=r[0],
            count=int(r[1]),
            fallback_count=fallback_by_city.get(r[0], 0),
            verified_count=verified_by_city.get(r[0], 0),
        )
        for r in city_rows
    ]

    cat_rows = (
        db.query(
            LogisticsCompany.service_category,
            func.count(LogisticsCompany.id).label("cnt"),
        )
        .group_by(LogisticsCompany.service_category)
        .order_by(func.count(LogisticsCompany.id).desc(), LogisticsCompany.service_category.asc())
        .all()
    )
    categories = [CategoryCountItem(category=r[0], count=int(r[1])) for r in cat_rows]

    return TamilNaduStatsResponse(
        total_companies=total,
        active_companies=active,
        demo_gps_count=demo_gps_count,
        verified_gps_count=verified_gps_count,
        approximate_count=approximate_count,
        unverified_count=unverified_count,
        failed_verification_count=failed_count,
        invalid_pincode_count=invalid_pin_count,
        fallback_location_count=fallback_count,
        address_matched_count=address_matched_count,
        unique_coordinate_hubs=int(hubs),
        cities_count=len(cities),
        bounds=dict(TN_BOUNDS),
        cities=cities,
        categories=categories,
    )


def _apply_company_filters(
    query,
    q: Optional[str] = None,
    city: Optional[str] = None,
    district: Optional[str] = None,
    service_category: Optional[str] = None,
    verification_status: Optional[str] = None,
    exclude_fallback: bool = False,
    min_lat: Optional[float] = None,
    max_lat: Optional[float] = None,
    min_lng: Optional[float] = None,
    max_lng: Optional[float] = None,
):
    query = query.filter(LogisticsCompany.state == "Tamil Nadu")
    if city:
        query = query.filter(LogisticsCompany.demo_city == city.strip())
    if district:
        query = query.filter(LogisticsCompany.district == district.strip())
    if service_category:
        query = query.filter(LogisticsCompany.service_category == service_category.strip())
    if verification_status:
        query = query.filter(LogisticsCompany.verification_status == verification_status.strip().upper())
    if exclude_fallback:
        query = query.filter(LogisticsCompany.is_fallback_location.is_(False))
    if min_lat is not None and max_lat is not None and min_lng is not None and max_lng is not None:
        eff_lat = func.coalesce(LogisticsCompany.resolved_latitude, LogisticsCompany.latitude)
        eff_lng = func.coalesce(LogisticsCompany.resolved_longitude, LogisticsCompany.longitude)
        query = query.filter(
            eff_lat >= min_lat,
            eff_lat <= max_lat,
            eff_lng >= min_lng,
            eff_lng <= max_lng,
        )
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                LogisticsCompany.company_name.ilike(pattern),
                LogisticsCompany.cin.ilike(pattern),
                LogisticsCompany.registered_address.ilike(pattern),
                LogisticsCompany.pincode.ilike(pattern),
                LogisticsCompany.demo_city.ilike(pattern),
                LogisticsCompany.district.ilike(pattern),
                LogisticsCompany.service_category.ilike(pattern),
            )
        )
    return query


def list_companies(
    db: Session,
    q: Optional[str] = None,
    city: Optional[str] = None,
    district: Optional[str] = None,
    service_category: Optional[str] = None,
    verification_status: Optional[str] = None,
    exclude_fallback: bool = False,
    page: int = 1,
    page_size: int = 50,
) -> PaginatedCompaniesResponse:
    """List server-side paginated Tamil Nadu companies with full multi-field search."""
    enrich_existing_companies_metadata(db)
    base_q = _apply_company_filters(
        db.query(LogisticsCompany),
        q=q,
        city=city,
        district=district,
        service_category=service_category,
        verification_status=verification_status,
        exclude_fallback=exclude_fallback,
    )
    total = int(base_q.count())
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size
    courier_first = case((LogisticsCompany.service_category == "Courier", 0), else_=1)
    rows = (
        base_q.order_by(courier_first, LogisticsCompany.company_name.asc(), LogisticsCompany.id.asc())
        .offset(offset)
        .limit(page_size)
        .all()
    )
    return PaginatedCompaniesResponse(
        items=[_to_out(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_company_by_cin(db: Session, cin: str) -> LogisticsCompanyOut:
    """Retrieve a single Tamil Nadu logistics company by stable CIN identifier."""
    enrich_existing_companies_metadata(db)
    comp = db.query(LogisticsCompany).filter(LogisticsCompany.cin == cin.strip().upper()).first()
    if not comp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Company with CIN '{cin}' not found.",
        )
    return _to_out(comp)


def verify_company_location(
    db: Session,
    cin: str,
    req: CompanyVerifyLocationRequest,
    current_user: User,
) -> LogisticsCompanyOut:
    """Persist verified operational GPS pin for a company while preserving original source coordinates."""
    comp = db.query(LogisticsCompany).filter(LogisticsCompany.cin == cin.strip().upper()).first()
    if not comp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Company with CIN '{cin}' not found.",
        )
    validate_tamil_nadu_point(
        req.latitude,
        req.longitude,
        state="Tamil Nadu",
        label=f"Verified operational location for {comp.company_name}",
    )

    comp.resolved_latitude = round(req.latitude, 6)
    comp.resolved_longitude = round(req.longitude, 6)
    if req.operational_label is not None:
        comp.operational_label = req.operational_label.strip() or None
    comp.coordinate_source = req.coordinate_source.strip().upper()
    comp.verification_status = req.verification_status.strip().upper()
    comp.geocoding_confidence = float(req.confidence)
    comp.last_verified_at = datetime.now(timezone.utc)
    comp.verified_by_id = current_user.id
    comp.district = geography_service.resolve_tamil_nadu_district(
        lat=req.latitude, lng=req.longitude, city=comp.demo_city, address=comp.registered_address
    )
    db.commit()
    db.refresh(comp)
    return _to_out(comp)


def geocode_single_company(
    db: Session,
    cin: str,
    current_user: User,
    geocoding_service: Optional[GeocodingService] = None,
) -> LogisticsCompanyOut:
    """Single-record rate-limited geocoding check respecting provider limits without auto-marking VERIFIED."""
    comp = db.query(LogisticsCompany).filter(LogisticsCompany.cin == cin.strip().upper()).first()
    if not comp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Company with CIN '{cin}' not found.",
        )
    service = geocoding_service or GeocodingService()
    norm = comp.normalized_address or normalize_address(
        comp.registered_address,
        city=comp.demo_city,
        state=comp.state,
        pincode=comp.pincode if comp.is_valid_pincode else "",
    )
    res = service.geocode_address(norm)
    if not res or not geography_service.point_in_tamil_nadu(res.latitude, res.longitude):
        comp.verification_status = "FAILED"
        comp.last_verified_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(comp)
        return _to_out(comp)

    # Geocoded candidate stored separately; stays APPROXIMATE until human/field confirmation
    comp.resolved_latitude = round(res.latitude, 6)
    comp.resolved_longitude = round(res.longitude, 6)
    comp.coordinate_source = f"GEOCODER_{res.provider_name.upper()}"
    comp.verification_status = "APPROXIMATE"
    comp.geocoding_confidence = min(0.85, float(res.confidence))
    comp.last_verified_at = datetime.now(timezone.utc)
    comp.verified_by_id = current_user.id
    db.commit()
    db.refresh(comp)
    return _to_out(comp)


def list_city_clusters(
    db: Session,
    q: Optional[str] = None,
    city: Optional[str] = None,
    service_category: Optional[str] = None,
    exclude_fallback: bool = False,
) -> List[CityClusterGroup]:
    """Group overlapping regional coordinates into honest count clusters without fake jitter."""
    rows = _apply_company_filters(
        db.query(LogisticsCompany),
        q=q,
        city=city,
        service_category=service_category,
        exclude_fallback=exclude_fallback,
    ).all()

    groups: Dict[Tuple[float, float, str], List[LogisticsCompany]] = {}
    for comp in rows:
        key = (round(comp.effective_latitude, 5), round(comp.effective_longitude, 5), comp.demo_city)
        groups.setdefault(key, []).append(comp)

    result: List[CityClusterGroup] = []
    for (lat, lng, city_name), items in groups.items():
        first = items[0]
        result.append(
            CityClusterGroup(
                city=city_name,
                district=first.district,
                latitude=lat,
                longitude=lng,
                company_count=len(items),
                verified_count=sum(1 for c in items if c.verification_status == "VERIFIED"),
                approximate_count=sum(1 for c in items if c.verification_status == "APPROXIMATE"),
                unverified_count=sum(
                    1 for c in items if c.verification_status in {"UNVERIFIED", "FAILED"}
                ),
                sample_company_name=first.company_name,
                sample_cin=first.cin,
            )
        )
    result.sort(key=lambda g: g.company_count, reverse=True)
    return result


def list_map_points(
    db: Session,
    q: Optional[str] = None,
    city: Optional[str] = None,
    district: Optional[str] = None,
    service_category: Optional[str] = None,
    exclude_fallback: bool = False,
    min_lat: Optional[float] = None,
    max_lat: Optional[float] = None,
    min_lng: Optional[float] = None,
    max_lng: Optional[float] = None,
    limit: int = 500,
) -> List[LogisticsCompanyOut]:
    """Return bounded viewport-filtered Tamil Nadu companies for Leaflet marker rendering."""
    enrich_existing_companies_metadata(db)
    rows = (
        _apply_company_filters(
            db.query(LogisticsCompany),
            q=q,
            city=city,
            district=district,
            service_category=service_category,
            exclude_fallback=exclude_fallback,
            min_lat=min_lat,
            max_lat=max_lat,
            min_lng=min_lng,
            max_lng=max_lng,
        )
        .order_by(LogisticsCompany.id.asc())
        .limit(limit)
        .all()
    )
    return [_to_out(c) for c in rows]


def find_nearest_companies(
    db: Session,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    company_id: Optional[int] = None,
    limit: int = 10,
    max_distance_km: Optional[float] = None,
    service_category: Optional[str] = None,
    exclude_fallback: bool = True,
    include_self: bool = False,
) -> NearestCompaniesResponse:
    """Find nearest Tamil Nadu logistics companies sorted by Haversine geodesic distance."""
    if company_id is not None:
        anchor = db.query(LogisticsCompany).filter(LogisticsCompany.id == company_id).first()
        if not anchor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company #{company_id} not found",
            )
        validate_tamil_nadu_point(
            anchor.effective_latitude,
            anchor.effective_longitude,
            state=anchor.state,
            label=anchor.company_name,
        )
        origin_lat, origin_lng = anchor.effective_latitude, anchor.effective_longitude
    elif lat is not None and lng is not None:
        validate_tamil_nadu_point(lat, lng, label="Search point")
        origin_lat, origin_lng = lat, lng
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide either company_id or both lat and lng within Tamil Nadu.",
        )

    cand_q = _apply_company_filters(
        db.query(LogisticsCompany),
        service_category=service_category,
        exclude_fallback=exclude_fallback,
    )
    if company_id is not None and not include_self:
        cand_q = cand_q.filter(LogisticsCompany.id != company_id)

    candidates = cand_q.all()
    scored: List[Tuple[float, LogisticsCompany]] = []
    for cand in candidates:
        dist_km = haversine_km(
            origin_lat, origin_lng, cand.effective_latitude, cand.effective_longitude
        )
        if max_distance_km is not None and dist_km > max_distance_km:
            continue
        scored.append((dist_km, cand))

    scored.sort(key=lambda item: (item[0], item[1].company_name, item[1].id))
    top = scored[:limit]
    return NearestCompaniesResponse(
        origin_latitude=origin_lat,
        origin_longitude=origin_lng,
        origin_company_id=company_id,
        excluded_fallback=exclude_fallback,
        total_candidates_evaluated=len(candidates),
        results=[
            NearestCompanyItem(
                company=_to_out(comp),
                distance_km=round(dist, 3),
                estimated_road_km=round(dist * 1.30, 3),
            )
            for dist, comp in top
        ],
    )


def _fetch_and_validate_company(db: Session, company_id: int, role_label: str) -> LogisticsCompany:
    comp = db.query(LogisticsCompany).filter(LogisticsCompany.id == company_id).first()
    if not comp:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{role_label} company #{company_id} not found.",
        )
    validate_tamil_nadu_point(
        comp.effective_latitude,
        comp.effective_longitude,
        state=comp.state,
        label=f"{role_label} ({comp.company_name})",
    )
    return comp


def _interpolate_path(points: Sequence[Tuple[float, float]], steps_per_seg: int = 8) -> List[List[float]]:
    if not points:
        return []
    result: List[List[float]] = [[points[0][0], points[0][1]]]
    for i in range(len(points) - 1):
        lat1, lng1 = points[i]
        lat2, lng2 = points[i + 1]
        for s in range(1, steps_per_seg + 1):
            t = s / steps_per_seg
            result.append([round(lat1 + (lat2 - lat1) * t, 6), round(lng1 + (lng2 - lng1) * t, 6)])
    return result


def _matrix_cost(
    seq: Sequence[LogisticsCompany],
    cost_matrix: List[List[float]],
    id_to_idx: Dict[int, int],
) -> float:
    total = 0.0
    for i in range(len(seq) - 1):
        total += cost_matrix[id_to_idx[seq[i].id]][id_to_idx[seq[i + 1].id]]
    return total


def _solve_fixed_endpoints_two_opt(
    source: LogisticsCompany,
    intermediates: Sequence[LogisticsCompany],
    destination: LogisticsCompany,
    cost_matrix: List[List[float]],
    id_to_idx: Dict[int, int],
) -> List[LogisticsCompany]:
    """Nearest Neighbor + 2-opt on intermediate stops using an asymmetric matrix (fixed source/dest)."""
    if len(intermediates) <= 1:
        return [source, *intermediates, destination]

    remaining = list(intermediates)
    cur = source
    ordered: List[LogisticsCompany] = []
    while remaining:
        nxt = min(
            remaining,
            key=lambda c: cost_matrix[id_to_idx[cur.id]][id_to_idx[c.id]],
        )
        ordered.append(nxt)
        remaining.remove(nxt)
        cur = nxt

    best_mid = list(ordered)
    best_cost = _matrix_cost([source, *best_mid, destination], cost_matrix, id_to_idx)
    improved = True
    iters = 0
    while improved and iters < 100:
        improved = False
        iters += 1
        for i in range(len(best_mid) - 1):
            for j in range(i + 1, len(best_mid)):
                cand_mid = best_mid[:i] + list(reversed(best_mid[i : j + 1])) + best_mid[j + 1 :]
                cand_cost = _matrix_cost([source, *cand_mid, destination], cost_matrix, id_to_idx)
                if cand_cost + 1e-6 < best_cost:
                    best_mid = cand_mid
                    best_cost = cand_cost
                    improved = True
    return [source, *best_mid, destination]


def compute_company_route(
    db: Session,
    source_company_id: int,
    destination_company_id: int,
    waypoint_company_ids: Optional[List[int]] = None,
    vehicle_type: VehicleType = VehicleType.VAN,
    objective: str = "FASTEST",
    provider: str = "osrm",
    allow_fallback_simulation: bool = False,
    strict_tamil_nadu: bool = True,
    optimize_waypoints: bool = True,
    osrm_adapter: Optional[OSRMAdapter] = None,
) -> CompanyRouteResponse:
    """Compute road-network corridor, alternatives, turn-by-turn steps, savings comparison, and INR cost."""
    if source_company_id == destination_company_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Source and destination companies must be different.",
        )

    source = _fetch_and_validate_company(db, source_company_id, "Source")
    destination = _fetch_and_validate_company(db, destination_company_id, "Destination")

    seen_ids = {source_company_id, destination_company_id}
    waypoints_companies: List[LogisticsCompany] = []
    for wid in waypoint_company_ids or []:
        if wid in seen_ids:
            continue
        seen_ids.add(wid)
        waypoints_companies.append(_fetch_and_validate_company(db, wid, f"Waypoint #{wid}"))

    all_selected = [source, *waypoints_companies, destination]
    fallback_companies = [c for c in all_selected if c.is_fallback_location]
    uses_fallback = len(fallback_companies) > 0

    if uses_fallback and not allow_fallback_simulation:
        names = ", ".join(f"{c.company_name} ({c.cin})" for c in fallback_companies)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Selected company has unmatched fallback hub coordinates ({FALLBACK_GPS_METHOD}) "
                f"and is excluded from address-based routing unless explicitly enabled for simulation: {names}"
            ),
        )

    t0 = time.perf_counter()
    normalized_obj = (objective or "FASTEST").strip().upper()
    effective_osrm = osrm_adapter or OSRMAdapter(timeout_seconds=3.0, max_retries=0)

    original_seq = [source, *waypoints_companies, destination]
    stop_sequence = list(original_seq)
    comparison: Optional[MultiStopComparison] = None
    speed_mps = (VEHICLE_SPEED_KMH.get(vehicle_type, 38.0) * 1000.0) / 3600.0

    # Build asymmetric distance & duration matrices when optimizing multi-stop sequences
    if len(waypoints_companies) >= 1 and optimize_waypoints:
        pts = [(c.effective_latitude, c.effective_longitude) for c in original_seq]
        id_to_idx = {c.id: idx for idx, c in enumerate(original_seq)}
        table_res = effective_osrm.compute_distance_duration_matrix(pts) if provider == "osrm" else None
        if table_res is not None:
            dist_matrix, dur_matrix = table_res
            matrix_src = "OSRM_TABLE"
        else:
            n = len(original_seq)
            dist_matrix = [
                [
                    haversine_km(pts[i][0], pts[i][1], pts[j][0], pts[j][1]) * 1300.0
                    for j in range(n)
                ]
                for i in range(n)
            ]
            dur_matrix = [[d / max(1.0, speed_mps) for d in row] for row in dist_matrix]
            matrix_src = "LOCAL_ROAD_ESTIMATE"

        opt_matrix = dist_matrix if normalized_obj in {"SHORTEST", "SHORTEST_DISTANCE"} else dur_matrix
        stop_sequence = _solve_fixed_endpoints_two_opt(
            source, waypoints_companies, destination, opt_matrix, id_to_idx
        )
        orig_d_km = round(_matrix_cost(original_seq, dist_matrix, id_to_idx) / 1000.0, 2)
        opt_d_km = round(_matrix_cost(stop_sequence, dist_matrix, id_to_idx) / 1000.0, 2)
        orig_dur_min = round(_matrix_cost(original_seq, dur_matrix, id_to_idx) / 60.0, 1)
        opt_dur_min = round(_matrix_cost(stop_sequence, dur_matrix, id_to_idx) / 60.0, 1)
        dist_saved = round(max(0.0, orig_d_km - opt_d_km), 2)
        fuel_saved, cost_saved = estimate_fuel_and_cost_savings(dist_saved, vehicle_type)
        comparison = MultiStopComparison(
            original_stop_order=[c.id for c in original_seq],
            optimized_stop_order=[c.id for c in stop_sequence],
            original_distance_km=orig_d_km,
            optimized_distance_km=opt_d_km,
            distance_saved_km=dist_saved,
            original_duration_min=orig_dur_min,
            optimized_duration_min=opt_dur_min,
            time_saved_min=round(max(0.0, orig_dur_min - opt_dur_min), 1),
            fuel_saved_liters=fuel_saved,
            cost_saved_inr=cost_saved,
            optimization_runtime_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            matrix_source=matrix_src,
        )

    corridor_waypoints = [
        Waypoint(
            index=idx,
            latitude=comp.effective_latitude,
            longitude=comp.effective_longitude,
            label=comp.company_name,
            service_duration_min=0.0 if comp.id == destination.id else STOP_SERVICE_MINUTES,
        )
        for idx, comp in enumerate(stop_sequence[1:])
    ]

    route_req_obj = (
        "SHORTEST_DISTANCE"
        if normalized_obj in {"SHORTEST", "SHORTEST_DISTANCE"}
        else "MANUAL"
    )
    plan = RoutingEngine.compute_route(
        start=(source.effective_latitude, source.effective_longitude),
        waypoints=corridor_waypoints,
        vehicle_type=vehicle_type,
        objective=route_req_obj,
        provider=provider,
        return_to_hub=False,
        osrm_adapter=effective_osrm,
    )

    distance_km = round(plan.total_distance_m / 1000.0, 2)
    duration_min = round(plan.total_duration_s / 60.0, 1)
    if distance_km == 0.0 and len(stop_sequence) >= 2:
        duration_min = max(duration_min, 15.0)

    cost = calculate_transport_cost(distance_km, vehicle_type)
    distance_basis = plan.legs[0].distance_basis.value if plan.legs else "ROAD_ESTIMATE"
    is_straight_line_estimate = not (plan.geometry and len(plan.geometry) >= 2)
    geometry = (
        plan.geometry
        if not is_straight_line_estimate
        else _interpolate_path(
            [(c.effective_latitude, c.effective_longitude) for c in stop_sequence]
        )
    )

    tn_compliant, outside_pts = geography_service.validate_geometry_in_tamil_nadu(geometry)
    if strict_tamil_nadu and not is_straight_line_estimate and not tn_compliant:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Computed road route crosses outside Tamil Nadu administrative boundary "
                f"({len(outside_pts)} exterior points). Strict Tamil Nadu routing prevented clipping."
            ),
        )

    warnings: List[str] = []
    if any(c.verification_status != "VERIFIED" for c in stop_sequence):
        warnings.append(
            "One or more endpoints use approximate Demo GPS Location coordinates; confirm pin before final dispatch."
        )
    if uses_fallback:
        warnings.append(
            "Simulation Mode: one or more stops use unmatched fallback hub coordinates (fallback_demo_hub_not_address_matched)."
        )
    if plan.fallback_used and plan.fallback_reason:
        warnings.append(plan.fallback_reason)
    if (
        source.effective_latitude == destination.effective_latitude
        and source.effective_longitude == destination.effective_longitude
    ):
        warnings.append(
            "Source and destination companies share the same regional coordinate hub; verify street-level pins for exact road separation."
        )
    if comparison and comparison.distance_saved_km > 0:
        comparison.optimization_runtime_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    ordered_stops = [
        CompanyRouteStop(
            sequence=idx + 1,
            role="SOURCE" if idx == 0 else ("DESTINATION" if idx == len(stop_sequence) - 1 else "WAYPOINT"),
            company=_to_out(comp),
        )
        for idx, comp in enumerate(stop_sequence)
    ]

    return CompanyRouteResponse(
        source_company=_to_out(source),
        destination_company=_to_out(destination),
        ordered_stops=ordered_stops,
        distance_km=distance_km,
        estimated_travel_time_min=duration_min,
        cost_breakdown=cost,
        provider_used=plan.provider_used,
        distance_basis=distance_basis,
        objective_used=normalized_obj,
        fallback_used=plan.fallback_used,
        fallback_reason=plan.fallback_reason,
        uses_fallback_locations=uses_fallback,
        is_demo_coordinates=any(c.verification_status != "VERIFIED" for c in stop_sequence),
        tamil_nadu_compliant=tn_compliant,
        geometry=geometry,
        geometry_is_straight_line_estimate=is_straight_line_estimate,
        steps=plan.steps,
        alternatives=plan.alternatives,
        comparison=comparison,
        algorithm_notes=plan.algorithm_notes,
        warnings=warnings,
    )


def simulate_vehicle_dispatch(
    db: Session,
    source_company_id: int,
    destination_company_id: int,
    waypoint_company_ids: Optional[List[int]] = None,
    vehicle_type: VehicleType = VehicleType.VAN,
    cargo_weight_kg: float = 150.0,
    provider: str = "osrm",
    allow_fallback_simulation: bool = False,
    steps: int = 8,
    osrm_adapter: Optional[OSRMAdapter] = None,
) -> SimulateDispatchResponse:
    """Allocate a simulated vehicle candidate and produce non-live shipment tracking playback."""
    route = compute_company_route(
        db=db,
        source_company_id=source_company_id,
        destination_company_id=destination_company_id,
        waypoint_company_ids=waypoint_company_ids,
        vehicle_type=vehicle_type,
        provider=provider,
        allow_fallback_simulation=allow_fallback_simulation,
        osrm_adapter=osrm_adapter,
    )

    candidate = (
        db.query(Vehicle)
        .filter(
            Vehicle.is_active.is_(True),
            Vehicle.vehicle_type == vehicle_type,
            Vehicle.status == VehicleStatus.AVAILABLE,
            Vehicle.max_weight_kg >= cargo_weight_kg,
        )
        .order_by(Vehicle.max_weight_kg.asc())
        .first()
    )

    if candidate:
        cap = max(float(candidate.max_weight_kg), cargo_weight_kg)
        allocated = AllocatedVehiclePreview(
            vehicle_id=candidate.id,
            vehicle_number=candidate.vehicle_number,
            vehicle_type=candidate.vehicle_type,
            model=candidate.model or f"{candidate.vehicle_type.value} Fleet Unit",
            max_weight_kg=float(candidate.max_weight_kg),
            capacity_utilization_pct=round((cargo_weight_kg / cap) * 100.0, 1),
            allocation_source="FLEET_CANDIDATE_SIMULATION",
        )
    else:
        default_cap = {
            VehicleType.BIKE: 35.0,
            VehicleType.VAN: 800.0,
            VehicleType.TRUCK: 5000.0,
        }[vehicle_type]
        eff_cap = max(default_cap, cargo_weight_kg)
        allocated = AllocatedVehiclePreview(
            vehicle_id=None,
            vehicle_number=f"TN-SIM-{vehicle_type.value[:3]}-{source_company_id % 90 + 10}",
            vehicle_type=vehicle_type,
            model=f"Simulated {vehicle_type.value.title()} Carrier",
            max_weight_kg=eff_cap,
            capacity_utilization_pct=round((cargo_weight_kg / eff_cap) * 100.0, 1),
            allocation_source="SYNTHETIC_SIMULATION_UNIT",
        )

    geom = route.geometry or [
        [route.source_company.effective_latitude, route.source_company.effective_longitude],
        [route.destination_company.effective_latitude, route.destination_company.effective_longitude],
    ]

    checkpoints: List[SimulatedCheckpoint] = []
    for idx in range(steps):
        ratio = idx / max(1, steps - 1)
        geom_idx = min(len(geom) - 1, round(ratio * (len(geom) - 1)))
        lat, lng = geom[geom_idx][0], geom[geom_idx][1]
        if idx == 0:
            st = "SIMULATED_ALLOCATION"
            label = f"Allocated at {route.source_company.company_name} ({route.source_company.demo_city})"
        elif ratio < 0.35:
            st = "SIMULATED_DEPARTURE"
            label = f"Departed {route.source_company.demo_city} Demo Hub"
        elif ratio < 0.8:
            st = "SIMULATED_IN_TRANSIT"
            label = f"En route across Tamil Nadu corridor ({round(ratio * 100)}%)"
        elif idx < steps - 1:
            st = "SIMULATED_APPROACHING"
            label = f"Approaching {route.destination_company.demo_city} ({route.destination_company.company_name})"
        else:
            st = "SIMULATED_ARRIVAL"
            label = f"Reached {route.destination_company.company_name} ({route.destination_company.demo_city})"

        checkpoints.append(
            SimulatedCheckpoint(
                step_index=idx + 1,
                progress_pct=round(ratio * 100.0, 1),
                latitude=lat,
                longitude=lng,
                status=st,
                location_label=label,
                distance_covered_km=round(route.distance_km * ratio, 2),
                eta_remaining_min=round(route.estimated_travel_time_min * (1.0 - ratio), 1),
                is_live_gps=False,
            )
        )

    return SimulateDispatchResponse(
        simulation_id=f"TNSIM-{uuid.uuid4().hex[:8].upper()}",
        allocated_vehicle=allocated,
        route=route,
        checkpoints=checkpoints,
    )
