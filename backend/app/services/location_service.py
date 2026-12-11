"""Tamil Nadu forward/reverse geocoding and locality resolution service."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.branch import Branch
from app.services.geography_service import (
    _get_district_points,
    is_valid_tn_pincode,
    point_in_tamil_nadu,
    resolve_tamil_nadu_district,
)
from app.services.routing.base import validate_lat_lng
from app.services.routing.local import haversine_km


@dataclass(frozen=True)
class TNLocality:
    """Curated Tamil Nadu postal locality reference point."""

    name: str
    city: str
    district: str
    pincode: str
    latitude: float
    longitude: float


TN_LOCALITIES: Tuple[TNLocality, ...] = (
    TNLocality("Anna Nagar", "Madurai", "Madurai", "625020", 9.9219, 78.1449),
    TNLocality("KK Nagar", "Madurai", "Madurai", "625020", 9.9281, 78.1476),
    TNLocality("Mattuthavani", "Madurai", "Madurai", "625007", 9.9482, 78.1565),
    TNLocality("Periyar Bus Stand", "Madurai", "Madurai", "625001", 9.9145, 78.1137),
    TNLocality("Velachery", "Chennai", "Chennai", "600042", 12.9791, 80.2185),
    TNLocality("T Nagar", "Chennai", "Chennai", "600017", 13.0418, 80.2341),
    TNLocality("Guindy", "Chennai", "Chennai", "600032", 13.0067, 80.2206),
    TNLocality("Anna Nagar", "Chennai", "Chennai", "600040", 13.0850, 80.2101),
    TNLocality("Adyar", "Chennai", "Chennai", "600020", 13.0012, 80.2565),
    TNLocality("Ambattur Industrial Estate", "Chennai", "Tiruvallur", "600058", 13.0982, 80.1619),
    TNLocality("Sriperumbudur", "Kanchipuram", "Kanchipuram", "602105", 12.9674, 79.9419),
    TNLocality("Tambaram", "Chengalpattu", "Chengalpattu", "600045", 12.9249, 80.1000),
    TNLocality("RS Puram", "Coimbatore", "Coimbatore", "641002", 11.0085, 76.9508),
    TNLocality("Gandhipuram", "Coimbatore", "Coimbatore", "641012", 11.0168, 76.9674),
    TNLocality("Peelamedu", "Coimbatore", "Coimbatore", "641004", 11.0285, 77.0029),
    TNLocality("Thillai Nagar", "Tiruchirappalli", "Tiruchirappalli", "620018", 10.8240, 78.6860),
    TNLocality("Srirangam", "Tiruchirappalli", "Tiruchirappalli", "620006", 10.8626, 78.6932),
    TNLocality("Fairlands", "Salem", "Salem", "636016", 11.6746, 78.1443),
    TNLocality("Five Roads", "Salem", "Salem", "636004", 11.6762, 78.1338),
    TNLocality("Perundurai", "Erode", "Erode", "638052", 11.2759, 77.5871),
    TNLocality("Palayamkottai", "Tirunelveli", "Tirunelveli", "627002", 8.7244, 77.7418),
    TNLocality("Katpadi", "Vellore", "Vellore", "632007", 12.9698, 79.1460),
    TNLocality("Hosur SIPCOT", "Krishnagiri", "Krishnagiri", "635126", 12.7409, 77.8253),
    TNLocality("Thoothukudi Harbour", "Thoothukudi", "Thoothukudi", "628004", 8.7586, 78.1748),
    TNLocality("Big Bazaar", "Thanjavur", "Thanjavur", "613001", 10.7870, 79.1378),
    TNLocality("Avinashi Road", "Tiruppur", "Tiruppur", "641602", 11.1085, 77.3411),
    TNLocality("Dindigul Bus Stand", "Dindigul", "Dindigul", "624001", 10.3624, 77.9695),
    TNLocality("Nagercoil Vadasery", "Kanyakumari", "Kanyakumari", "629001", 8.1833, 77.4342),
    TNLocality("Ooty Charing Cross", "Nilgiris", "Nilgiris", "643001", 11.4102, 76.7069),
)


class TamilNaduLocationService:
    """Forward and reverse geocoding restricted to Tamil Nadu boundaries with confidence scoring."""

    LOW_CONFIDENCE_THRESHOLD = 0.70

    @classmethod
    def list_districts(cls) -> List[Dict[str, Any]]:
        """Return all 38 Tamil Nadu districts with HQ coordinates."""
        return [
            {"district": name, "latitude": lat, "longitude": lng}
            for name, lat, lng in _get_district_points()
        ]

    @classmethod
    def geocode(
        cls,
        address: str,
        city: str = "",
        district: str = "",
        pincode: str = "",
        db: Optional[Session] = None,
        allow_external: bool = False,
    ) -> Dict[str, Any]:
        """Forward-geocode a Tamil Nadu address with locality, branch, and district fallback."""
        query_norm = f"{address} {city} {district} {pincode}".lower()
        pin_clean = (pincode or "").strip()
        warnings: List[str] = []

        # Out-of-Tamil-Nadu explicit state keyword safeguard
        non_tn_states = ("maharashtra", "karnataka", "kerala", "delhi", "mumbai", "bangalore", "bengaluru", "hyderabad")
        for s_tok in non_tn_states:
            if s_tok in query_norm:
                return {
                    "latitude": None,
                    "longitude": None,
                    "formatted_address": address.strip(),
                    "locality": "",
                    "city": city,
                    "district": district or None,
                    "pincode": pin_clean or None,
                    "confidence": 0.1,
                    "requires_confirmation": True,
                    "inside_tamil_nadu": False,
                    "source": "TN_BOUNDARY_GUARD",
                    "warnings": [f"LogiFlows operates exclusively inside Tamil Nadu; unsupported region '{s_tok}' detected."],
                    "candidates": [],
                }

        if pin_clean and not is_valid_tn_pincode(pin_clean):
            warnings.append(f"PIN code '{pin_clean}' is outside standard Tamil Nadu range (600xxx-643xxx).")

        # Try optional external Nominatim/ORS only when explicitly enabled
        if allow_external and settings.ORS_API_KEY and settings.ORS_API_KEY != "<SET_ME>":
            try:
                with httpx.Client(timeout=3.5) as client:
                    resp = client.get(
                        f"{settings.ORS_BASE_URL.rstrip('/')}/geocode/search",
                        headers={"Authorization": settings.ORS_API_KEY},
                        params={"text": f"{address}, {city}, Tamil Nadu, India", "size": 1, "boundary.country": "IND"},
                    )
                    if resp.status_code == 200:
                        feats = resp.json().get("features") or []
                        if feats:
                            coords = feats[0].get("geometry", {}).get("coordinates") or []
                            props = feats[0].get("properties") or {}
                            if len(coords) >= 2:
                                lng, lat = float(coords[0]), float(coords[1])
                                inside = point_in_tamil_nadu(lat, lng)
                                conf = float(props.get("confidence", 0.85))
                                resolved_dist = resolve_tamil_nadu_district(city=city, address=address, lat=lat, lng=lng)
                                return {
                                    "latitude": round(lat, 6),
                                    "longitude": round(lng, 6),
                                    "formatted_address": props.get("label") or f"{address}, {city}, Tamil Nadu",
                                    "locality": props.get("locality") or city,
                                    "city": props.get("county") or city or (resolved_dist or ""),
                                    "district": resolved_dist,
                                    "pincode": pin_clean or props.get("postalcode"),
                                    "confidence": round(conf, 2),
                                    "requires_confirmation": conf < cls.LOW_CONFIDENCE_THRESHOLD or not inside,
                                    "inside_tamil_nadu": inside,
                                    "source": "OPENROUTESERVICE",
                                    "warnings": warnings if inside else warnings + ["Geocoded point fell outside Tamil Nadu."],
                                    "candidates": [],
                                }
            except Exception:
                pass

        # Score curated TN localities
        scored: List[Tuple[float, TNLocality]] = []
        for loc in TN_LOCALITIES:
            score = 0.0
            loc_name = loc.name.lower()
            loc_city = loc.city.lower()
            loc_dist = loc.district.lower()
            if loc_name in query_norm:
                score += 0.55
            if loc_city in query_norm or loc_dist in query_norm:
                score += 0.30
            if pin_clean and pin_clean == loc.pincode:
                score += 0.20
            elif pin_clean and len(pin_clean) >= 3 and loc.pincode.startswith(pin_clean[:3]):
                score += 0.12
            if score > 0:
                scored.append((min(0.98, score), loc))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        candidates: List[Dict[str, Any]] = []
        for conf, loc in scored[:4]:
            candidates.append(
                {
                    "formatted_address": f"{loc.name}, {loc.city}, {loc.district} District, Tamil Nadu - {loc.pincode}",
                    "locality": loc.name,
                    "city": loc.city,
                    "district": loc.district,
                    "pincode": loc.pincode,
                    "latitude": loc.latitude,
                    "longitude": loc.longitude,
                    "confidence": round(conf, 2),
                }
            )

        if scored and scored[0][0] >= 0.50:
            best_conf, best_loc = scored[0]
            return {
                "latitude": best_loc.latitude,
                "longitude": best_loc.longitude,
                "formatted_address": f"{address.strip() or best_loc.name}, {best_loc.city}, {best_loc.district} District, Tamil Nadu - {pin_clean or best_loc.pincode}",
                "locality": best_loc.name,
                "city": city or best_loc.city,
                "district": best_loc.district,
                "pincode": pin_clean or best_loc.pincode,
                "confidence": round(best_conf, 2),
                "requires_confirmation": best_conf < cls.LOW_CONFIDENCE_THRESHOLD,
                "inside_tamil_nadu": True,
                "source": "TN_LOCALITY_CATALOG",
                "warnings": warnings,
                "candidates": candidates,
            }

        # Check database branches matching city/pincode
        if db is not None:
            branch_match = None
            if pin_clean:
                branch_match = db.query(Branch).filter(Branch.pincode == pin_clean, Branch.is_active == True).first()
            if not branch_match and (city or district):
                term = (city or district).strip()
                branch_match = db.query(Branch).filter(Branch.city.ilike(f"%{term}%"), Branch.is_active == True).first()
            if branch_match and branch_match.latitude is not None and branch_match.longitude is not None:
                dist_name = branch_match.district or resolve_tamil_nadu_district(
                    city=branch_match.city, lat=branch_match.latitude, lng=branch_match.longitude
                )
                return {
                    "latitude": round(float(branch_match.latitude), 6),
                    "longitude": round(float(branch_match.longitude), 6),
                    "formatted_address": f"{address.strip() or branch_match.branch_name}, {branch_match.city}, Tamil Nadu - {pin_clean or branch_match.pincode}",
                    "locality": branch_match.city,
                    "city": city or branch_match.city,
                    "district": dist_name,
                    "pincode": pin_clean or branch_match.pincode,
                    "confidence": 0.78,
                    "requires_confirmation": False,
                    "inside_tamil_nadu": point_in_tamil_nadu(branch_match.latitude, branch_match.longitude),
                    "source": "BRANCH_DIRECTORY",
                    "warnings": warnings,
                    "candidates": candidates,
                }

        # District HQ fallback
        resolved_dist = resolve_tamil_nadu_district(city=city or district, address=address)
        for dname, dlat, dlng in _get_district_points():
            if resolved_dist and dname.lower() == resolved_dist.lower():
                warnings.append("Exact street match not found; centered on district headquarters. Please confirm pin on map.")
                return {
                    "latitude": round(dlat, 6),
                    "longitude": round(dlng, 6),
                    "formatted_address": f"{address.strip() or dname}, {dname} District, Tamil Nadu",
                    "locality": dname,
                    "city": city or dname,
                    "district": dname,
                    "pincode": pin_clean or None,
                    "confidence": 0.58,
                    "requires_confirmation": True,
                    "inside_tamil_nadu": True,
                    "source": "DISTRICT_HQ_FALLBACK",
                    "warnings": warnings,
                    "candidates": candidates,
                }

        warnings.append("Ambiguous address in Tamil Nadu; defaulted to Chennai operational centroid. Pin confirmation required.")
        return {
            "latitude": 13.0827,
            "longitude": 80.2707,
            "formatted_address": f"{address.strip() or 'Tamil Nadu'}, Tamil Nadu",
            "locality": "Chennai Central",
            "city": city or "Chennai",
            "district": "Chennai",
            "pincode": pin_clean or "600001",
            "confidence": 0.42,
            "requires_confirmation": True,
            "inside_tamil_nadu": True,
            "source": "LOW_CONFIDENCE_FALLBACK",
            "warnings": warnings,
            "candidates": candidates,
        }

    @classmethod
    def reverse_geocode(cls, lat: float, lng: float, db: Optional[Session] = None) -> Dict[str, Any]:
        """Reverse-geocode WGS84 pin coordinates to Tamil Nadu locality, district, and PIN."""
        lat, lng = validate_lat_lng(lat, lng, "Pin coordinate")
        inside = point_in_tamil_nadu(lat, lng)
        if not inside:
            return {
                "latitude": round(lat, 6),
                "longitude": round(lng, 6),
                "formatted_address": f"Coordinates ({lat:.5f}, {lng:.5f}) - Outside Tamil Nadu",
                "locality": "",
                "city": "",
                "district": None,
                "state": "Outside Tamil Nadu",
                "pincode": None,
                "confidence": 0.15,
                "requires_confirmation": True,
                "inside_tamil_nadu": False,
                "source": "TN_BOUNDARY_GUARD",
                "warnings": ["Selected pin lies outside the Tamil Nadu operational boundary."],
            }

        best_loc: Optional[TNLocality] = None
        best_loc_dist = float("inf")
        for loc in TN_LOCALITIES:
            d = haversine_km(lat, lng, loc.latitude, loc.longitude)
            if d < best_loc_dist:
                best_loc_dist = d
                best_loc = loc

        # Prioritize verified GeoJSON polygon classification before nearest HQ fallback
        poly_district = resolve_tamil_nadu_district(lat=lat, lng=lng, db=db)
        nearest_hq_name = poly_district or "Chennai"
        hq_dist = float("inf")
        for dname, dlat, dlng in _get_district_points():
            if dname == nearest_hq_name:
                hq_dist = haversine_km(lat, lng, dlat, dlng)
                break

        warnings: List[str] = []
        if best_loc is not None and best_loc_dist <= 12.0:
            resolved_loc_district = poly_district or best_loc.district
            confidence = round(max(0.72, 0.98 - (best_loc_dist * 0.02)), 2)
            return {
                "latitude": round(lat, 6),
                "longitude": round(lng, 6),
                "formatted_address": f"{best_loc.name}, {best_loc.city}, {resolved_loc_district} District, Tamil Nadu - {best_loc.pincode}",
                "locality": best_loc.name,
                "city": best_loc.city,
                "district": resolved_loc_district,
                "state": "Tamil Nadu",
                "pincode": best_loc.pincode,
                "confidence": confidence,
                "requires_confirmation": confidence < cls.LOW_CONFIDENCE_THRESHOLD,
                "inside_tamil_nadu": True,
                "source": "TN_LOCALITY_REVERSE",
                "warnings": warnings,
            }

        if db is not None:
            branches = db.query(Branch).filter(Branch.is_active == True, Branch.latitude.isnot(None)).all()
            closest_b = None
            closest_b_dist = float("inf")
            for b in branches:
                d = haversine_km(lat, lng, float(b.latitude), float(b.longitude))
                if d < closest_b_dist:
                    closest_b_dist = d
                    closest_b = b
            if closest_b is not None and closest_b_dist <= 20.0:
                confidence = round(max(0.70, 0.90 - closest_b_dist * 0.01), 2)
                dist_name = poly_district or closest_b.district or nearest_hq_name
                return {
                    "latitude": round(lat, 6),
                    "longitude": round(lng, 6),
                    "formatted_address": f"Near {closest_b.branch_name}, {closest_b.city}, {dist_name} District, Tamil Nadu - {closest_b.pincode}",
                    "locality": closest_b.city,
                    "city": closest_b.city,
                    "district": dist_name,
                    "state": "Tamil Nadu",
                    "pincode": closest_b.pincode,
                    "confidence": confidence,
                    "requires_confirmation": confidence < cls.LOW_CONFIDENCE_THRESHOLD,
                    "inside_tamil_nadu": True,
                    "source": "BRANCH_PROXIMITY_REVERSE",
                    "warnings": warnings,
                }

        confidence = 0.66 if hq_dist > 15.0 else 0.80
        if confidence < cls.LOW_CONFIDENCE_THRESHOLD:
            warnings.append("Rural/outskirts coordinates detected. Please confirm exact street address before booking.")
        return {
            "latitude": round(lat, 6),
            "longitude": round(lng, 6),
            "formatted_address": f"Zone near {nearest_hq_name}, {nearest_hq_name} District, Tamil Nadu",
            "locality": nearest_hq_name,
            "city": nearest_hq_name,
            "district": nearest_hq_name,
            "state": "Tamil Nadu",
            "pincode": None,
            "confidence": confidence,
            "requires_confirmation": confidence < cls.LOW_CONFIDENCE_THRESHOLD,
            "inside_tamil_nadu": True,
            "source": "DISTRICT_HQ_REVERSE",
            "warnings": warnings,
        }

    @classmethod
    def list_prototype_localities(cls, district_code: str = "VIRUDHUNAGAR") -> List[Dict[str, Any]]:
        """Return verified prototype localities for a district (11 verified towns/villages for Virudhunagar)."""
        import json
        from pathlib import Path

        clean = (district_code or "VIRUDHUNAGAR").strip().upper()
        if clean == "VIRUDHUNAGAR":
            p = Path(__file__).resolve().parents[2] / "data" / "virudhunagar_localities.json"
            if p.exists():
                return json.loads(p.read_text(encoding="utf-8"))
        return [
            {
                "name": loc.name,
                "lat": loc.latitude,
                "lng": loc.longitude,
                "postcode": loc.pincode,
                "place": "town",
                "in_polygon": True,
            }
            for loc in TN_LOCALITIES
            if loc.district.strip().upper() == clean
        ]
