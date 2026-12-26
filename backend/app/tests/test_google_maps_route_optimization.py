"""Tests for Google Maps-style multi-stop directions, alternatives, and TSP waypoint optimization."""
from __future__ import annotations

import httpx

from app.models.enums import VehicleType
from app.services.routing.alternatives import compute_google_maps_directions
from app.services.routing.osrm import OSRMAdapter


def test_google_maps_directions_two_point_osrm_alternatives_and_steps():
    def _mock_osrm(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/table/v1/driving/" in url:
            return httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "distances": [[0.0, 21400.0], [21400.0, 0.0]],
                    "durations": [[0.0, 1680.0], [1680.0, 0.0]],
                },
            )
        if "/route/v1/driving/" in url:
            return httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "routes": [
                        {
                            "distance": 21400.0,
                            "duration": 1680.0,
                            "geometry": {
                                "coordinates": [
                                    [77.9624, 9.5680],
                                    [77.8800, 9.5100],
                                    [77.7980, 9.4533],
                                ]
                            },
                            "legs": [
                                {
                                    "distance": 21400.0,
                                    "duration": 1680.0,
                                    "steps": [
                                        {
                                            "name": "NH 44",
                                            "distance": 11400.0,
                                            "duration": 900.0,
                                            "maneuver": {"type": "depart", "location": [77.9624, 9.5680]},
                                        },
                                        {
                                            "name": "Sivakasi Main Rd",
                                            "distance": 10000.0,
                                            "duration": 780.0,
                                            "maneuver": {"type": "turn", "modifier": "right", "location": [77.8800, 9.5100]},
                                        },
                                        {
                                            "name": "Sivakasi Bus Stand",
                                            "distance": 0.0,
                                            "duration": 0.0,
                                            "maneuver": {"type": "arrive", "location": [77.7980, 9.4533]},
                                        },
                                    ],
                                }
                            ],
                        },
                        {
                            "distance": 24800.0,
                            "duration": 1980.0,
                            "geometry": {
                                "coordinates": [
                                    [77.9624, 9.5680],
                                    [77.9250, 9.4200],
                                    [77.7980, 9.4533],
                                ]
                            },
                            "legs": [
                                {
                                    "distance": 24800.0,
                                    "duration": 1980.0,
                                    "steps": [
                                        {
                                            "name": "Virudhunagar Bypass",
                                            "distance": 24800.0,
                                            "duration": 1980.0,
                                            "maneuver": {"type": "depart", "location": [77.9624, 9.5680]},
                                        }
                                    ],
                                }
                            ],
                        },
                    ],
                },
            )
        return httpx.Response(404)

    adapter = OSRMAdapter(base_url="http://localhost:5000", transport=httpx.MockTransport(_mock_osrm))
    res = compute_google_maps_directions(
        origin={"latitude": 9.5680, "longitude": 77.9624, "label": "Virudhunagar"},
        destination={"latitude": 9.4533, "longitude": 77.7980, "label": "Sivakasi"},
        vehicle_type=VehicleType.VAN,
        objective="FASTEST",
        provider="osrm",
        osrm_adapter=adapter,
    )

    assert res["alternatives_count"] == 2
    assert res["traffic_available"] is False
    assert res["traffic_mode"] == "STATIC_POSTED_SPEEDS"
    assert res["provider_used"] == "OSRM_ROAD_NETWORK"

    alt0, alt1 = res["alternatives"]
    assert alt0["is_fastest"] is True
    assert alt0["delta_badge"] == "Best route"
    assert alt0["eta_arrival_iso"] is not None
    assert len(alt0["steps"]) == 3
    assert alt1["delta_duration_min"] == 5.0
    assert alt1["delta_badge"] == "+5 min"


def test_google_maps_directions_multistop_tsp_reordering_and_endpoint(client, customer_headers):
    # Zigzag multi-stop Virudhunagar circuit:
    # Virudhunagar (N) -> Rajapalayam (SW) -> Sivakasi (central-W) -> Srivilliputtur (W)
    # Optimal non-zigzag order should visit Sivakasi before Rajapalayam when heading to Srivilliputtur
    payload = {
        "origin": {"latitude": 9.5680, "longitude": 77.9624, "label": "Virudhunagar"},
        "destination": {"latitude": 9.5120, "longitude": 77.6340, "label": "Srivilliputtur"},
        "waypoints": [
            {"latitude": 9.4515, "longitude": 77.5543, "label": "Rajapalayam"},
            {"latitude": 9.4533, "longitude": 77.7980, "label": "Sivakasi"},
        ],
        "vehicle_type": "MINI_TRUCK",
        "objective": "SHORTEST_DISTANCE",
        "optimize_waypoints": True,
        "provider": "local",
    }
    resp = client.post("/api/v1/routes/directions", json=payload, headers=customer_headers)
    assert resp.status_code == 200
    data = resp.json()

    assert data["comparison"]["optimized_distance_km"] <= data["comparison"]["original_distance_km"]
    ordered_labels = [s["label"] for s in data["ordered_stops"]]
    assert ordered_labels[0] == "Virudhunagar"
    assert ordered_labels[-1] == "Srivilliputtur"
    assert set(ordered_labels[1:-1]) == {"Sivakasi", "Rajapalayam"}
    assert len(data["alternatives"]) == 1
    assert len(data["alternatives"][0]["geometry"]) >= 4
    assert len(data["alternatives"][0]["steps"]) >= 3
