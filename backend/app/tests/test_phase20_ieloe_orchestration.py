"""Phase 20 IELOE Comprehensive Verification Suite (Scenarios A-J, Solvers, OTP, FFD Batches, Multi-Stop, RTO, RBAC)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import pytest

from app.core.security import create_access_token, get_password_hash
from app.models.auto_dispatch import DispatchOffer, DispatchRequest
from app.models.dispatch_network import HubInventory, ShipmentJourney, ShipmentLeg
from app.models.enums import ParcelStatus, ServiceType, UserRole, VehicleStatus, VehicleType
from app.models.lifecycle import OperationalException
from app.models.linehaul import DispatchBatch
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.region import GeoDistrict, OrganizationServiceRegion
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.batch_consolidation_service import BatchConsolidationService
from app.services.gpfd.dispatch_service import DispatchService
from app.services.gpfd.scoring import evaluate_route_insertion_detour
from app.services.hub_orchestration_service import (
    HubOrchestrationService,
    compute_sortation_bin_code,
)
from app.services.journey_service import JourneyService
from app.services.pickup_otp_service import MAX_PICKUP_OTP_ATTEMPTS, PickupOtpService
from app.services.platform_worker import PlatformWorker
from app.services.regional_service import RegionalActivationService
from app.services.reverse_logistics_service import ReverseLogisticsService
from app.services.routing.graph_solvers import (
    CorridorEdge,
    CorridorNode,
    HubGraphEdge,
    VolumetricParcelItem,
    VolumetricVehicleSpec,
    earliest_arrival_hub_route,
    pack_volumetric_ffd,
    select_best_fit_vehicle,
    yens_k_shortest_paths,
)
from app.services.virudhunagar_seed import seed_virudhunagar_8hub_topology
from app.utils.qr_security import generate_secure_qr_payload


@pytest.fixture(autouse=True)
def _reset_ieloe_region_policy(db_session):
    yield
    db_session.rollback()
    from app.models.region import RegionActivationPolicy

    pol = db_session.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
    if pol:
        pol.enforcement_enabled = False
        pol.allow_inter_district_shipments = True
        db_session.commit()


def _create_org_with_8_hubs(db_session, suffix: str):
    RegionalActivationService.ensure_master_geography(
        db_session, activate_districts=["VIRUDHUNAGAR"], include_inactive_tn=True
    )
    org = Organization(
        name=f"IELOE Test Org {suffix}",
        code=f"IELOE-{suffix}",
        contact_email=f"ops-{suffix}@ieloe.example",
        contact_phone="+91-4562-220001",
        address="Virudhunagar Logistics Corridor, TN",
        is_active=True,
        serviceable_districts="Virudhunagar",
    )
    db_session.add(org)
    db_session.flush()
    hubs = seed_virudhunagar_8hub_topology(db_session, org.id)
    vnr = db_session.query(GeoDistrict).filter(GeoDistrict.code == "VIRUDHUNAGAR").first()
    if vnr:
        db_session.add(
            OrganizationServiceRegion(
                organization_id=org.id,
                district_id=vnr.id,
                is_active=True,
                allow_pickup=True,
                allow_delivery=True,
            )
        )
    RegionalActivationService.ensure_policy(
        db_session,
        deployment_profile="virudhunagar_prototype",
        active_districts=["VIRUDHUNAGAR"],
        allow_inter_district=False,
        enforcement_enabled=True,
    )
    pw = get_password_hash("Logi@123", rounds=4)
    mgr = User(
        email=f"mgr-{suffix}@ieloe.example",
        hashed_password=pw,
        full_name=f"Manager {suffix}",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=hubs["VNR-HUB"].id,
        is_active=True,
        email_verified=True,
    )
    drv = User(
        email=f"drv-{suffix}@ieloe.example",
        hashed_password=pw,
        full_name=f"Linehaul Driver {suffix}",
        role=UserRole.DELIVERY_AGENT,
        designation="Linehaul Truck Driver",
        organization_id=org.id,
        branch_id=hubs["VNR-HUB"].id,
        is_active=True,
        email_verified=True,
    )
    cust = User(
        email=f"cust-{suffix}@ieloe.example",
        hashed_password=pw,
        full_name=f"Customer {suffix}",
        role=UserRole.CUSTOMER,
        is_active=True,
        email_verified=True,
    )
    db_session.add_all([mgr, drv, cust])
    db_session.flush()

    van = Vehicle(
        organization_id=org.id,
        branch_id=hubs["VNR-HUB"].id,
        vehicle_number=f"TN-67-VAN-{suffix}",
        vehicle_type=VehicleType.VAN,
        max_weight_kg=600.0,
        max_volume_cbm=4.5,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=drv.id,
        is_active=True,
    )
    truck = Vehicle(
        organization_id=org.id,
        branch_id=hubs["SVK-HUB"].id,
        vehicle_number=f"TN-67-TRK-{suffix}",
        vehicle_type=VehicleType.TRUCK,
        max_weight_kg=1800.0,
        max_volume_cbm=14.0,
        status=VehicleStatus.AVAILABLE,
        is_active=True,
    )
    db_session.add_all([van, truck])
    db_session.commit()
    return org, hubs, mgr, drv, cust, van, truck


def _auth_hdr(user: User) -> dict:
    tok = create_access_token(subject=user.id, role=user.role.value)
    return {"Authorization": f"Bearer {tok}"}


def test_solver_yens_earliest_arrival_volumetric_ffd_and_detour():
    # 1. Yen's K-shortest loopless paths
    nodes = {
        "A": CorridorNode("A", "Virudhunagar", 9.5851, 77.9553),
        "B": CorridorNode("B", "Sivakasi", 9.45, 77.8),
        "C": CorridorNode("C", "Sattur", 9.3547, 77.9167),
        "D": CorridorNode("D", "Rajapalayam", 9.4519, 77.5535),
    }
    adj = {
        "A": [CorridorEdge("A", "B", 23.0, 34.0), CorridorEdge("A", "C", 28.0, 38.0)],
        "B": [CorridorEdge("B", "D", 29.0, 42.0), CorridorEdge("B", "C", 20.0, 30.0)],
        "C": [CorridorEdge("C", "B", 20.0, 30.0), CorridorEdge("C", "D", 45.0, 62.0)],
        "D": [],
    }
    paths = yens_k_shortest_paths(nodes, adj, "A", "D", k=3)
    assert len(paths) == 3
    assert paths[0].path_ids == ["A", "B", "D"]
    assert paths[0].total_distance_km <= paths[1].total_distance_km <= paths[2].total_distance_km

    # 2. Schedule-aware earliest-arrival hub graph (Model A, B, C)
    ready = datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc)
    same = earliest_arrival_hub_route([], 1, 1, ready_at=ready)
    assert same.model_type == "SAME_HUB" and same.hops == []

    edges = [
        HubGraphEdge(1, 2, 23.0, 30.0, 290.0, 15.0, ("07:30", "11:30")),
        HubGraphEdge(2, 3, 29.0, 40.0, 340.0, 15.0, ("09:00", "14:00")),
        HubGraphEdge(1, 3, 62.0, 95.0, 750.0, 20.0, ("15:00",)),
    ]
    direct = earliest_arrival_hub_route(edges, 1, 2, ready_at=ready)
    assert direct.model_type == "DIRECT_HUB_TO_HUB"
    assert len(direct.hops) == 1

    multihop = earliest_arrival_hub_route(edges, 1, 3, ready_at=ready)
    assert multihop.model_type == "MULTI_HOP_REGIONAL"
    assert multihop.hop_hub_ids == [1, 2, 3]

    # 3. Volumetric FFD + Best-fit vehicle
    items = [
        VolumetricParcelItem(1, "P1", 120.0, 1.5, 2, 2, "EXPRESS"),
        VolumetricParcelItem(2, "P2", 180.0, 2.2, 2, 2, "NORMAL"),
        VolumetricParcelItem(3, "P3", 450.0, 3.0, 2, 2, "NORMAL"),  # forces split batch at 500kg / 4cbm
    ]
    batches, unass = pack_volumetric_ffd(items, max_weight_kg=500.0, max_volume_cbm=4.0)
    assert not unass
    assert len(batches) == 2

    best_v = select_best_fit_vehicle(
        [
            VolumetricVehicleSpec(10, "TRK-BIG", VehicleType.TRUCK, 1800.0, 14.0),
            VolumetricVehicleSpec(11, "VAN-SML", VehicleType.VAN, 600.0, 4.5),
        ],
        required_weight_kg=300.0,
        required_volume_cbm=3.7,
    )
    assert best_v is not None and best_v.vehicle_id == 11

    # 4. Level-1 greedy route insertion detour check
    detour = evaluate_route_insertion_detour(
        [(9.5851, 77.9553), (9.4500, 77.8000)],
        candidate_lat=9.5150,
        candidate_lng=77.8750,
        max_detour_km=6.0,
    )
    assert detour["feasible"] is True
    assert detour["insert_index"] == 1


def test_scenarios_a_b_c_booking_models_and_pickup_otp(db_session, client):
    org, hubs, mgr, drv, cust, van, truck = _create_org_with_8_hubs(db_session, "ABC")

    # Scenario A: Same-hub local parcel skips middle-mile completely
    r_same = client.post(
        "/api/v1/parcels",
        headers=_auth_hdr(cust),
        json={
            "origin_branch_id": hubs["VNR-HUB"].id,
            "dest_branch_id": hubs["VNR-HUB"].id,
            "sender_name": "Arun VNR",
            "sender_phone": "9876543210",
            "sender_address": "12 Madurai Main Rd, Virudhunagar",
            "sender_city": "Virudhunagar",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "626001",
            "origin_latitude": 9.5851,
            "origin_longitude": 77.9553,
            "receiver_name": "Selvam VNR",
            "receiver_phone": "9876543211",
            "receiver_address": "48 Railway Colony, Virudhunagar",
            "receiver_city": "Virudhunagar",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "626001",
            "dest_latitude": 9.5910,
            "dest_longitude": 77.9610,
            "weight_kg": 2.5,
            "length_cm": 25.0,
            "width_cm": 20.0,
            "height_cm": 15.0,
            "service_type": "STANDARD",
        },
    )
    assert r_same.status_code in {200, 201}, r_same.text
    tn_same = r_same.json()["tracking_number"]
    j_same = client.get(f"/api/v1/shipments/{tn_same}/journey", headers=_auth_hdr(mgr)).json()
    assert j_same["bypass_hub"] is True
    assert all(leg["leg_type"] != "HUB_TO_HUB" for leg in j_same["legs"])

    # Scenario B: Direct Sivakasi -> Rajapalayam 1-hop corridor
    r_dir = client.post(
        "/api/v1/parcels",
        headers=_auth_hdr(cust),
        json={
            "origin_branch_id": hubs["SVK-HUB"].id,
            "dest_branch_id": hubs["RJP-HUB"].id,
            "sender_name": "Bala SVK",
            "sender_phone": "9876543212",
            "sender_address": "5 Sivakasi Match Works",
            "sender_city": "Sivakasi",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "626123",
            "origin_latitude": 9.4500,
            "origin_longitude": 77.8000,
            "receiver_name": "Karthik RJP",
            "receiver_phone": "9876543213",
            "receiver_address": "9 Tenkasi Rd, Rajapalayam",
            "receiver_city": "Rajapalayam",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "626117",
            "dest_latitude": 9.4519,
            "dest_longitude": 77.5535,
            "weight_kg": 4.0,
            "length_cm": 30.0,
            "width_cm": 20.0,
            "height_cm": 20.0,
            "service_type": "EXPRESS",
        },
    )
    assert r_dir.status_code in {200, 201}, r_dir.text
    tn_dir = r_dir.json()["tracking_number"]
    j_dir = client.get(f"/api/v1/shipments/{tn_dir}/journey", headers=_auth_hdr(mgr)).json()
    dir_hub_legs = [l for l in j_dir["legs"] if l["leg_type"] == "HUB_TO_HUB"]
    assert len(dir_hub_legs) == 1
    assert dir_hub_legs[0]["origin_branch_id"] == hubs["SVK-HUB"].id
    assert dir_hub_legs[0]["dest_branch_id"] == hubs["RJP-HUB"].id

    # Scenario C: Multi-hop Watrap -> Virudhunagar / Tiruchuli
    r_mh = client.post(
        "/api/v1/parcels",
        headers=_auth_hdr(cust),
        json={
            "origin_branch_id": hubs["WTP-HUB"].id,
            "dest_branch_id": hubs["TCL-HUB"].id,
            "sender_name": "Deepa WTP",
            "sender_phone": "9876543214",
            "sender_address": "11 Main Bazaar, Watrap",
            "sender_city": "Watrap",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "626132",
            "origin_latitude": 9.6344,
            "origin_longitude": 77.6383,
            "receiver_name": "Murugan TCL",
            "receiver_phone": "9876543215",
            "receiver_address": "22 Temple Rd, Tiruchuli",
            "receiver_city": "Tiruchuli",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "626129",
            "dest_latitude": 9.5280,
            "dest_longitude": 78.1940,
            "weight_kg": 3.0,
            "length_cm": 25.0,
            "width_cm": 20.0,
            "height_cm": 15.0,
            "service_type": "STANDARD",
        },
    )
    assert r_mh.status_code in {200, 201}, r_mh.text
    tn_mh = r_mh.json()["tracking_number"]
    j_mh = client.get(f"/api/v1/shipments/{tn_mh}/journey", headers=_auth_hdr(mgr)).json()
    mh_hub_legs = [l for l in j_mh["legs"] if l["leg_type"] == "HUB_TO_HUB"]
    assert len(mh_hub_legs) >= 2

    # Scenario D: Pickup OTP brute-force lockout, re-issue, verify & weight discrepancy audit
    otp_res = client.post(f"/api/v1/orchestration/parcels/{tn_same}/pickup-otp/issue", headers=_auth_hdr(cust))
    assert otp_res.status_code == 200
    real_otp = otp_res.json()["pickup_otp"]
    assert len(real_otp) == 6

    for _ in range(MAX_PICKUP_OTP_ATTEMPTS):
        bad = client.post(
            f"/api/v1/orchestration/parcels/{tn_same}/pickup-otp/verify",
            headers=_auth_hdr(drv),
            json={"otp_code": "000000"},
        )
        assert bad.status_code == 400
    locked = client.post(
        f"/api/v1/orchestration/parcels/{tn_same}/pickup-otp/verify",
        headers=_auth_hdr(drv),
        json={"otp_code": real_otp},
    )
    assert locked.status_code == 429

    # Re-issue resets lockout cleanly and verifies with weight discrepancy without mutating customer billing
    re_otp = client.post(f"/api/v1/orchestration/parcels/{tn_same}/pickup-otp/issue", headers=_auth_hdr(cust)).json()["pickup_otp"]
    p_before = db_session.query(Parcel).filter(Parcel.tracking_number == tn_same).first()
    orig_charge = p_before.total_charge
    ok = client.post(
        f"/api/v1/orchestration/parcels/{tn_same}/pickup-otp/verify",
        headers=_auth_hdr(drv),
        json={"otp_code": re_otp, "verified_weight_kg": 4.2, "condition_notes": "Heavy box"},
    )
    assert ok.status_code == 200
    db_session.expire_all()
    p_after = db_session.query(Parcel).filter(Parcel.tracking_number == tn_same).first()
    assert p_after.total_charge == orig_charge  # customer charge never silently mutated!
    assert db_session.query(OperationalException).filter(
        OperationalException.parcel_id == p_after.id,
        OperationalException.exception_type == "WEIGHT_MISMATCH_REVIEW",
    ).first() is not None


def test_scenarios_e_f_g_h_i_j_consolidation_multistop_replan_rto_worker_rbac(db_session, client):
    org1, hubs1, mgr1, drv1, cust1, van1, truck1 = _create_org_with_8_hubs(db_session, "OPS")
    org2, hubs2, mgr2, _, _, _, _ = _create_org_with_8_hubs(db_session, "TENANT2")

    # Create two parcels departing VNR-HUB -> SVK-HUB -> RJP-HUB & VNR-HUB -> SVK-HUB
    p1_res = client.post(
        "/api/v1/parcels",
        headers=_auth_hdr(cust1),
        json={
            "origin_branch_id": hubs1["VNR-HUB"].id,
            "dest_branch_id": hubs1["RJP-HUB"].id,
            "sender_name": "S1",
            "sender_phone": "9876500001",
            "sender_address": "VNR Rd",
            "sender_city": "Virudhunagar",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "626001",
            "origin_latitude": 9.5851,
            "origin_longitude": 77.9553,
            "receiver_name": "R1",
            "receiver_phone": "9876500002",
            "receiver_address": "RJP Rd",
            "receiver_city": "Rajapalayam",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "626117",
            "dest_latitude": 9.4519,
            "dest_longitude": 77.5535,
            "weight_kg": 12.0,
            "length_cm": 40.0,
            "width_cm": 30.0,
            "height_cm": 30.0,
            "service_type": "EXPRESS",
        },
    )
    assert p1_res.status_code in {200, 201}, p1_res.text
    tn1 = p1_res.json()["tracking_number"]
    p1 = db_session.query(Parcel).filter(Parcel.tracking_number == tn1).first()
    p1_qr = generate_secure_qr_payload(tn1)

    # Cross-tenant RBAC denial check before any org1 mutations
    cross = client.post(
        "/api/v1/orchestration/hubs/receive",
        headers=_auth_hdr(mgr2),
        json={"tracking_or_id": tn1, "hub_id": hubs1["VNR-HUB"].id, "scan_qr": p1_qr},
    )
    assert cross.status_code == 403

    # Receive & Hash-Sort at VNR-HUB -> PACK FFD -> Allocate Vehicle+Driver -> QR Load -> Multi-Stop Dispatch
    r_rcv = client.post(
        "/api/v1/orchestration/hubs/receive",
        headers=_auth_hdr(mgr1),
        json={"tracking_or_id": tn1, "hub_id": hubs1["VNR-HUB"].id, "scan_qr": p1_qr},
    )
    assert r_rcv.status_code == 200, r_rcv.text
    assert r_rcv.json()["sortation_bin"].startswith("BIN-")

    r_sort = client.post(
        "/api/v1/orchestration/hubs/sort",
        headers=_auth_hdr(mgr1),
        json={"tracking_or_id": tn1, "hub_id": hubs1["VNR-HUB"].id},
    )
    assert r_sort.status_code == 200
    next_hub = r_sort.json()["next_hub_id"]
    assert next_hub == hubs1["SVK-HUB"].id

    r_pack = client.post(
        "/api/v1/orchestration/batches/pack-ffd",
        headers=_auth_hdr(mgr1),
        json={"hub_id": hubs1["VNR-HUB"].id},
    )
    assert r_pack.status_code == 200
    batches = r_pack.json()["batches_created"]
    assert len(batches) == 1
    batch_id = batches[0]["id"]

    # Reserve best-fit vehicle (van1 600kg beats truck1 or matches VNR branch)
    r_res = client.post(
        f"/api/v1/orchestration/batches/{batch_id}/allocate-vehicle",
        headers=_auth_hdr(mgr1),
        json={"manual_override_reason": "Ready for Sivakasi corridor"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "RESERVED"

    # QR load scan verifies exact parcel & blocks wrong parcel QR
    r_bad_scan = client.post(
        f"/api/v1/orchestration/batches/{batch_id}/scan-load",
        headers=_auth_hdr(drv1),
        json={"qr_payload": "INVALID-QR"},
    )
    assert r_bad_scan.status_code == 400
    r_scan = client.post(
        f"/api/v1/orchestration/batches/{batch_id}/scan-load",
        headers=_auth_hdr(drv1),
        json={"qr_payload": p1_qr},
    )
    assert r_scan.status_code == 200 and r_scan.json()["loaded_verified"] is True

    # Dispatch onto multi-stop corridor [SVK-HUB, RJP-HUB]
    r_disp = client.post(
        f"/api/v1/orchestration/batches/{batch_id}/dispatch",
        headers=_auth_hdr(mgr1),
        json={"stop_hub_ids": [hubs1["SVK-HUB"].id, hubs1["RJP-HUB"].id], "require_load_scan": True},
    )
    assert r_disp.status_code == 200 and r_disp.json()["status"] == "DISPATCHED"

    # Scenario F: Prevent premature unloading of p1 (next_hub=SVK) at APK-HUB!
    r_premature = client.post(
        f"/api/v1/orchestration/batches/{batch_id}/unload",
        headers=_auth_hdr(mgr1),
        json={"hub_id": hubs1["APK-HUB"].id, "tracking_numbers": [tn1]},
    )
    assert r_premature.status_code == 409

    # Valid intermediate unload at SVK-HUB releases reservation once batch emptied
    r_unload = client.post(
        f"/api/v1/orchestration/batches/{batch_id}/unload",
        headers=_auth_hdr(mgr1),
        json={"hub_id": hubs1["SVK-HUB"].id, "tracking_numbers": [tn1]},
    )
    assert r_unload.status_code == 200
    assert tn1 in r_unload.json()["unloaded_tracking_numbers"]
    assert r_unload.json()["vehicle_released"] is True

    # Scenario H: Replan remaining journey cleanly while preserving COMPLETED leg!
    r_replan = client.post(
        f"/api/v1/orchestration/parcels/{tn1}/replan-journey",
        headers=_auth_hdr(mgr1),
        json={"reason": "Corridor congestion diversion", "objective": "LOWEST_COST"},
    )
    assert r_replan.status_code == 200
    assert r_replan.json()["journey_version"] >= 2
    assert len(r_replan.json()["replanning_history"]) >= 1

    # Scenario I: Delivery failures -> RTO reverse journey preserving forward legs -> RETURNED_TO_SENDER
    p1 = db_session.query(Parcel).filter(Parcel.tracking_number == tn1).first()
    p1.delivery_status = ParcelStatus.OUT_FOR_DELIVERY
    db_session.commit()
    for i in range(1, 3):
        r_f = client.post(
            f"/api/v1/orchestration/parcels/{tn1}/delivery-failure-rto",
            headers=_auth_hdr(drv1),
            json={"reason": f"Receiver unavailable attempt {i}"},
        )
        assert r_f.status_code == 200
        assert r_f.json()["rto_triggered"] is False
    r_rto = client.post(
        f"/api/v1/orchestration/parcels/{tn1}/delivery-failure-rto",
        headers=_auth_hdr(drv1),
        json={"reason": "Receiver unavailable max attempts"},
    )
    assert r_rto.status_code == 200 and r_rto.json()["rto_triggered"] is True
    assert r_rto.json()["return_legs_created"] >= 1
    r_ret_done = client.post(f"/api/v1/orchestration/parcels/{tn1}/complete-return", headers=_auth_hdr(mgr1))
    assert r_ret_done.status_code == 200 and r_ret_done.json()["parcel_status"] == "RETURNED_TO_SENDER"

    # Scenario J: PlatformWorker offer timeout expiry sweep resets DispatchRequest -> RETRY_PENDING
    req = DispatchRequest(
        organization_id=org1.id,
        parcel_id=p1.id,
        origin_branch_id=hubs1["VNR-HUB"].id,
        assignment_type="PICKUP",
        dispatch_status="OFFERING",
        pickup_latitude=9.5851,
        pickup_longitude=77.9553,
        idempotency_key=f"test-offer-exp:{p1.id}",
    )
    db_session.add(req)
    db_session.flush()
    past = datetime.now(timezone.utc) - timedelta(seconds=90)
    db_session.add(
        DispatchOffer(
            dispatch_request_id=req.id,
            parcel_id=p1.id,
            organization_id=org1.id,
            agent_user_id=drv1.id,
            wave_number=1,
            offer_status="PENDING",
            straight_line_distance_m=500.0,
            expires_at=past,
        )
    )
    db_session.commit()
    sweep = PlatformWorker._run_ieloe_maintenance_sweep(db_session, now_utc=datetime.now(timezone.utc))
    assert sweep["expired_offers"] >= 1
    db_session.expire_all()
    assert db_session.query(DispatchRequest).filter(DispatchRequest.id == req.id).first().dispatch_status == "RETRY_PENDING"
