"""38-district Tamil Nadu service areas and nearest origin branch selection engine."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence, ServiceArea
from app.models.enums import OperatingStatus, ParcelStatus
from app.models.parcel import Parcel
from app.services.geography_service import (
    _get_district_points,
    is_valid_tn_pincode,
    point_in_tamil_nadu,
    resolve_tamil_nadu_district,
)
from app.services.routing.local import estimate_road_distance_km, haversine_km

DISTRICT_DEFAULT_PINCODES: Dict[str, str] = {
    "Ariyalur": "621704",
    "Chengalpattu": "603001",
    "Chennai": "600001",
    "Coimbatore": "641001",
    "Cuddalore": "607001",
    "Dharmapuri": "636701",
    "Dindigul": "624001",
    "Erode": "638001",
    "Kallakurichi": "606202",
    "Kanchipuram": "631501",
    "Kanyakumari": "629001",
    "Karur": "639001",
    "Krishnagiri": "635001",
    "Madurai": "625001",
    "Mayiladuthurai": "609001",
    "Nagapattinam": "611001",
    "Namakkal": "637001",
    "Nilgiris": "643001",
    "Perambalur": "621212",
    "Pudukkottai": "622001",
    "Ramanathapuram": "623501",
    "Ranipet": "632401",
    "Salem": "636001",
    "Sivaganga": "630561",
    "Tenkasi": "627811",
    "Thanjavur": "613001",
    "Theni": "625531",
    "Thoothukudi": "628001",
    "Tiruchirappalli": "620001",
    "Tirunelveli": "627001",
    "Tirupattur": "635601",
    "Tiruppur": "641601",
    "Tiruvallur": "602001",
    "Tiruvannamalai": "606601",
    "Tiruvarur": "610001",
    "Vellore": "632001",
    "Viluppuram": "605602",
    "Virudhunagar": "626001",
}


def _parse_operating_hours(hours_str: Optional[str]) -> Tuple[int, int]:
    """Parse HH:MM-HH:MM string into (start_minute, end_minute)."""
    try:
        raw = (hours_str or "08:00-22:00").strip()
        start_s, end_s = raw.split("-")
        sh, sm = [int(x) for x in start_s.strip().split(":")]
        eh, em = [int(x) for x in end_s.strip().split(":")]
        return sh * 60 + sm, eh * 60 + em
    except Exception:
        return 8 * 60, 22 * 60


def _is_branch_open_now(branch: Branch, now_utc: Optional[datetime] = None) -> bool:
    """Check whether branch operating_hours covers current IST time (UTC+05:30)."""
    utc_ref = now_utc or datetime.now(timezone.utc)
    ist = utc_ref + timedelta(hours=5, minutes=30)
    cur_min = ist.hour * 60 + ist.minute
    start_min, end_min = _parse_operating_hours(branch.operating_hours)
    if end_min < start_min:
        return cur_min >= start_min or cur_min <= end_min
    return start_min <= cur_min <= end_min


class ServiceAreaService:
    """Manages all 38 Tamil Nadu service areas and feasibility-aware nearest branch selection."""

    DEFAULT_BRANCH_QUEUE_LIMIT = 200

    @classmethod
    def ensure_38_district_service_areas(
        cls,
        db: Session,
        organization_id: int,
    ) -> List[ServiceArea]:
        """Ensure ServiceArea coverage rows exist for all 38 Tamil Nadu districts for an organization."""
        existing = (
            db.query(ServiceArea)
            .filter(ServiceArea.organization_id == organization_id)
            .all()
        )
        by_district = {sa.district.lower(): sa for sa in existing}
        if len(by_district) >= 38:
            return existing

        hubs = (
            db.query(Branch)
            .filter(
                Branch.organization_id == organization_id,
                Branch.is_active == True,
                Branch.is_hub == True,
                Branch.latitude.isnot(None),
                Branch.longitude.isnot(None),
            )
            .all()
        )
        if not hubs:
            hubs = (
                db.query(Branch)
                .filter(
                    Branch.organization_id == organization_id,
                    Branch.is_active == True,
                    Branch.latitude.isnot(None),
                    Branch.longitude.isnot(None),
                )
                .all()
            )
        if not hubs:
            # Cross-org fallback regional hubs when org only operates spoke branches
            hubs = (
                db.query(Branch)
                .filter(
                    Branch.is_active == True,
                    Branch.is_hub == True,
                    Branch.latitude.isnot(None),
                    Branch.longitude.isnot(None),
                )
                .all()
            )

        created_any = False
        for dname, dlat, dlng in _get_district_points():
            if dname.lower() in by_district:
                continue
            ranked_hubs = sorted(
                hubs,
                key=lambda h: haversine_km(dlat, dlng, float(h.latitude), float(h.longitude)),
            )
            primary_hub_id = ranked_hubs[0].id if len(ranked_hubs) >= 1 else None
            fallback_hub_id = ranked_hubs[1].id if len(ranked_hubs) >= 2 else primary_hub_id
            row = ServiceArea(
                organization_id=organization_id,
                district=dname,
                city=dname,
                pincode=DISTRICT_DEFAULT_PINCODES.get(dname, "600001"),
                primary_hub_id=primary_hub_id,
                fallback_hub_id=fallback_hub_id,
                is_serviceable=True,
                service_radius_km=35.0,
            )
            db.add(row)
            created_any = True

        if created_any:
            db.commit()
        return (
            db.query(ServiceArea)
            .filter(ServiceArea.organization_id == organization_id)
            .order_by(ServiceArea.district.asc())
            .all()
        )

    @classmethod
    def select_nearest_branch(
        cls,
        db: Session,
        organization_id: int,
        sender_lat: float,
        sender_lng: float,
        pincode: Optional[str] = None,
        district: Optional[str] = None,
        agent_lat: Optional[float] = None,
        agent_lng: Optional[float] = None,
        weight_kg: float = 1.0,
        enforce_operating_hours: bool = False,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Select the best feasible origin branch optimizing Agent -> Sender -> Branch road time
        while enforcing serviceability, active status, capacity, and optional operating hours.
        """
        if not point_in_tamil_nadu(sender_lat, sender_lng):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unserviceable pickup coordinates: point is outside Tamil Nadu boundary.",
            )

        from app.services.regional_service import RegionalActivationService

        reg_chk = RegionalActivationService.validate_point_serviceable(
            db, sender_lat, sender_lng, role_label="Pickup location"
        )
        if not reg_chk["serviceable"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=reg_chk["message_en"],
            )

        clean_pin = (pincode or "").strip()
        if clean_pin and not is_valid_tn_pincode(clean_pin):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unserviceable PIN code '{clean_pin}': must be a valid Tamil Nadu PIN (600xxx-643xxx).",
            )

        service_areas = cls.ensure_38_district_service_areas(db, organization_id)
        resolved_district = district or resolve_tamil_nadu_district(lat=sender_lat, lng=sender_lng)
        matched_sa = next(
            (sa for sa in service_areas if resolved_district and sa.district.lower() == resolved_district.lower()),
            None,
        )

        # Check explicit unserviceable district flag
        if matched_sa and not matched_sa.is_serviceable:
            if matched_sa.fallback_hub_id:
                fb_hub = db.query(Branch).filter(
                    Branch.id == matched_sa.fallback_hub_id,
                    Branch.is_active == True,
                    Branch.operating_status == OperatingStatus.ACTIVE,
                ).first()
                if not fb_hub:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=matched_sa.unavailable_reason
                        or f"Service temporarily unavailable in {matched_sa.district} district.",
                    )
            else:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=matched_sa.unavailable_reason
                    or f"Service temporarily unavailable in {matched_sa.district} district.",
                )

        branches = (
            db.query(Branch)
            .filter(
                Branch.organization_id == organization_id,
                Branch.is_active == True,
                Branch.latitude.isnot(None),
                Branch.longitude.isnot(None),
            )
            .all()
        )
        if not branches:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No branches found for this courier organization.",
            )

        # Infer nearest online agent location if not explicitly passed
        ref_agent_lat, ref_agent_lng = agent_lat, agent_lng
        if ref_agent_lat is None or ref_agent_lng is None:
            agents = (
                db.query(AgentPresence)
                .filter(
                    AgentPresence.organization_id == organization_id,
                    AgentPresence.is_online == True,
                    AgentPresence.is_available == True,
                    AgentPresence.current_latitude.isnot(None),
                    AgentPresence.current_longitude.isnot(None),
                )
                .all()
            )
            if agents:
                nearest_agent = min(
                    agents,
                    key=lambda a: haversine_km(sender_lat, sender_lng, float(a.current_latitude), float(a.current_longitude)),
                )
                ref_agent_lat = float(nearest_agent.current_latitude)
                ref_agent_lng = float(nearest_agent.current_longitude)

        active_statuses = [
            ParcelStatus.BOOKED,
            ParcelStatus.PICKUP_SCHEDULED,
            ParcelStatus.PICKED_UP,
            ParcelStatus.AT_ORIGIN_BRANCH,
            ParcelStatus.IN_TRANSIT,
        ]
        candidates_eval: List[Dict[str, Any]] = []
        feasible: List[Tuple[Tuple[int, float, float], Branch, Dict[str, Any]]] = []
        skipped_reasons: List[str] = []

        for b in branches:
            blat, blng = float(b.latitude), float(b.longitude)
            sender_to_branch_km = round(estimate_road_distance_km(sender_lat, sender_lng, blat, blng), 2)
            sender_to_branch_min = round((sender_to_branch_km / 32.0) * 60.0, 1)

            agent_to_sender_km = 0.0
            agent_to_sender_min = 0.0
            if ref_agent_lat is not None and ref_agent_lng is not None:
                agent_to_sender_km = round(estimate_road_distance_km(ref_agent_lat, ref_agent_lng, sender_lat, sender_lng), 2)
                agent_to_sender_min = round((agent_to_sender_km / 28.0) * 60.0, 1)

            total_journey_min = round(agent_to_sender_min + sender_to_branch_min, 1)

            # Active branch workload & capacity
            active_count = (
                db.query(Parcel.id)
                .filter(
                    Parcel.origin_branch_id == b.id,
                    Parcel.delivery_status.in_(active_statuses),
                )
                .count()
            )
            capacity_limit = int(max(20.0, float(b.handling_capacity_kg or 5000.0) / 25.0))
            capacity_ratio = round(active_count / max(1, capacity_limit), 3)
            over_capacity = active_count >= capacity_limit

            # PIN serviceability preference (if branch explicitly restricts serviceable_pincodes)
            pin_match = True
            if clean_pin and b.serviceable_pincodes:
                allowed = [p.strip() for p in b.serviceable_pincodes.split(",") if p.strip()]
                if allowed and clean_pin not in allowed and not any(clean_pin.startswith(p[:3]) for p in allowed if len(p) >= 3):
                    pin_match = False

            is_open = _is_branch_open_now(b, now_utc=now_utc)
            inactive = b.operating_status != OperatingStatus.ACTIVE

            eligible = not inactive and not over_capacity and (is_open or not enforce_operating_hours)
            rejection_reason = None
            if inactive:
                rejection_reason = f"Branch '{b.branch_name}' status is {b.operating_status.value}"
            elif over_capacity:
                rejection_reason = f"Branch '{b.branch_name}' at capacity ({active_count}/{capacity_limit})"
            elif enforce_operating_hours and not is_open:
                rejection_reason = f"Branch '{b.branch_name}' closed outside hours ({b.operating_hours})"

            if rejection_reason:
                skipped_reasons.append(rejection_reason)

            item = {
                "branch_id": b.id,
                "branch_code": b.branch_code,
                "branch_name": b.branch_name,
                "city": b.city,
                "district": b.district,
                "is_hub": b.is_hub,
                "operating_status": b.operating_status.value,
                "is_open_now": is_open,
                "operating_hours": b.operating_hours,
                "active_parcel_count": active_count,
                "capacity_limit": capacity_limit,
                "capacity_ratio": capacity_ratio,
                "pin_matched": pin_match,
                "sender_to_branch_km": sender_to_branch_km,
                "sender_to_branch_min": sender_to_branch_min,
                "agent_to_sender_km": agent_to_sender_km,
                "total_journey_min": total_journey_min,
                "eligible": eligible,
                "exclusion_reason": rejection_reason,
            }
            candidates_eval.append(item)
            if eligible:
                # Prefer matched PIN / same district, then minimal total journey time + light capacity penalty
                rank_key = (
                    0 if pin_match else 1,
                    round(total_journey_min + (capacity_ratio * 8.0), 2),
                    sender_to_branch_km,
                )
                feasible.append((rank_key, b, item))

        if not feasible:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No feasible serviceable branch available for this pickup right now: " + "; ".join(skipped_reasons[:3]),
            )

        feasible.sort(key=lambda tup: tup[0])
        _, chosen_branch, chosen_meta = feasible[0]
        candidates_eval.sort(key=lambda x: (0 if x["eligible"] else 1, x["total_journey_min"]))

        reason_parts = [
            f"Selected {chosen_branch.branch_name} ({chosen_branch.city}) as optimal origin branch",
            f"({chosen_meta['sender_to_branch_km']} km from sender, {chosen_meta['total_journey_min']} min total Agent->Sender->Branch ETA)",
        ]
        # Note if closest physical branch was bypassed
        closest_physical = min(candidates_eval, key=lambda x: x["sender_to_branch_km"])
        if closest_physical["branch_id"] != chosen_branch.id and closest_physical["exclusion_reason"]:
            reason_parts.append(f"Bypassed closer branch because: {closest_physical['exclusion_reason']}.")

        return {
            "selected_branch": chosen_branch,
            "selected_branch_id": chosen_branch.id,
            "selected_branch_name": chosen_branch.branch_name,
            "resolved_district": resolved_district,
            "service_area_status": "SERVICEABLE" if (not matched_sa or matched_sa.is_serviceable) else "FALLBACK_HUB",
            "selection_reason": " ".join(reason_parts),
            "candidates": candidates_eval[:8],
        }
