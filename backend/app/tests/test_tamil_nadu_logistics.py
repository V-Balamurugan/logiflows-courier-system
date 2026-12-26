"""Automated tests for Tamil Nadu logistics dataset integration, clustering, routing, and simulation."""
import json
import httpx
from fastapi import status

from app.models.logistics_company import LogisticsCompany
from app.models.enums import VehicleType
from app.services import tamil_nadu_company_service as tn_service


def test_tn_dataset_imported_2238_records(db_session):
    count = db_session.query(LogisticsCompany).count()
    assert count == 2238

    # Idempotent re-import should update without duplicating
    res = tn_service.import_tamil_nadu_companies(db_session)
    assert res.total_rows_read == 2238
    assert res.inserted == 0
    assert res.updated == 2238
    assert res.total_in_database == 2238


def test_tn_stats_endpoint_dynamic_counts(client, superadmin_headers):
    resp = client.get("/api/v1/tn-companies/stats", headers=superadmin_headers)
    assert resp.status_code == status.HTTP_200_OK
    data = resp.json()
    assert data["total_companies"] == 2238
    assert data["active_companies"] == 2238
    assert data["demo_gps_count"] == 2238
    assert data["verified_gps_count"] == 0
    assert data["fallback_location_count"] == 22
    assert data["address_matched_count"] == 2216
    assert data["cities_count"] == 29
    assert data["unique_coordinate_hubs"] == 29
    assert data["bounds"]["min_lat"] >= 8.0
    assert data["bounds"]["max_lat"] <= 13.7


def test_tn_search_city_filter_and_demo_label(client, superadmin_headers):
    resp = client.get(
        "/api/v1/tn-companies",
        params={"city": "Madurai", "service_category": "Logistics", "page_size": 50},
        headers=superadmin_headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    body = resp.json()
    assert body["total"] > 0
    for item in body["items"]:
        assert item["demo_city"] == "Madurai"
        assert item["service_category"] == "Logistics"
        assert item["gps_label"] == "Demo GPS Location"
        assert item["state"] == "Tamil Nadu"

    # Search by CIN and exclude fallback filter
    map_resp = client.get(
        "/api/v1/tn-companies/map-points",
        params={"exclude_fallback": "true"},
        headers=superadmin_headers,
    )
    assert map_resp.status_code == status.HTTP_200_OK
    pts = map_resp.json()
    assert len(pts) == 2216
    assert all(not p["is_fallback_location"] for p in pts)


def test_tn_bounds_enforcement_and_nearest_search(client, superadmin_headers):
    # Outside Tamil Nadu (New Delhi) must be rejected cleanly
    bad_resp = client.get(
        "/api/v1/tn-companies/nearest",
        params={"lat": 28.6139, "lng": 77.2090},
        headers=superadmin_headers,
    )
    assert bad_resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    # Inside Tamil Nadu (Chennai region)
    ok_resp = client.get(
        "/api/v1/tn-companies/nearest",
        params={"lat": 13.0827, "lng": 80.2707, "limit": 5, "exclude_fallback": "true"},
        headers=superadmin_headers,
    )
    assert ok_resp.status_code == status.HTTP_200_OK
    payload = ok_resp.json()
    assert payload["excluded_fallback"] is True
    assert len(payload["results"]) == 5
    distances = [r["distance_km"] for r in payload["results"]]
    assert distances == sorted(distances)
    assert all(not r["company"]["is_fallback_location"] for r in payload["results"])


def test_fallback_location_excluded_from_routing_unless_simulation(
    client, db_session, superadmin_headers
):
    fallback_comp = (
        db_session.query(LogisticsCompany)
        .filter(LogisticsCompany.is_fallback_location.is_(True))
        .first()
    )
    madurai_comp = (
        db_session.query(LogisticsCompany)
        .filter(
            LogisticsCompany.demo_city == "Madurai",
            LogisticsCompany.is_fallback_location.is_(False),
        )
        .first()
    )
    assert fallback_comp is not None
    assert madurai_comp is not None

    # Rejected by default when allow_fallback_simulation is False
    blocked = client.post(
        "/api/v1/tn-companies/route-optimize",
        json={
            "source_company_id": fallback_comp.id,
            "destination_company_id": madurai_comp.id,
            "vehicle_type": "VAN",
            "provider": "local",
            "allow_fallback_simulation": False,
        },
        headers=superadmin_headers,
    )
    assert blocked.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert "fallback_demo_hub_not_address_matched" in blocked.json()["detail"]

    # Allowed when explicitly enabled for simulation
    allowed = client.post(
        "/api/v1/tn-companies/route-optimize",
        json={
            "source_company_id": fallback_comp.id,
            "destination_company_id": madurai_comp.id,
            "vehicle_type": "TRUCK",
            "provider": "local",
            "allow_fallback_simulation": True,
        },
        headers=superadmin_headers,
    )
    assert allowed.status_code == status.HTTP_200_OK
    data = allowed.json()
    assert data["uses_fallback_locations"] is True
    assert data["is_demo_coordinates"] is True
    assert data["distance_km"] > 300.0
    assert data["cost_breakdown"]["total_cost_inr"] > 0


def test_road_network_route_optimization_with_mocked_osrm(db_session):
    chennai = (
        db_session.query(LogisticsCompany)
        .filter(
            LogisticsCompany.demo_city == "Chennai",
            LogisticsCompany.is_fallback_location.is_(False),
        )
        .first()
    )
    coimbatore = (
        db_session.query(LogisticsCompany)
        .filter(
            LogisticsCompany.demo_city == "Coimbatore",
            LogisticsCompany.is_fallback_location.is_(False),
        )
        .first()
    )

    def _mock_osrm_handler(request: httpx.Request) -> httpx.Response:
        if "/route/v1/" in str(request.url):
            return httpx.Response(
                200,
                content=json.dumps(
                    {
                        "code": "Ok",
                        "routes": [
                            {
                                "distance": 505400.0,
                                "duration": 29400.0,
                                "geometry": {
                                    "type": "LineString",
                                    "coordinates": [
                                        [chennai.longitude, chennai.latitude],
                                        [79.1325, 12.9165],
                                        [coimbatore.longitude, coimbatore.latitude],
                                    ],
                                },
                                "legs": [{"distance": 505400.0, "duration": 29400.0}],
                            }
                        ],
                    }
                ),
            )
        return httpx.Response(404)

    from app.services.routing.osrm import OSRMAdapter

    adapter = OSRMAdapter(
        base_url="http://mock-osrm.local",
        transport=httpx.MockTransport(_mock_osrm_handler),
        max_retries=0,
    )
    res = tn_service.compute_company_route(
        db=db_session,
        source_company_id=chennai.id,
        destination_company_id=coimbatore.id,
        vehicle_type=VehicleType.VAN,
        provider="osrm",
        osrm_adapter=adapter,
    )
    assert res.provider_used == "osrm"
    assert res.distance_basis == "PROVIDER_ROAD"
    assert res.distance_km == 505.4
    assert res.estimated_travel_time_min == 495.0  # 490.0 min driving + 5.0 min service stop
    assert res.geometry_is_straight_line_estimate is False
    assert len(res.geometry) == 3
    assert res.cost_breakdown.total_cost_inr > 12000.0
    assert any("Demo GPS Location" in w for w in res.warnings)


def test_simulate_dispatch_endpoint_marks_non_live_telemetry(
    client, db_session, superadmin_headers
):
    src = (
        db_session.query(LogisticsCompany)
        .filter(
            LogisticsCompany.demo_city == "Chennai",
            LogisticsCompany.is_fallback_location.is_(False),
        )
        .first()
    )
    dst = (
        db_session.query(LogisticsCompany)
        .filter(
            LogisticsCompany.demo_city == "Thoothukudi",
            LogisticsCompany.is_fallback_location.is_(False),
        )
        .first()
    )

    resp = client.post(
        "/api/v1/tn-companies/simulate-dispatch",
        json={
            "source_company_id": src.id,
            "destination_company_id": dst.id,
            "vehicle_type": "VAN",
            "cargo_weight_kg": 180.0,
            "provider": "local",
            "steps": 6,
        },
        headers=superadmin_headers,
    )
    assert resp.status_code == status.HTTP_200_OK
    body = resp.json()
    assert body["is_simulation"] is True
    assert body["telemetry_source"] == "SIMULATED_ROUTE_PLAYBACK"
    assert "not represent verified company coordinates or live vehicle gps" in body["position_disclaimer"].lower()
    assert body["allocated_vehicle"]["is_simulated_allocation"] is True
    assert len(body["checkpoints"]) == 6
    assert all(cp["is_live_gps"] is False for cp in body["checkpoints"])
    assert body["checkpoints"][0]["progress_pct"] == 0.0
    assert body["checkpoints"][-1]["progress_pct"] == 100.0


def test_admin_import_endpoint(client, superadmin_headers):
    resp = client.post("/api/v1/tn-companies/import", headers=superadmin_headers)
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["total_in_database"] == 2238
