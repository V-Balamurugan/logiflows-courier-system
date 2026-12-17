"""Regional geographical hierarchy, configuration precedence, district activation & strict serviceability service."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.branch import Branch
from app.models.enums import OperatingStatus, ParcelStatus, UserRole, VehicleStatus
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.region import (
    BranchServiceArea,
    GeoDistrict,
    GeoLocality,
    GeoState,
    OrganizationServiceRegion,
    RegionActivationPolicy,
    ServiceZone,
)
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.audit_service import record_audit_log
from app.services.geography_service import (
    _get_district_points,
    compute_geometry_bbox,
    count_geometry_vertices,
    get_tamil_nadu_geojson,
    load_verified_district_geojson,
    point_in_active_regions,
    point_in_district_boundary,
    point_in_tamil_nadu,
    resolve_tamil_nadu_district,
)

INACTIVE_REGION_MESSAGE_EN = (
    "LogiFlows currently provides courier services within Virudhunagar district. "
    "Additional districts will be introduced in future releases."
)
INACTIVE_REGION_MESSAGE_TA = (
    "LogiFlows தற்போது விருதுநகர் மாவட்டத்திற்குள் மட்டுமே கூரியர் சேவைகளை வழங்குகிறது. "
    "கூடுதல் மாவட்டங்கள் எதிர்கால வெளியீடுகளில் சேர்க்கப்படும்."
)

TERMINAL_PARCEL_STATUSES = {
    ParcelStatus.DELIVERED,
    ParcelStatus.CANCELLED,
    ParcelStatus.RETURN_TO_ORIGIN,
    ParcelStatus.RETURNED_TO_SENDER,
}

VIRUDHUNAGAR_ZONES: Tuple[Dict[str, Any], ...] = (
    {
        "code": "VNR-CENTRAL",
        "name": "Virudhunagar Central Hub & Industrial Corridor",
        "zone_type": "HUB_CORE",
        "center_lat": 9.58224,
        "center_lng": 77.95370,
        "radius_km": 18.0,
        "priority_tier": 1,
    },
    {
        "code": "VNR-WEST",
        "name": "Sivakasi-Rajapalayam-Srivilliputhur Manufacturing Belt",
        "zone_type": "URBAN_COMMERCIAL",
        "center_lat": 9.48000,
        "center_lng": 77.68000,
        "radius_km": 22.0,
        "priority_tier": 1,
    },
    {
        "code": "VNR-SOUTH",
        "name": "Sattur-Vembakottai NH44 Logistics Corridor",
        "zone_type": "SEMI_URBAN",
        "center_lat": 9.34500,
        "center_lng": 77.87000,
        "radius_km": 18.0,
        "priority_tier": 2,
    },
    {
        "code": "VNR-EAST",
        "name": "Aruppukkottai-Tiruchuli-Narikudi Rural & Highway Zone",
        "zone_type": "RURAL_CORRIDOR",
        "center_lat": 9.53500,
        "center_lng": 78.19000,
        "radius_km": 24.0,
        "priority_tier": 2,
    },
)

LOCALITIES_FILE = Path(__file__).resolve().parents[2] / "data" / "virudhunagar_localities.json"


def _load_virudhunagar_localities_file() -> List[Dict[str, Any]]:
    if not LOCALITIES_FILE.exists():
        return []
    return json.loads(LOCALITIES_FILE.read_text(encoding="utf-8"))


class RegionalActivationService:
    """
    Manages the scalable regional hierarchy (Country -> State -> District -> Zone -> Locality -> Facility),
    configuration precedence, district polygon enforcement, and future district activation lifecycle.
    """

    @staticmethod
    def ensure_master_geography(
        db: Session,
        activate_districts: Optional[Sequence[str]] = None,
        include_inactive_tn: bool = True,
    ) -> Dict[str, Any]:
        """Idempotently populate TN GeoState, GeoDistrict boundaries, ServiceZones, and verified localities."""
        now = datetime.now(timezone.utc)
        target_active = {
            c.strip().upper()
            for c in (activate_districts if activate_districts is not None else settings.active_district_list)
            if c and c.strip()
        }

        tn_geo = get_tamil_nadu_geojson()
        tn_props = tn_geo.get("properties") or {}
        tn_bounds = tn_props.get("bounds") or {}
        state = db.query(GeoState).filter(GeoState.code == "TN").first()
        if not state:
            state = GeoState(
                code="TN",
                name="Tamil Nadu",
                country_code="IN",
                country_name="India",
                is_active=True,
                bbox_min_lat=tn_bounds.get("min_lat", 8.07),
                bbox_max_lat=tn_bounds.get("max_lat", 13.56),
                bbox_min_lng=tn_bounds.get("min_lng", 76.22),
                bbox_max_lng=tn_bounds.get("max_lng", 80.35),
                data_source=tn_props.get("source", "OpenStreetMap Overpass / Survey of India"),
                license_info="Open Database License (ODbL)",
                created_at=now,
                updated_at=now,
            )
            db.add(state)
            db.flush()

        district_centroids = _get_district_points()
        if not district_centroids:
            district_centroids = [("Virudhunagar", 9.58224, 77.9537), ("Madurai", 9.9252, 78.1198)]

        districts_by_code: Dict[str, GeoDistrict] = {}
        for dname, dlat, dlng in district_centroids:
            code = dname.strip().upper().replace(" ", "_")
            if not include_inactive_tn and code not in target_active and code not in {"VIRUDHUNAGAR", "MADURAI"}:
                continue
            existing = db.query(GeoDistrict).filter(GeoDistrict.code == code).first()
            raw_poly = load_verified_district_geojson(code)
            bbox = compute_geometry_bbox(raw_poly) if raw_poly else None
            vcount = count_geometry_vertices(raw_poly) if raw_poly else 0
            poly_props = (raw_poly or {}).get("properties") or {}
            geom_type = ((raw_poly or {}).get("geometry") or {}).get("type", "Polygon") if raw_poly else "Point"
            is_op = code in target_active
            status_str = "ACTIVE" if is_op else "INACTIVE"
            if not existing:
                row = GeoDistrict(
                    state_id=state.id,
                    code=code,
                    name=dname,
                    headquarters_city=dname,
                    center_lat=float(dlat),
                    center_lng=float(dlng),
                    bbox_min_lat=bbox[0] if bbox else None,
                    bbox_max_lat=bbox[1] if bbox else None,
                    bbox_min_lng=bbox[2] if bbox else None,
                    bbox_max_lng=bbox[3] if bbox else None,
                    geometry_type=geom_type,
                    boundary_geojson=json.dumps(raw_poly) if raw_poly else None,
                    crs=poly_props.get("crs", "EPSG:4326"),
                    data_source=poly_props.get("source", "OpenStreetMap Nominatim" if raw_poly else "TN District Centroid Reference"),
                    dataset_date=poly_props.get("fetched_at", "2026-12-11"),
                    license_info=poly_props.get("license", "Open Database License (ODbL)"),
                    vertex_count=vcount,
                    is_operational=is_op,
                    activation_status=status_str,
                    allow_pickup=is_op,
                    allow_delivery=is_op,
                    activated_at=now if is_op else None,
                    created_at=now,
                    updated_at=now,
                )
                db.add(row)
                db.flush()
                districts_by_code[code] = row
            else:
                if raw_poly and not existing.boundary_geojson:
                    existing.boundary_geojson = json.dumps(raw_poly)
                    existing.vertex_count = vcount
                    existing.geometry_type = geom_type
                    if bbox:
                        existing.bbox_min_lat, existing.bbox_max_lat, existing.bbox_min_lng, existing.bbox_max_lng = bbox
                districts_by_code[code] = existing

        # Create Virudhunagar zones & 11 verified localities
        vnr = districts_by_code.get("VIRUDHUNAGAR")
        zone_map: Dict[str, ServiceZone] = {}
        if vnr is not None:
            for zdef in VIRUDHUNAGAR_ZONES:
                zone = db.query(ServiceZone).filter(ServiceZone.code == zdef["code"]).first()
                if not zone:
                    zone = ServiceZone(
                        district_id=vnr.id,
                        code=zdef["code"],
                        name=zdef["name"],
                        zone_type=zdef["zone_type"],
                        center_lat=zdef["center_lat"],
                        center_lng=zdef["center_lng"],
                        radius_km=zdef["radius_km"],
                        priority_tier=zdef["priority_tier"],
                        is_active=True,
                        created_at=now,
                    )
                    db.add(zone)
                    db.flush()
                zone_map[zone.code] = zone

            for loc in _load_virudhunagar_localities_file():
                norm = loc["name"].strip().lower()
                gloc = (
                    db.query(GeoLocality)
                    .filter(GeoLocality.district_id == vnr.id, GeoLocality.normalized_name == norm)
                    .first()
                )
                in_poly = point_in_district_boundary(float(loc["lat"]), float(loc["lng"]), "VIRUDHUNAGAR", db=db)
                zobj = zone_map.get(loc.get("zone_code", ""))
                if not gloc:
                    gloc = GeoLocality(
                        district_id=vnr.id,
                        service_zone_id=zobj.id if zobj else None,
                        name=loc["name"],
                        normalized_name=norm,
                        postal_code=loc.get("postcode"),
                        latitude=float(loc["lat"]),
                        longitude=float(loc["lng"]),
                        place_type=loc.get("place", "town"),
                        coord_source=loc.get("source", "OSM Nominatim"),
                        in_verified_polygon=in_poly,
                        is_serviceable=in_poly,
                        is_demo=False,
                        created_at=now,
                    )
                    db.add(gloc)

        db.flush()
        return {
            "state_id": state.id,
            "districts_seeded": len(districts_by_code),
            "zones_seeded": len(zone_map),
            "active_districts": sorted(target_active),
        }

    @staticmethod
    def ensure_policy(
        db: Session,
        *,
        deployment_profile: Optional[str] = None,
        active_districts: Optional[Sequence[str]] = None,
        allow_inter_district: Optional[bool] = None,
        enforcement_enabled: Optional[bool] = None,
        actor_id: Optional[int] = None,
    ) -> RegionActivationPolicy:
        """Upsert authoritative RegionActivationPolicy and synchronize GeoDistrict active flags."""
        now = datetime.now(timezone.utc)
        profile = deployment_profile or settings.DEPLOYMENT_PROFILE or "virudhunagar_prototype"
        codes = [
            c.strip().upper()
            for c in (active_districts if active_districts is not None else settings.active_district_list)
            if c and c.strip()
        ] or ["VIRUDHUNAGAR"]
        allow_inter = (
            bool(allow_inter_district)
            if allow_inter_district is not None
            else bool(settings.ALLOW_INTER_DISTRICT_SHIPMENTS)
        )
        enforce = True if enforcement_enabled is None else bool(enforcement_enabled)

        RegionalActivationService.ensure_master_geography(db, activate_districts=codes, include_inactive_tn=True)

        pol = db.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
        if not pol:
            pol = RegionActivationPolicy(
                policy_key="default",
                deployment_profile=profile,
                active_state_code=(settings.ACTIVE_STATE or "TN").upper(),
                active_district_codes_json=json.dumps(codes),
                allow_inter_district_shipments=allow_inter,
                enforcement_enabled=enforce,
                inactive_region_message_en=INACTIVE_REGION_MESSAGE_EN,
                inactive_region_message_ta=INACTIVE_REGION_MESSAGE_TA,
                workflow_mode=(settings.LOGISTICS_WORKFLOW_MODE or "manual").lower(),
                auto_pickup_assignment_enabled=bool(settings.AUTO_PICKUP_ASSIGNMENT_ENABLED),
                auto_last_mile_assignment_enabled=bool(settings.AUTO_LAST_MILE_ASSIGNMENT_ENABLED),
                updated_by_id=actor_id,
                created_at=now,
                updated_at=now,
            )
            db.add(pol)
        else:
            pol.deployment_profile = profile
            pol.active_district_codes_json = json.dumps(codes)
            pol.allow_inter_district_shipments = allow_inter
            pol.enforcement_enabled = enforce
            pol.updated_by_id = actor_id
            pol.updated_at = now

        # Sync GeoDistrict flags cleanly
        all_districts = db.query(GeoDistrict).all()
        active_set = set(codes)
        for d in all_districts:
            should_be_active = d.code in active_set or "ALL" in active_set
            if should_be_active:
                d.is_operational = True
                d.activation_status = "ACTIVE"
                d.allow_pickup = True
                d.allow_delivery = True
                if not d.activated_at:
                    d.activated_at = now
            else:
                if d.activation_status != "DRAINING":
                    d.is_operational = False
                    d.activation_status = "INACTIVE"
                    d.allow_pickup = False
                    d.allow_delivery = False
        db.flush()
        return pol

    @staticmethod
    def get_effective_policy(db: Optional[Session]) -> Dict[str, Any]:
        """
        Resolve effective regional policy respecting precedence:
        1) Security invariants (prod blocks demo data/payments).
        2) Persisted DB RegionActivationPolicy when seeded/configured.
        3) Settings defaults (.env / .env.virudhunagar.example).
        """
        pol = (
            db.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
            if db is not None
            else None
        )
        if pol is not None:
            try:
                codes = [str(c).strip().upper() for c in json.loads(pol.active_district_codes_json) if str(c).strip()]
            except Exception:
                codes = settings.active_district_list or ["VIRUDHUNAGAR"]
            return {
                "source": "DATABASE_POLICY",
                "deployment_profile": pol.deployment_profile,
                "active_state": pol.active_state_code,
                "active_districts": codes,
                "allow_inter_district_shipments": bool(pol.allow_inter_district_shipments),
                "enforcement_enabled": bool(pol.enforcement_enabled),
                "inactive_region_message_en": pol.inactive_region_message_en or INACTIVE_REGION_MESSAGE_EN,
                "inactive_region_message_ta": pol.inactive_region_message_ta or INACTIVE_REGION_MESSAGE_TA,
                "workflow_mode": pol.workflow_mode,
                "auto_pickup_assignment_enabled": bool(pol.auto_pickup_assignment_enabled),
                "auto_last_mile_assignment_enabled": bool(pol.auto_last_mile_assignment_enabled),
            }

        # No DB policy row: enforce only if STRICT_DISTRICT_BOUNDARY_ENFORCEMENT env flag is explicitly True
        return {
            "source": "ENV_CONFIG",
            "deployment_profile": settings.DEPLOYMENT_PROFILE,
            "active_state": (settings.ACTIVE_STATE or "TN").upper(),
            "active_districts": settings.active_district_list or ["VIRUDHUNAGAR"],
            "allow_inter_district_shipments": bool(settings.ALLOW_INTER_DISTRICT_SHIPMENTS),
            "enforcement_enabled": bool(settings.STRICT_DISTRICT_BOUNDARY_ENFORCEMENT),
            "inactive_region_message_en": INACTIVE_REGION_MESSAGE_EN,
            "inactive_region_message_ta": INACTIVE_REGION_MESSAGE_TA,
            "workflow_mode": (settings.LOGISTICS_WORKFLOW_MODE or "manual").lower(),
            "auto_pickup_assignment_enabled": bool(settings.AUTO_PICKUP_ASSIGNMENT_ENABLED),
            "auto_last_mile_assignment_enabled": bool(settings.AUTO_LAST_MILE_ASSIGNMENT_ENABLED),
        }

    @staticmethod
    def _district_code_from_value(val: Optional[str]) -> Optional[str]:
        if not val:
            return None
        return val.strip().upper().replace(" ", "_")

    @staticmethod
    def validate_point_serviceable(
        db: Session,
        lat: float,
        lng: float,
        role_label: str = "Location",
    ) -> Dict[str, Any]:
        """Strictly verify coordinates against Tamil Nadu border AND active district polygons."""
        pol = RegionalActivationService.get_effective_policy(db)
        in_tn = point_in_tamil_nadu(lat, lng)
        active_codes = pol["active_districts"]
        in_region, matched_code = point_in_active_regions(lat, lng, active_codes, db=db)

        resolved_dist = matched_code.title() if matched_code else resolve_tamil_nadu_district(lat=lat, lng=lng, db=db)
        if not pol["enforcement_enabled"]:
            return {
                "inside_tamil_nadu": in_tn,
                "serviceable": True,
                "enforcement_enabled": False,
                "district_code": RegionalActivationService._district_code_from_value(resolved_dist),
                "district_name": resolved_dist,
                "message_en": None,
                "message_ta": None,
            }

        # Check DRAINING district status if row exists
        serviceable = bool(in_tn and in_region)
        if serviceable and matched_code and db is not None:
            drow = db.query(GeoDistrict).filter(GeoDistrict.code == matched_code).first()
            if drow and (not drow.is_operational or drow.activation_status != "ACTIVE"):
                serviceable = False

        reason_en = None
        reason_ta = None
        if not serviceable:
            active_names = ", ".join(c.title() for c in active_codes)
            reason_en = (
                f"{role_label} ({resolved_dist or 'outside corridor'}) is outside our currently active service area "
                f"({active_names}). {pol['inactive_region_message_en']}"
            )
            reason_ta = pol["inactive_region_message_ta"]

        return {
            "inside_tamil_nadu": in_tn,
            "serviceable": serviceable,
            "enforcement_enabled": True,
            "district_code": matched_code or RegionalActivationService._district_code_from_value(resolved_dist),
            "district_name": resolved_dist,
            "message_en": reason_en,
            "message_ta": reason_ta,
        }

    @staticmethod
    def ensure_point_in_serviceable_region(
        db: Session,
        lat: float,
        lng: float,
        *,
        role_label: str = "Location",
    ) -> Dict[str, Any]:
        """Single shared geospatial guard validating Tamil Nadu bounds and active district polygon."""
        chk = RegionalActivationService.validate_point_serviceable(db, lat, lng, role_label=role_label)
        if not chk["inside_tamil_nadu"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{role_label} pin is outside Tamil Nadu boundary.",
            )
        if not chk["serviceable"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=chk["message_en"] or INACTIVE_REGION_MESSAGE_EN,
            )
        return chk

    @staticmethod
    def validate_shipment_serviceability(
        db: Session,
        *,
        organization_id: int,
        origin_branch: Branch,
        dest_branch: Branch,
        sender_lat: Optional[float] = None,
        sender_lng: Optional[float] = None,
        receiver_lat: Optional[float] = None,
        receiver_lng: Optional[float] = None,
        sender_district: Optional[str] = None,
        receiver_district: Optional[str] = None,
        lang: str = "en",
    ) -> Dict[str, Any]:
        """
        Enforce prototype/regional policy across pickup coordinates, delivery coordinates,
        origin/destination branches, company district coverage, and inter-district shipment rules.
        """
        pol = RegionalActivationService.get_effective_policy(db)
        if not pol["enforcement_enabled"]:
            return {"enforced": False, "active_districts": pol["active_districts"]}

        active_codes = set(pol["active_districts"])
        allow_all = "ALL" in active_codes

        def _fail(msg_en: str, msg_ta: Optional[str] = None, code: int = status.HTTP_422_UNPROCESSABLE_ENTITY):
            detail = msg_ta if (lang == "ta" and msg_ta) else msg_en
            raise HTTPException(status_code=code, detail=detail)

        # 1. Resolve & validate pickup point via polygon check (never PIN prefix alone!)
        p_lat = sender_lat if sender_lat is not None else origin_branch.latitude
        p_lng = sender_lng if sender_lng is not None else origin_branch.longitude
        d_lat = receiver_lat if receiver_lat is not None else dest_branch.latitude
        d_lng = receiver_lng if receiver_lng is not None else dest_branch.longitude

        pickup_district_code: Optional[str] = None
        if p_lat is not None and p_lng is not None:
            chk = RegionalActivationService.validate_point_serviceable(
                db, float(p_lat), float(p_lng), role_label="Pickup location"
            )
            if not chk["serviceable"]:
                _fail(chk["message_en"], chk["message_ta"])
            pickup_district_code = chk["district_code"]
        else:
            pickup_district_code = RegionalActivationService._district_code_from_value(
                sender_district or origin_branch.district or origin_branch.city
            )
            if not allow_all and pickup_district_code not in active_codes:
                _fail(pol["inactive_region_message_en"], pol["inactive_region_message_ta"])

        # 2. Resolve & validate delivery point via polygon check
        delivery_district_code: Optional[str] = None
        if d_lat is not None and d_lng is not None:
            chk_d = RegionalActivationService.validate_point_serviceable(
                db, float(d_lat), float(d_lng), role_label="Delivery destination"
            )
            if not chk_d["serviceable"]:
                _fail(chk_d["message_en"], chk_d["message_ta"])
            delivery_district_code = chk_d["district_code"]
        else:
            delivery_district_code = RegionalActivationService._district_code_from_value(
                receiver_district or dest_branch.district or dest_branch.city
            )
            if not allow_all and delivery_district_code not in active_codes:
                _fail(pol["inactive_region_message_en"], pol["inactive_region_message_ta"])

        # 3. Ensure origin & destination branches operate in active district(s)
        for label, br in (("Origin branch", origin_branch), ("Destination branch", dest_branch)):
            br_ok = False
            if br.latitude is not None and br.longitude is not None:
                ok_poly, matched = point_in_active_regions(float(br.latitude), float(br.longitude), list(active_codes), db=db)
                br_ok = ok_poly
                br_dist_code = matched
            else:
                br_dist_code = RegionalActivationService._district_code_from_value(br.district or br.city)
                br_ok = allow_all or (br_dist_code in active_codes)
            if not br_ok:
                _fail(
                    f"{label} '{br.branch_name}' ({br.city}) is not inside an activated service district. {pol['inactive_region_message_en']}",
                    pol["inactive_region_message_ta"],
                )

        # 4. Enforce inter-district policy when disabled
        if not pol["allow_inter_district_shipments"]:
            distinct_codes = {c for c in (pickup_district_code, delivery_district_code) if c}
            if len(distinct_codes) > 1:
                _fail(
                    f"Inter-district shipments between {', '.join(c.title() for c in sorted(distinct_codes))} "
                    f"are disabled under the active '{pol['deployment_profile']}' configuration.",
                    code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )

        # 5. Organization regional coverage authorization check
        for target_code in {c for c in (pickup_district_code, delivery_district_code) if c}:
            drow = db.query(GeoDistrict).filter(GeoDistrict.code == target_code).first()
            if drow is not None:
                org_regs = db.query(OrganizationServiceRegion).filter(
                    OrganizationServiceRegion.organization_id == organization_id,
                ).all()
                if org_regs:
                    match_reg = next((r for r in org_regs if r.district_id == drow.id), None)
                    if not match_reg or not match_reg.is_active:
                        org = db.query(Organization).filter(Organization.id == organization_id).first()
                        cname = org.name if org else f"Company #{organization_id}"
                        _fail(
                            f"{cname} is not authorized for courier operations in {drow.name} district.",
                            code=status.HTTP_409_CONFLICT,
                        )

        return {
            "enforced": True,
            "pickup_district": pickup_district_code,
            "delivery_district": delivery_district_code,
            "active_districts": sorted(active_codes),
            "allow_inter_district_shipments": pol["allow_inter_district_shipments"],
        }

    @staticmethod
    def _count_active_shipments_for_district(db: Session, district: GeoDistrict) -> int:
        branch_ids = [
            b.id
            for b in db.query(Branch.id).filter(
                or_(
                    Branch.district_id == district.id,
                    func.lower(Branch.district) == district.name.lower(),
                )
            ).all()
        ]
        conds = [
            func.lower(Parcel.sender_district) == district.name.lower(),
            func.lower(Parcel.receiver_district) == district.name.lower(),
        ]
        if branch_ids:
            conds.append(Parcel.origin_branch_id.in_(branch_ids))
            conds.append(Parcel.dest_branch_id.in_(branch_ids))
        return (
            db.query(Parcel.id)
            .filter(
                or_(*conds),
                Parcel.delivery_status.notin_(list(TERMINAL_PARCEL_STATUSES)),
            )
            .count()
        )

    @staticmethod
    def activate_district(
        db: Session,
        district_code: str,
        actor: User,
    ) -> Dict[str, Any]:
        """Activate a verified district (e.g. Madurai) without rewriting business logic or schema."""
        clean = (district_code or "").strip().upper().replace(" ", "_")
        RegionalActivationService.ensure_master_geography(db, include_inactive_tn=True)
        drow = db.query(GeoDistrict).filter(GeoDistrict.code == clean).first()
        if not drow:
            raise HTTPException(status_code=404, detail=f"District '{clean}' not found in Tamil Nadu registry.")
        if not drow.boundary_geojson and not load_verified_district_geojson(clean):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot activate district '{drow.name}' without a verified Polygon/MultiPolygon GeoJSON boundary.",
            )

        now = datetime.now(timezone.utc)
        drow.is_operational = True
        drow.activation_status = "ACTIVE"
        drow.allow_pickup = True
        drow.allow_delivery = True
        drow.activated_at = now
        drow.updated_at = now

        pol = db.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
        if not pol:
            pol = RegionalActivationService.ensure_policy(
                db, active_districts=list(set(settings.active_district_list + [clean])), actor_id=actor.id
            )
        else:
            existing_codes = [c.strip().upper() for c in json.loads(pol.active_district_codes_json) if c.strip()]
            if clean not in existing_codes:
                existing_codes.append(clean)
            pol.active_district_codes_json = json.dumps(existing_codes)
            if len(existing_codes) > 1 and pol.deployment_profile == "virudhunagar_prototype":
                pol.deployment_profile = "multi_district_expansion"
            pol.updated_by_id = actor.id
            pol.updated_at = now

        record_audit_log(
            db,
            action="DISTRICT_ACTIVATED",
            resource_type="GEO_DISTRICT",
            resource_id=drow.id,
            actor=actor,
            organization_id=actor.organization_id,
            details={"district_code": clean, "district_name": drow.name},
        )
        db.commit()
        db.refresh(drow)
        from app.services.cache_service import cache_service

        cache_service.invalidate_prefix("route_alts:")
        return {
            "district_code": drow.code,
            "district_name": drow.name,
            "activation_status": drow.activation_status,
            "is_operational": drow.is_operational,
            "active_districts": json.loads(pol.active_district_codes_json),
        }

    @staticmethod
    def deactivate_district(
        db: Session,
        district_code: str,
        actor: User,
        mode: str = "strict",
    ) -> Dict[str, Any]:
        """
        Safely deactivate or drain a district.
        Rejects immediate shutdown if in-flight shipments exist unless mode='drain' (which marks DRAINING
        to halt new bookings while letting active shipments complete cleanly).
        """
        clean = (district_code or "").strip().upper().replace(" ", "_")
        drow = db.query(GeoDistrict).filter(GeoDistrict.code == clean).first()
        if not drow:
            raise HTTPException(status_code=404, detail=f"District '{clean}' not found.")

        in_flight = RegionalActivationService._count_active_shipments_for_district(db, drow)
        pol = db.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
        current_codes = (
            [c.strip().upper() for c in json.loads(pol.active_district_codes_json) if c.strip()]
            if pol
            else settings.active_district_list
        )
        remaining = [c for c in current_codes if c != clean]
        if not remaining:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot deactivate the last remaining active operational district.",
            )

        now = datetime.now(timezone.utc)
        clean_mode = (mode or "strict").strip().lower()
        if in_flight > 0:
            if clean_mode == "drain":
                drow.activation_status = "DRAINING"
                drow.is_operational = False
                drow.allow_pickup = False
                drow.updated_at = now
                if pol:
                    pol.active_district_codes_json = json.dumps(remaining)
                    pol.updated_by_id = actor.id
                    pol.updated_at = now
                record_audit_log(
                    db,
                    action="DISTRICT_DRAINING_INITIATED",
                    resource_type="GEO_DISTRICT",
                    resource_id=drow.id,
                    actor=actor,
                    organization_id=actor.organization_id,
                    details={"district_code": clean, "in_flight_shipments": in_flight},
                )
                db.commit()
                return {
                    "district_code": drow.code,
                    "activation_status": drow.activation_status,
                    "is_operational": drow.is_operational,
                    "in_flight_shipments": in_flight,
                    "message": f"{drow.name} placed in DRAINING state: new bookings stopped while {in_flight} in-flight shipments complete.",
                }
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot deactivate {drow.name} district while {in_flight} active in-flight shipments remain. Drain or complete active deliveries first (or use mode='drain').",
            )

        drow.is_operational = False
        drow.activation_status = "INACTIVE"
        drow.allow_pickup = False
        drow.allow_delivery = False
        drow.deactivated_at = now
        drow.updated_at = now
        if pol:
            pol.active_district_codes_json = json.dumps(remaining)
            pol.updated_by_id = actor.id
            pol.updated_at = now
        record_audit_log(
            db,
            action="DISTRICT_DEACTIVATED",
            resource_type="GEO_DISTRICT",
            resource_id=drow.id,
            actor=actor,
            organization_id=actor.organization_id,
            details={"district_code": clean},
        )
        db.commit()
        return {
            "district_code": drow.code,
            "activation_status": drow.activation_status,
            "is_operational": drow.is_operational,
            "in_flight_shipments": 0,
            "active_districts": remaining,
        }

    @staticmethod
    def update_policy(
        db: Session,
        actor: User,
        *,
        allow_inter_district_shipments: Optional[bool] = None,
        enforcement_enabled: Optional[bool] = None,
        deployment_profile: Optional[str] = None,
    ) -> Dict[str, Any]:
        RegionalActivationService.ensure_master_geography(db, include_inactive_tn=True)
        pol = db.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
        if not pol:
            pol = RegionalActivationService.ensure_policy(db, actor_id=actor.id)
        if allow_inter_district_shipments is not None:
            pol.allow_inter_district_shipments = bool(allow_inter_district_shipments)
        if enforcement_enabled is not None:
            pol.enforcement_enabled = bool(enforcement_enabled)
        if deployment_profile:
            pol.deployment_profile = deployment_profile.strip()
        pol.updated_by_id = actor.id
        pol.updated_at = datetime.now(timezone.utc)
        record_audit_log(
            db,
            action="REGIONAL_POLICY_UPDATED",
            resource_type="REGION_ACTIVATION_POLICY",
            resource_id=pol.id,
            actor=actor,
            organization_id=actor.organization_id,
            details={
                "deployment_profile": pol.deployment_profile,
                "allow_inter_district_shipments": pol.allow_inter_district_shipments,
                "enforcement_enabled": pol.enforcement_enabled,
            },
        )
        db.commit()
        from app.services.cache_service import cache_service

        cache_service.invalidate_prefix("route_alts:")
        return RegionalActivationService.get_effective_policy(db)

    @staticmethod
    def get_regions_overview(db: Session) -> Dict[str, Any]:
        """Return active prototype policy, verified boundary provenance, supported localities, and expansion districts."""
        policy = RegionalActivationService.get_effective_policy(db)
        active_codes = set(policy["active_districts"])
        district_rows = (
            db.query(
                GeoDistrict.id,
                GeoDistrict.code,
                GeoDistrict.name,
                GeoDistrict.is_operational,
                GeoDistrict.activation_status,
                GeoDistrict.allow_pickup,
                GeoDistrict.allow_delivery,
                GeoDistrict.crs,
                GeoDistrict.data_source,
                GeoDistrict.license_info,
                GeoDistrict.vertex_count,
                GeoDistrict.center_lat,
                GeoDistrict.center_lng,
            )
            .order_by(GeoDistrict.name.asc())
            .all()
        )

        zone_counts_map = {
            int(did): int(cnt)
            for did, cnt in db.query(ServiceZone.district_id, func.count(ServiceZone.id))
            .group_by(ServiceZone.district_id)
            .all()
        }
        loc_counts_map = {
            int(did): int(cnt)
            for did, cnt in db.query(GeoLocality.district_id, func.count(GeoLocality.id))
            .group_by(GeoLocality.district_id)
            .all()
        }
        active_district_ids = [
            int(d.id) for d in district_rows if (d.code in active_codes or d.is_operational)
        ]
        locs_by_district: Dict[int, List[GeoLocality]] = {}
        if active_district_ids:
            for loc in (
                db.query(GeoLocality)
                .filter(GeoLocality.district_id.in_(active_district_ids))
                .order_by(GeoLocality.name.asc())
                .all()
            ):
                locs_by_district.setdefault(int(loc.district_id), []).append(loc)

        active_details: List[Dict[str, Any]] = []
        inactive_details: List[Dict[str, Any]] = []
        for d in district_rows:
            is_act = bool(d.code in active_codes or d.is_operational)
            has_poly = bool((d.vertex_count or 0) > 0 or load_verified_district_geojson(d.code))
            entry = {
                "id": d.id,
                "code": d.code,
                "name": d.name,
                "is_operational": bool(d.is_operational),
                "activation_status": d.activation_status,
                "allow_pickup": bool(d.allow_pickup),
                "allow_delivery": bool(d.allow_delivery),
                "has_verified_polygon": has_poly,
                "crs": d.crs,
                "data_source": d.data_source,
                "license_info": d.license_info,
                "vertex_count": d.vertex_count,
                "center_lat": d.center_lat,
                "center_lng": d.center_lng,
                "zones_count": zone_counts_map.get(int(d.id), 0),
                "localities_count": loc_counts_map.get(int(d.id), 0),
            }
            if is_act:
                entry["localities"] = [
                    {
                        "name": loc.name,
                        "postal_code": loc.postal_code,
                        "latitude": loc.latitude,
                        "longitude": loc.longitude,
                        "place_type": loc.place_type,
                        "in_verified_polygon": loc.in_verified_polygon,
                        "is_serviceable": loc.is_serviceable,
                    }
                    for loc in locs_by_district.get(int(d.id), [])
                ]
                active_details.append(entry)
            else:
                inactive_details.append(entry)

        if not active_details:
            # Fallback summary before master geography DB seed
            locs = _load_virudhunagar_localities_file()
            for code in policy["active_districts"]:
                raw = load_verified_district_geojson(code)
                props = (raw or {}).get("properties") or {}
                bbox = compute_geometry_bbox(raw) if raw else None
                active_details.append(
                    {
                        "code": code,
                        "name": props.get("name", code.title()),
                        "is_operational": True,
                        "activation_status": "ACTIVE",
                        "allow_pickup": True,
                        "allow_delivery": True,
                        "has_verified_polygon": raw is not None,
                        "crs": props.get("crs", "EPSG:4326"),
                        "data_source": props.get("source", "OpenStreetMap Nominatim"),
                        "license_info": props.get("license", "Open Database License (ODbL)"),
                        "vertex_count": count_geometry_vertices(raw) if raw else 0,
                        "center_lat": round((bbox[0] + bbox[1]) / 2.0, 5) if bbox else 9.58224,
                        "center_lng": round((bbox[2] + bbox[3]) / 2.0, 5) if bbox else 77.95370,
                        "zones_count": len(VIRUDHUNAGAR_ZONES) if code == "VIRUDHUNAGAR" else 0,
                        "localities_count": len(locs) if code == "VIRUDHUNAGAR" else 0,
                        "localities": [
                            {
                                "name": l["name"],
                                "postal_code": l.get("postcode"),
                                "latitude": l["lat"],
                                "longitude": l["lng"],
                                "place_type": l.get("place", "town"),
                                "in_verified_polygon": l.get("in_polygon", True),
                                "is_serviceable": True,
                            }
                            for l in locs
                        ]
                        if code == "VIRUDHUNAGAR"
                        else [],
                    }
                )

        # Operational resource metrics inside active region
        active_orgs = db.query(Organization.id).filter(Organization.is_active == True).count()
        active_branches = db.query(Branch.id).filter(Branch.is_active == True).count()
        active_vehicles = (
            db.query(Vehicle.id)
            .filter(Vehicle.status.in_([VehicleStatus.AVAILABLE, VehicleStatus.ASSIGNED, VehicleStatus.IN_TRANSIT]))
            .count()
        )
        active_agents = (
            db.query(User.id)
            .filter(User.role == UserRole.DELIVERY_AGENT, User.is_active == True)
            .count()
        )
        return {
            "policy": policy,
            "active_regions": active_details,
            "inactive_expansion_districts": inactive_details,
            "operational_counts": {
                "companies": active_orgs,
                "facilities": active_branches,
                "vehicles": active_vehicles,
                "field_agents_and_drivers": active_agents,
            },
        }
