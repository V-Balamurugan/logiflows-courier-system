"""Comprehensive tests for Final Phase 15 verification, boundary GIS, road alternatives/matrix, and auto-rerouting."""
from datetime import datetime, timedelta, timezone
import json
import httpx
from fastapi import status

from app.models.branch import Branch
from app.models.enums import (
    CoordinateSource,
    CoordinateVerificationStatus,
    RouteStatus,
    RouteStopStatus,
    RouteStopType,
    VehicleType,
    VehicleStatus,
)
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.route import DeliveryRoute, RouteRevision, RouteStop
from app.models.vehicle import Vehicle
from app.services import tamil_nadu_company_service as tn_service
from app.services.routing.osrm import OSRMAdapter


def test_tamil_nadu_geojson_and_point_in_polygon(client, superadmin_headers):
    resp = client.get("/api/v1/geography/tamil-nadu-boundary", headers=superadmin_headers)
    assert resp.status_code == status.HTTP_200_OK
    geo = resp.json()
    assert geo["type"] == "FeatureCollection"
    districts = [
        f for f in geo["features"] if f["properties"].get("feature_type") == "district_hq"
    ]
    assert len(districts) == 38

    # Madurai inside TN; Bengaluru outside TN
    ok_pt = client.get(
        "/api/v1/geography/validate-point",
        params={"lat": 9.9252, "lng": 78.1198},
        headers=superadmin_headers,
    )
    assert ok_pt.status_code == status.HTTP_200_OK
    assert ok_pt.json()["inside_tamil_nadu"] is True
    assert ok_pt.json()["nearest_district"] == "Madurai"

    bad_pt = client.get(
        "/api/v1/geography/validate-point",
        params={"lat": 12.9716, "lng": 77.5946},
        headers=superadmin_headers,
    )
    assert bad_pt.status_code == status.HTTP_200_OK
    assert bad_pt.json()["inside_tamil_nadu"] is False


def test_dataset_cleaning_pin_validation_and_manual_verification(
    client, db_session, superadmin_headers
):
    stats = tn_service.get_stats(db_session)
    assert stats.invalid_pincode_count > 0  # 000000 PINs flagged invalid

    comp = (
        db_session.query(LogisticsCompany)
        .filter(LogisticsCompany.demo_city == "Madurai")
        .first()
    )
    assert comp is not None
    orig_lat, orig_lng = comp.latitude, comp.longitude

    # Fetch via stable CIN endpoint (/api/v1/companies/{cin})
    get_resp = client.get(f"/api/v1/companies/{comp.cin}", headers=superadmin_headers)
    assert get_resp.status_code == status.HTTP_200_OK
    assert get_resp.json()["cin"] == comp.cin
    assert get_resp.json()["district"] == "Madurai"

    # Reject out-of-state manual verification (Mumbai)
    bad_ver = client.post(
        f"/api/v1/companies/{comp.cin}/verify-location",
        json={"latitude": 19.0760, "longitude": 72.8777},
        headers=superadmin_headers,
    )
    assert bad_ver.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    # Save valid manual operational pin inside Madurai without overwriting original CSV coords
    good_ver = client.post(
        f"/api/v1/companies/{comp.cin}/verify-location",
        json={
            "latitude": 9.9315,
            "longitude": 78.1245,
            "operational_label": "Kappalur Logistics Warehouse",
            "verification_status": "VERIFIED",
        },
        headers=superadmin_headers,
    )
    assert good_ver.status_code == status.HTTP_200_OK
    body = good_ver.json()
    assert body["latitude"] == orig_lat
    assert body["longitude"] == orig_lng
    assert body["resolved_latitude"] == 9.9315
    assert body["resolved_longitude"] == 78.1245
    assert body["verification_status"] == "VERIFIED"
    assert body["gps_label"] == "Verified GPS Location"
    assert body["operational_label"] == "Kappalur Logistics Warehouse"

    # Restore approximate status cleanly after test assertion (refresh from DB session committed by API client)
    db_session.refresh(comp)
    comp.resolved_latitude = None
    comp.resolved_longitude = None
    comp.operational_label = None
    comp.verification_status = "APPROXIMATE"
    db_session.commit()


def test_osrm_alternatives_steps_matrix_and_shortest_vs_fastest(db_session):
    madurai = (
        db_session.query(LogisticsCompany)
        .filter(LogisticsCompany.demo_city == "Madurai", LogisticsCompany.is_fallback_location.is_(False))
        .first()
    )
    trichy = (
        db_session.query(LogisticsCompany)
        .filter(LogisticsCompany.demo_city == "Tiruchirappalli", LogisticsCompany.is_fallback_location.is_(False))
        .first()
    )
    coimbatore = (
        db_session.query(LogisticsCompany)
        .filter(LogisticsCompany.demo_city == "Coimbatore", LogisticsCompany.is_fallback_location.is_(False))
        .first()
    )

    def _handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "/table/v1/driving/" in url_str:
            return httpx.Response(
                200,
                content=json.dumps(
                    {
                        "code": "Ok",
                        "distances": [
                            [0, 140000, 215000],
                            [140000, 0, 205000],
                            [215000, 205000, 0],
                        ],
                        "durations": [
                            [0, 8400, 13000],
                            [8400, 0, 12200],
                            [13000, 12200, 0],
                        ],
                    }
                ),
            )
        if "/route/v1/driving/" in url_str:
            return httpx.Response(
                200,
                content=json.dumps(
                    {
                        "code": "Ok",
                        "routes": [
                            {
                                "distance": 345000.0,
                                "duration": 18000.0,  # Fastest duration
                                "geometry": {
                                    "type": "LineString",
                                    "coordinates": [
                                        [madurai.longitude, madurai.latitude],
                                        [trichy.longitude, trichy.latitude],
                                        [coimbatore.longitude, coimbatore.latitude],
                                    ],
                                },
                                "legs": [
                                    {
                                        "distance": 140000.0,
                                        "duration": 8400.0,
                                        "steps": [
                                            {
                                                "name": "NH38 Madurai Bypass",
                                                "distance": 140000.0,
                                                "duration": 8400.0,
                                                "maneuver": {
                                                    "type": "depart",
                                                    "location": [madurai.longitude, madurai.latitude],
                                                },
                                            }
                                        ],
                                    },
                                    {
                                        "distance": 205000.0,
                                        "duration": 9600.0,
                                        "steps": [
                                            {
                                                "name": "NH81 Trichy-Coimbatore Hwy",
                                                "distance": 205000.0,
                                                "duration": 9600.0,
                                                "maneuver": {
                                                    "type": "turn",
                                                    "modifier": "left",
                                                    "location": [trichy.longitude, trichy.latitude],
                                                },
                                            }
                                        ],
                                    },
                                ],
                            },
                            {
                                "distance": 320000.0,  # Shorter km, slower duration
                                "duration": 21600.0,
                                "geometry": {
                                    "type": "LineString",
                                    "coordinates": [
                                        [madurai.longitude, madurai.latitude],
                                        [coimbatore.longitude, coimbatore.latitude],
                                    ],
                                },
                                "legs": [
                                    {"distance": 135000.0, "duration": 9000.0, "steps": []},
                                    {"distance": 185000.0, "duration": 12600.0, "steps": []},
                                ],
                            },
                        ],
                    }
                ),
            )
        if "/match/v1/driving/" in url_str:
            return httpx.Response(
                200,
                content=json.dumps(
                    {
                        "code": "Ok",
                        "tracepoints": [
                            {"location": [78.1200, 9.9260]},
                            {"location": [78.1255, 9.9310]},
                        ],
                    }
                ),
            )
        return httpx.Response(404)

    adapter = OSRMAdapter(
        base_url="http://mock-osrm.local",
        transport=httpx.MockTransport(_handler),
        max_retries=0,
    )

    fastest = tn_service.compute_company_route(
        db=db_session,
        source_company_id=madurai.id,
        destination_company_id=coimbatore.id,
        waypoint_company_ids=[trichy.id],
        vehicle_type=VehicleType.VAN,
        objective="FASTEST",
        provider="osrm",
        osrm_adapter=adapter,
    )
    assert fastest.distance_km == 345.0
    assert len(fastest.alternatives) == 2
    assert len(fastest.steps) >= 2
    assert "NH38" in fastest.steps[0].instruction
    assert fastest.comparison is not None
    assert fastest.comparison.matrix_source == "OSRM_TABLE"

    shortest = tn_service.compute_company_route(
        db=db_session,
        source_company_id=madurai.id,
        destination_company_id=coimbatore.id,
        waypoint_company_ids=[trichy.id],
        vehicle_type=VehicleType.VAN,
        objective="SHORTEST_DISTANCE",
        provider="osrm",
        osrm_adapter=adapter,
    )
    assert shortest.distance_km == 320.0

    # Test GPS map matching method
    matched = adapter.match_gps_trace([(9.9252, 78.1198), (9.9300, 78.1240)])
    assert matched == (9.931, 78.1255)


def test_route_deviation_consecutive_tolerance_reroute_and_history(
    client, db_session, superadmin_headers
):
    org = db_session.query(Organization).first()
    branch = Branch(
        organization_id=org.id,
        branch_code="MDU-NAV-01",
        branch_name="Madurai Hub",
        address="NH44 Bypass Madurai",
        pincode="625020",
        city="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email="mdu@logiflows.in",
        contact_phone="9876543210",
        latitude=9.9252,
        longitude=78.1198,
    )
    db_session.add(branch)
    db_session.flush()

    veh = Vehicle(
        organization_id=org.id,
        branch_id=branch.id,
        vehicle_number="TN-59-NAV-100",
        vehicle_type=VehicleType.VAN,
        max_weight_kg=900.0,
        status=VehicleStatus.IN_TRANSIT,
        is_active=True,
    )
    db_session.add(veh)
    db_session.flush()

    # Corridor from Madurai (9.9252, 78.1198) -> Dindigul (10.3673, 77.9803)
    route = DeliveryRoute(
        route_code="TN-NAV-REROUTE-1",
        organization_id=org.id,
        branch_id=branch.id,
        vehicle_id=veh.id,
        status=RouteStatus.IN_PROGRESS,
        is_active_dispatch=True,
        total_distance_km=65.0,
        baseline_distance_km=72.0,
        distance_saved_km=7.0,
        estimated_duration_min=95.0,
        total_stops=2,
        completed_stops=1,
        route_geometry=json.dumps([[9.9252, 78.1198], [10.15, 78.05], [10.3673, 77.9803]]),
        started_at=datetime.now(timezone.utc) - timedelta(minutes=20),
        original_eta_at=datetime.now(timezone.utc) + timedelta(minutes=75),
    )
    db_session.add(route)
    db_session.flush()

    s1 = RouteStop(
        route_id=route.id,
        sequence_order=1,
        stop_type=RouteStopType.DELIVERY,
        status=RouteStopStatus.COMPLETED,
        location_name="Completed Madurai Stop",
        latitude=9.94,
        longitude=78.11,
        coordinate_source=CoordinateSource.VERIFIED_GPS,
        verification_status=CoordinateVerificationStatus.VERIFIED,
    )
    s2 = RouteStop(
        route_id=route.id,
        sequence_order=2,
        stop_type=RouteStopType.DELIVERY,
        status=RouteStopStatus.EN_ROUTE,
        location_name="Dindigul Hub",
        latitude=10.3673,
        longitude=77.9803,
        coordinate_source=CoordinateSource.VERIFIED_GPS,
        verification_status=CoordinateVerificationStatus.VERIFIED,
    )
    db_session.add_all([s1, s2])
    db_session.commit()

    base_ts = datetime.now(timezone.utc) - timedelta(seconds=60)

    # Ping with poor accuracy must NOT trigger deviation
    poor = client.post(
        f"/api/v1/routes/{route.id}/telemetry",
        json={
            "latitude": 10.15,
            "longitude": 78.30,
            "accuracy_m": 250.0,
            "timestamp": (base_ts + timedelta(seconds=2)).isoformat(),
        },
        headers=superadmin_headers,
    )
    assert poor.status_code == status.HTTP_200_OK
    assert poor.json()["reroute_triggered"] is False

    # Send 3 off-route pings (~18km East of planned corridor) separated > 1.5s wall time?
    # Note: route.last_telemetry_at was updated; space out wall time using direct DB update for fast unit test
    for idx in range(1, 4):
        resp = client.post(
            f"/api/v1/routes/{route.id}/telemetry",
            json={
                "latitude": 10.15 + idx * 0.005,
                "longitude": 78.25,
                "accuracy_m": 10.0,
                "timestamp": (base_ts + timedelta(seconds=10 + idx * 5)).isoformat(),
            },
            headers=superadmin_headers,
        )
        assert resp.status_code == status.HTTP_200_OK
        if idx < 3:
            assert resp.json()["reroute_triggered"] is False
        else:
            assert resp.json()["deviation_detected"] is True
            assert resp.json()["reroute_triggered"] is True
            assert resp.json()["reroute_status"] == "REROUTED_SUCCESS"

    # Verify completed stop remained COMPLETED and RouteRevision was persisted
    eta_resp = client.get(f"/api/v1/routes/{route.id}/eta", headers=superadmin_headers)
    assert eta_resp.status_code == status.HTTP_200_OK
    assert eta_resp.json()["current_eta_ist"] is not None

    hist_resp = client.get(f"/api/v1/routes/{route.id}/history", headers=superadmin_headers)
    assert hist_resp.status_code == status.HTTP_200_OK
    assert len(hist_resp.json()["revisions"]) == 1
    assert hist_resp.json()["revisions"][0]["trigger_source"] == "AUTO_DEVIATION"

    # Check active & latest endpoints
    latest_resp = client.get(f"/api/v1/routes/{route.id}/telemetry/latest", headers=superadmin_headers)
    assert latest_resp.status_code == status.HTTP_200_OK

    active_resp = client.get("/api/v1/routes/active", headers=superadmin_headers)
    assert active_resp.status_code == status.HTTP_200_OK
    assert any(r["id"] == route.id for r in active_resp.json())

    # Complete remaining stop then complete route cleanly
    db_session.expire_all()
    stop2 = db_session.query(RouteStop).filter(RouteStop.id == s2.id).first()
    stop2.status = RouteStopStatus.COMPLETED
    db_session.commit()

    comp_resp = client.post(f"/api/v1/routes/{route.id}/complete", headers=superadmin_headers)
    assert comp_resp.status_code == status.HTTP_200_OK
    assert comp_resp.json()["status"] == "COMPLETED"

    list_hist = client.get("/api/v1/routes/history", headers=superadmin_headers)
    assert list_hist.status_code == status.HTTP_200_OK
    assert any(r["id"] == route.id for r in list_hist.json())
