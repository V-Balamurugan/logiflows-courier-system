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


def point_in_tamil_nadu(lat: float, lng: float) -> bool:
    """Deterministic ray-casting point-in-polygon check against the Tamil Nadu boundary."""
    ring = _get_tn_polygon_ring()
    if not ring:
        return 8.0 <= lat <= 13.65 and 76.15 <= lng <= 80.45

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


def resolve_tamil_nadu_district(
    city: Optional[str] = None,
    address: Optional[str] = None,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
) -> Optional[str]:
    """Deterministically resolve Tamil Nadu district from city, address, or nearest district HQ."""
    if city:
        mapped = _CITY_TO_DISTRICT.get(city.strip().lower())
        if mapped:
            return mapped
    if address:
        lower_addr = address.lower()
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
