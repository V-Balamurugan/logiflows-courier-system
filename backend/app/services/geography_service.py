"""Tamil Nadu geographic boundary loading, point-in-polygon checks, and PIN/district normalization."""
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.services.routing.local import haversine_km

BOUNDARY_FILE = Path(__file__).resolve().parents[2] / "data" / "tamil_nadu_boundary.json"

_CACHED_BOUNDARY: Optional[Dict[str, Any]] = None

# Official Tamil Nadu PIN prefixes (600xxx - 643xxx) mapped where reliable
_CITY_TO_DISTRICT: Dict[str, str] = {
    "chennai": "Chennai",
    "chengalpattu": "Chengalpattu",
    "kanchipuram": "Kanchipuram",
    "tiruvallur": "Tiruvallur",
    "coimbatore": "Coimbatore",
    "madurai": "Madurai",
    "thoothukudi": "Thoothukudi",
    "tuticorin": "Thoothukudi",
    "salem": "Salem",
    "namakkal": "Namakkal",
    "krishnagiri": "Krishnagiri",
    "hosur": "Krishnagiri",
    "thanjavur": "Thanjavur",
    "tiruchirappalli": "Tiruchirappalli",
    "trichy": "Tiruchirappalli",
    "tirunelveli": "Tirunelveli",
    "vellore": "Vellore",
    "erode": "Erode",
    "nagercoil": "Kanyakumari",
    "kanyakumari": "Kanyakumari",
    "karur": "Karur",
    "dindigul": "Dindigul",
    "ramanathapuram": "Ramanathapuram",
    "sivaganga": "Sivaganga",
    "tiruppur": "Tiruppur",
    "cuddalore": "Cuddalore",
    "pudukkottai": "Pudukkottai",
    "dharmapuri": "Dharmapuri",
    "viluppuram": "Viluppuram",
    "tindivanam": "Viluppuram",
    "nagapattinam": "Nagapattinam",
    "virudhunagar": "Virudhunagar",
    "perambalur": "Perambalur",
    "ariyalur": "Ariyalur",
    "kallakurichi": "Kallakurichi",
    "mayiladuthurai": "Mayiladuthurai",
    "nilgiris": "Nilgiris",
    "ooty": "Nilgiris",
    "ranipet": "Ranipet",
    "tenkasi": "Tenkasi",
    "theni": "Theni",
    "tirupattur": "Tirupattur",
    "tiruvannamalai": "Tiruvannamalai",
    "tiruvarur": "Tiruvarur",
}


def get_tamil_nadu_geojson() -> Dict[str, Any]:
    """Load and cache the official Tamil Nadu boundary and 38-district GeoJSON FeatureCollection."""
    global _CACHED_BOUNDARY
    if _CACHED_BOUNDARY is None:
        with open(BOUNDARY_FILE, "r", encoding="utf-8") as handle:
            _CACHED_BOUNDARY = json.load(handle)
    return _CACHED_BOUNDARY


def _get_tn_polygon_ring() -> List[List[float]]:
    data = get_tamil_nadu_geojson()
    for feat in data.get("features", []):
        if feat.get("properties", {}).get("feature_type") == "state_boundary":
            coords = feat.get("geometry", {}).get("coordinates", [])
            if coords:
                return coords[0]
    return []


def _get_district_points() -> List[Tuple[str, float, float]]:
    data = get_tamil_nadu_geojson()
    pts: List[Tuple[str, float, float]] = []
    for feat in data.get("features", []):
        if feat.get("properties", {}).get("feature_type") == "district_hq":
            name = str(feat["properties"]["name"])
            coords = feat["geometry"]["coordinates"]
            pts.append((name, float(coords[1]), float(coords[0])))
    return pts


def _point_in_ring(lat: float, lng: float, ring: Sequence[Sequence[float]]) -> bool:
    """Deterministic ray-casting point-in-polygon check for a GeoJSON [lng, lat] linear ring."""
    if not ring:
        return False
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        denom = (yj - yi) if (yj - yi) != 0 else 1e-12
        intersect = ((yi > lat) != (yj > lat)) and (lng < (xj - xi) * (lat - yi) / denom + xi)
        if intersect:
            inside = not inside
        j = i
    return inside


def _extract_geojson_geometry(raw_geojson: dict) -> dict:
    if not isinstance(raw_geojson, dict):
        return {}
    if raw_geojson.get("type") == "FeatureCollection":
        features = raw_geojson.get("features") or []
        return features[0].get("geometry") or {} if features else {}
    if raw_geojson.get("type") == "Feature":
        return raw_geojson.get("geometry") or {}
    return raw_geojson


def compute_geometry_bbox(raw_geojson: dict) -> Optional[Tuple[float, float, float, float]]:
    """Compute (min_lat, max_lat, min_lng, max_lng) from Polygon or MultiPolygon GeoJSON."""
    geom = _extract_geojson_geometry(raw_geojson)
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    pts: List[Sequence[float]] = []
    if gtype == "Polygon":
        for ring in coords:
            pts.extend(ring)
    elif gtype == "MultiPolygon":
        for poly in coords:
            for ring in poly:
                pts.extend(ring)
    if not pts:
        return None
    lngs = [float(p[0]) for p in pts]
    lats = [float(p[1]) for p in pts]
    return (min(lats), max(lats), min(lngs), max(lngs))


def count_geometry_vertices(raw_geojson: dict) -> int:
    """Return total coordinate vertices across Polygon or MultiPolygon rings."""
    geom = _extract_geojson_geometry(raw_geojson)
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "Polygon":
        return sum(len(ring) for ring in coords)
    if gtype == "MultiPolygon":
        return sum(len(ring) for poly in coords for ring in poly)
    return 0


def point_in_geojson_geometry(
    lat: float,
    lng: float,
    raw_geojson: dict,
    bbox: Optional[Tuple[float, float, float, float]] = None,
) -> bool:
    """
    Evaluate WGS84 point-in-polygon against GeoJSON Polygon (with holes) or MultiPolygon.
    Uses bounding box only as a fast preliminary rejection filter.
    """
    if bbox is not None:
        min_lat, max_lat, min_lng, max_lng = bbox
        if not (min_lat <= lat <= max_lat and min_lng <= lng <= max_lng):
            return False

    geom = _extract_geojson_geometry(raw_geojson)
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "Polygon" and coords:
        if not _point_in_ring(lat, lng, coords[0]):
            return False
        for hole in coords[1:]:
            if _point_in_ring(lat, lng, hole):
                return False
        return True
    if gtype == "MultiPolygon" and coords:
        for poly in coords:
            if not poly:
                continue
            if _point_in_ring(lat, lng, poly[0]):
                if not any(_point_in_ring(lat, lng, hole) for hole in poly[1:]):
                    return True
        return False
    return False


_DISTRICT_GEOJSON_CACHE: dict[str, dict] = {}


def load_verified_district_geojson(district_code: str) -> Optional[dict]:
    """Load verified OSM district boundary GeoJSON (EPSG:4326) from backend/data/district_boundaries/."""
    from pathlib import Path
    import json

    clean = (district_code or "").strip().lower().replace(" ", "_")
    if not clean:
        return None
    if clean in _DISTRICT_GEOJSON_CACHE:
        return _DISTRICT_GEOJSON_CACHE[clean]
    boundary_file = Path(__file__).resolve().parents[2] / "data" / "district_boundaries" / f"{clean}.geojson"
    if not boundary_file.exists():
        return None
    data = json.loads(boundary_file.read_text(encoding="utf-8"))
    _DISTRICT_GEOJSON_CACHE[clean] = data
    return data


def point_in_district_boundary(
    lat: float,
    lng: float,
    district_code: str,
    db=None,
) -> bool:
    """Check whether (lat, lng) lies inside a district's verified Polygon/MultiPolygon boundary."""
    import json

    clean = (district_code or "").strip().upper()
    raw = None
    bbox = None
    if db is not None:
        from app.models.region import GeoDistrict

        row = db.query(GeoDistrict).filter(GeoDistrict.code == clean).first()
        if row and row.boundary_geojson:
            raw = json.loads(row.boundary_geojson)
            if row.bbox_min_lat is not None and row.bbox_max_lat is not None:
                bbox = (row.bbox_min_lat, row.bbox_max_lat, row.bbox_min_lng, row.bbox_max_lng)
    if raw is None:
        raw = load_verified_district_geojson(clean)
        if raw is not None:
            bbox = compute_geometry_bbox(raw)
    if raw is None:
        return False
    return point_in_geojson_geometry(lat, lng, raw, bbox=bbox)


def point_in_active_regions(
    lat: float,
    lng: float,
    active_district_codes: Sequence[str],
    db=None,
) -> Tuple[bool, Optional[str]]:
    """Verify whether point falls inside Tamil Nadu and at least one activated district polygon."""
    if not point_in_tamil_nadu(lat, lng):
        return False, None
    cleaned = [c.strip().upper() for c in active_district_codes if c and c.strip()]
    if not cleaned or "ALL" in cleaned:
        return True, resolve_tamil_nadu_district(lat, lng).upper()
    for code in cleaned:
        if point_in_district_boundary(lat, lng, code, db=db):
            return True, code
    return False, None


def validate_geometry_in_regions(
    geometry: Sequence[Sequence[float]],
    active_district_codes: Sequence[str],
    db=None,
) -> Tuple[bool, List[List[float]]]:
    """Validate that EVERY polyline vertex stays inside active operational district polygon(s)."""
    cleaned = [c.strip().upper() for c in active_district_codes if c and c.strip()]
    if not cleaned or "ALL" in cleaned:
        return validate_geometry_in_tamil_nadu(geometry)
    outside: List[List[float]] = []
    for pt in geometry:
        if len(pt) < 2:
            continue
        ok, _ = point_in_active_regions(float(pt[0]), float(pt[1]), cleaned, db=db)
        if not ok:
            outside.append([float(pt[0]), float(pt[1])])
    return len(outside) == 0, outside


def get_regional_boundary_geojson(
    active_district_codes: Sequence[str],
    include_inactive_centroids: bool = True,
    db=None,
) -> dict:
    """Build combined GeoJSON FeatureCollection for active district polygons, TN border, and inactive centroids."""
    import json

    features: List[dict] = []
    cleaned = [c.strip().upper() for c in active_district_codes if c and c.strip()]
    if not cleaned or "ALL" in cleaned:
        return get_tamil_nadu_geojson()

    for code in cleaned:
        raw = None
        props_extra = {}
        if db is not None:
            from app.models.region import GeoDistrict

            row = db.query(GeoDistrict).filter(GeoDistrict.code == code).first()
            if row and row.boundary_geojson:
                raw = json.loads(row.boundary_geojson)
                props_extra = {
                    "code": row.code,
                    "name": row.name,
                    "is_operational": bool(row.is_operational),
                    "activation_status": row.activation_status,
                    "crs": row.crs,
                    "data_source": row.data_source,
                    "license_info": row.license_info,
                    "vertex_count": row.vertex_count,
                    "center_lat": row.center_lat,
                    "center_lng": row.center_lng,
                }
        if raw is None:
            raw = load_verified_district_geojson(code)
        if raw is None:
            continue
        geom = _extract_geojson_geometry(raw)
        raw_props = dict(raw.get("properties") or {})
        raw_props.update(
            {
                "kind": "active_district_boundary",
                "code": code,
                "name": props_extra.get("name") or raw_props.get("name") or code.title(),
                "is_operational": props_extra.get("is_operational", True),
                "crs": props_extra.get("crs", raw_props.get("crs", "EPSG:4326")),
                "data_source": props_extra.get("data_source", raw_props.get("source", "OpenStreetMap Nominatim")),
                "license_info": props_extra.get("license_info", raw_props.get("license", "Open Database License (ODbL)")),
                "bbox": compute_geometry_bbox(raw),
                "vertex_count": count_geometry_vertices(raw),
            }
        )
        raw_props.update({k: v for k, v in props_extra.items() if v is not None})
        features.append({"type": "Feature", "properties": raw_props, "geometry": geom})

    tn_data = get_tamil_nadu_geojson()
    for feat in tn_data.get("features") or []:
        f_props = feat.get("properties") or {}
        if f_props.get("kind") == "state_boundary":
            features.append(feat)
        elif include_inactive_centroids and f_props.get("kind") == "district_hq":
            dname = (f_props.get("district") or "").strip().upper()
            if dname not in cleaned:
                copy_props = dict(f_props)
                copy_props["is_operational"] = False
                copy_props["status"] = "INACTIVE_FUTURE_EXPANSION"
                features.append({"type": "Feature", "properties": copy_props, "geometry": feat.get("geometry")})

    return {
        "type": "FeatureCollection",
        "properties": {
            "active_districts": cleaned,
            "crs": "EPSG:4326",
        },
        "features": features,
    }


def point_in_tamil_nadu(lat: float, lng: float) -> bool:
    """Deterministic ray-casting point-in-polygon check against the Tamil Nadu boundary."""
    ring = _get_tn_polygon_ring()
    if not ring:
        return 8.0 <= lat <= 13.65 and 76.15 <= lng <= 80.45
    return _point_in_ring(lat, lng, ring)


def validate_geometry_in_tamil_nadu(
    geometry: Sequence[Sequence[float]],
) -> Tuple[bool, List[List[float]]]:
    """Check whether all points of a route polyline remain inside Tamil Nadu boundary."""
    outside_points: List[List[float]] = []
    for pt in geometry:
        if len(pt) < 2:
            continue
        lat, lng = float(pt[0]), float(pt[1])
        if not point_in_tamil_nadu(lat, lng):
            outside_points.append([lat, lng])
    return len(outside_points) == 0, outside_points


def is_valid_tn_pincode(pincode: Optional[str]) -> bool:
    """Validate 6-digit Indian PIN code inside Tamil Nadu range (600xxx–643xxx), rejecting 000000."""
    if not pincode:
        return False
    clean = pincode.strip()
    if clean == "000000" or not re.fullmatch(r"\d{6}", clean):
        return False
    prefix = int(clean[:3])
    return 600 <= prefix <= 643


_PROTOTYPE_VIRUDHUNAGAR_NAMES = {
    "virudhunagar",
    "sivakasi",
    "rajapalayam",
    "srivilliputhur",
    "sattur",
    "aruppukkottai",
    "kariapatti",
    "tiruchuli",
    "watrap",
    "vembakottai",
    "narikudi",
}


def resolve_tamil_nadu_district(
    city: Optional[str] = None,
    address: Optional[str] = None,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    db=None,
) -> Optional[str]:
    """
    Deterministically resolve Tamil Nadu district.
    Prioritizes verified Polygon/MultiPolygon boundary checks when coordinates are provided,
    then known city/locality mappings, then nearest district HQ centroid fallback.
    """
    if lat is not None and lng is not None:
        for code, display_name in (("VIRUDHUNAGAR", "Virudhunagar"), ("MADURAI", "Madurai")):
            if point_in_district_boundary(float(lat), float(lng), code, db=db):
                return display_name
    if city:
        clean_city = city.strip().lower()
        if clean_city in _PROTOTYPE_VIRUDHUNAGAR_NAMES:
            return "Virudhunagar"
        mapped = _CITY_TO_DISTRICT.get(clean_city)
        if mapped:
            return mapped
    if address:
        lower_addr = address.lower()
        for loc_name in _PROTOTYPE_VIRUDHUNAGAR_NAMES:
            if loc_name in lower_addr:
                return "Virudhunagar"
        for key, dist_name in _CITY_TO_DISTRICT.items():
            if key in lower_addr:
                return dist_name
    if lat is not None and lng is not None:
        best_name: Optional[str] = None
        best_dist = float("inf")
        for dname, dlat, dlng in _get_district_points():
            d = haversine_km(lat, lng, dlat, dlng)
            if d < best_dist:
                best_dist = d
                best_name = dname
        return best_name
    return None
