"""Unit tests for GPFD fairness scoring, deterministic tie-breaking, and geospatial eligibility filtering."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

import pytest

from app.core.security import get_password_hash
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence
from app.models.enums import OperatingStatus, ParcelStatus, ServiceType, UserRole, VehicleStatus, VehicleType
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.gpfd.presence_service import AgentPresenceService
from app.services.gpfd.scoring import (
    compute_road_etas_for_candidates,
    score_candidates_gpfd,
    validate_and_normalize_weights,
)


def test_weight_validation_and_normalization():
    w = validate_and_normalize_weights(0.4, 0.3, 0.2, 0.1)
    assert pytest.approx(sum(w), rel=1e-4) == 1.0

    # Non-normalized positive weights scale cleanly
    scaled = validate_and_normalize_weights(40, 30, 20, 10)
    assert scaled == (0.4, 0.3, 0.2, 0.1)

    with pytest.raises(ValueError):
        validate_and_normalize_weights(-0.1, 0.5, 0.3, 0.3)

    with pytest.raises(ValueError):
        validate_and_normalize_weights(0.0, 0.0, 0.0, 0.0)


def test_gpfd_scoring_components_and_deterministic_tie_breaking():
    now = datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc)
    # Candidate A and B have identical metrics except idle duration & assignment history
    cand_a = {
        "agent_user_id": 101,
        "agent_name": "Agent LowID ShortWait",
        "pickup_eta_seconds": 300.0,
        "is_degraded_estimate": False,
        "active_assignments": 1,
        "vehicle_utilization": 0.2,
        "idle_seconds": 600.0,
        "recent_available_seconds": 14400.0,
        "recent_confirmed_assignments": 2,
        "last_confirmed_assignment_at": now - timedelta(hours=1),
    }
    cand_b = {
        "agent_user_id": 202,
        "agent_name": "Agent HighID IdleZero",
        "pickup_eta_seconds": 240.0,
        "is_degraded_estimate": False,
        "active_assignments": 0,
        "vehicle_utilization": 0.1,
        "idle_seconds": 2400.0,
        "recent_available_seconds": 14400.0,
        "recent_confirmed_assignments": 0,
        "last_confirmed_assignment_at": None,
    }
    ranked = score_candidates_gpfd([cand_a, cand_b], dispatch_request_id=77, policy_version=1)
    assert ranked[0]["agent_user_id"] == 202
    assert 0.0 <= ranked[0]["eta_score"] <= 100.0
    assert 0.0 <= ranked[0]["workload_score"] <= 100.0
    assert 0.0 <= ranked[0]["idle_score"] <= 100.0
    assert 0.0 <= ranked[0]["fairness_score"] <= 100.0
    assert 0.0 <= ranked[0]["decision_score"] <= 100.0

    # Exact score tie: Agent 303 waited longer than Agent 101 -> 303 wins even though 101 < 303
    tie_1 = dict(cand_a, agent_user_id=101, idle_seconds=900.0, recent_confirmed_assignments=1)
    tie_2 = dict(cand_a, agent_user_id=303, idle_seconds=1200.0, recent_confirmed_assignments=1)
    tie_ranked = score_candidates_gpfd(
        [tie_1, tie_2],
        dispatch_request_id=88,
        eta_weight=1.0,
        workload_weight=0.0,
        idle_weight=0.0,
        fairness_weight=0.0,
    )
    assert tie_ranked[0]["decision_score"] == tie_ranked[1]["decision_score"]
    assert tie_ranked[0]["agent_user_id"] == 303


def test_osrm_unavailable_marks_degraded_estimate():
    class FailingOSRM:
        def compute_distance_duration_matrix(self, pts):
            return None

    cands = [{"agent_user_id": 1, "latitude": 13.0827, "longitude": 80.2707, "vehicle_type": "BIKE"}]
    etas, src = compute_road_etas_for_candidates(13.0850, 80.2750, cands, osrm_adapter=FailingOSRM())
    assert src == "PROXIMITY_DEGRADED"
    assert etas[1]["is_degraded_estimate"] is True
    assert etas[1]["eta_source"] == "PROXIMITY_DEGRADED"


def test_geospatial_boundary_1000m_and_eligibility_filters(db_session):
    uid = uuid.uuid4().hex[:6].upper()
    org = Organization(
        name=f"GPFD Geo Courier {uid}",
        code=f"GPFD-{uid}",
        contact_email=f"geo_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    other_org = Organization(
        name=f"Other Carrier {uid}",
        code=f"OTH-{uid}",
        contact_email=f"oth_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    db_session.add_all([org, other_org])
    db_session.flush()

    br = Branch(
        organization_id=org.id,
        branch_code=f"CHN-{uid}",
        branch_name=f"Chennai Central {uid}",
        address="10 Anna Salai",
        pincode="600002",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"br_{uid.lower()}@logiflows.in",
        contact_phone="9840011223",
        latitude=13.0827,
        longitude=80.2707,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    other_br = Branch(
        organization_id=other_org.id,
        branch_code=f"OTHBR-{uid}",
        branch_name=f"Other Branch {uid}",
        address="20 Mount Rd",
        pincode="600002",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"obr_{uid.lower()}@logiflows.in",
        contact_phone="9840011224",
        latitude=13.0827,
        longitude=80.2707,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add_all([br, other_br])
    db_session.flush()

    pickup_lat, pickup_lng = 13.0827, 80.2707
    # ~0.008993 deg lat = 1000m; 0.0045 = ~500m; 0.0095 = ~1056m (> 1km)
    now = datetime.now(timezone.utc)

    def make_agent(tag: str, org_id: int, branch_id: int, lat: float, lng: float, state: str = "AVAILABLE", acc: float = 12.0, age_s: int = 10, max_wt: float = 50.0, veh_stat=VehicleStatus.AVAILABLE):
        u = User(
            email=f"ag_{tag}_{uid.lower()}@logiflows.in",
            hashed_password=get_password_hash("Pass@1234"),
            full_name=f"Agent {tag}",
            role=UserRole.DELIVERY_AGENT,
            organization_id=org_id,
            branch_id=branch_id,
            is_active=True,
        )
        db_session.add(u)
        db_session.flush()
        v = Vehicle(
            organization_id=org_id,
            branch_id=branch_id,
            vehicle_number=f"TN01{tag[:3].upper()}{uid[:3]}",
            vehicle_type=VehicleType.BIKE,
            max_weight_kg=max_wt,
            status=veh_stat,
            is_active=True,
        )
        db_session.add(v)
        db_session.flush()
        p = AgentPresence(
            organization_id=org_id,
            user_id=u.id,
            branch_id=branch_id,
            vehicle_id=v.id,
            is_online=(state != "OFFLINE"),
            is_available=(state == "AVAILABLE"),
            availability_state=state,
            current_latitude=lat,
            current_longitude=lng,
            gps_accuracy_m=acc,
            last_gps_at=now - timedelta(seconds=age_s),
            last_heartbeat_at=now,
            available_since_at=now - timedelta(minutes=10),
        )
        db_session.add(p)
        return u

    a_500m = make_agent("500", org.id, br.id, pickup_lat + 0.0045, pickup_lng)
    a_beyond_1km = make_agent("1060", org.id, br.id, pickup_lat + 0.0096, pickup_lng)
    make_agent("STALE", org.id, br.id, pickup_lat + 0.002, pickup_lng, age_s=180)
    make_agent("POOR", org.id, br.id, pickup_lat + 0.002, pickup_lng, acc=95.0)
    make_agent("OFF", org.id, br.id, pickup_lat + 0.002, pickup_lng, state="OFFLINE")
    make_agent("MAINT", org.id, br.id, pickup_lat + 0.002, pickup_lng, veh_stat=VehicleStatus.MAINTENANCE)
    make_agent("SMALLV", org.id, br.id, pickup_lat + 0.002, pickup_lng, max_wt=2.0)
    make_agent("OTH", other_org.id, other_br.id, pickup_lat + 0.001, pickup_lng)

    parcel = Parcel(
        tracking_number=f"LF-GEO-{uid}",
        origin_branch_id=br.id,
        dest_branch_id=br.id,
        booking_organization_id=org.id,
        sender_name="Geo Sender",
        sender_phone="9840011111",
        sender_address="12 Mount Road",
        sender_city="Chennai",
        sender_state="Tamil Nadu",
        sender_pincode="600002",
        receiver_name="Geo Receiver",
        receiver_phone="9840022222",
        receiver_address="34 Adyar",
        receiver_city="Chennai",
        receiver_state="Tamil Nadu",
        receiver_pincode="600020",
        origin_latitude=pickup_lat,
        origin_longitude=pickup_lng,
        weight_kg=5.0,
        length_cm=20,
        width_cm=15,
        height_cm=10,
        volumetric_weight_kg=0.6,
        total_charge=120.0,
        delivery_status=ParcelStatus.BOOKED,
        location_confirmed=True,
    )
    db_session.add(parcel)
    db_session.commit()

    # 1 km radius: ONLY a_500m matches (stale, poor GPS, offline, maintenance, capacity, cross-org, >1km excluded!)
    res_1km = AgentPresenceService.discover_eligible_candidates(
        db=db_session,
        parcel=parcel,
        pickup_lat=pickup_lat,
        pickup_lng=pickup_lng,
        radius_meters=1000,
        organization_id=org.id,
        origin_branch_id=br.id,
        max_gps_age_seconds=60,
        max_gps_accuracy_meters=50.0,
        now_utc=now,
    )
    ids_1km = [c["agent_user_id"] for c in res_1km["candidates"]]
    assert ids_1km == [a_500m.id]

    # 2 km radius expansion includes a_beyond_1km (~1067m)
    res_2km = AgentPresenceService.discover_eligible_candidates(
        db=db_session,
        parcel=parcel,
        pickup_lat=pickup_lat,
        pickup_lng=pickup_lng,
        radius_meters=2000,
        organization_id=org.id,
        origin_branch_id=br.id,
        max_gps_age_seconds=60,
        max_gps_accuracy_meters=50.0,
        now_utc=now,
    )
    ids_2km = {c["agent_user_id"] for c in res_2km["candidates"]}
    assert ids_2km == {a_500m.id, a_beyond_1km.id}
