# Phase 15 Route Optimization Architecture

## Overview
LogiFlows Phase 15 connects Tamil Nadu doorstep booking, Rapido-style first-mile pickup assignment, nearest-branch feasibility selection, Google Maps-style alternative road routing, A*/Dijkstra inter-hub linehaul, and last-mile proof-of-delivery into one connected `ShipmentJourney` model.

## End-to-End Flow
```
Customer Doorstep Booking Pin
  -> TamilNaduLocationService (/locations/geocode, /reverse-geocode)
  -> Point-in-Polygon Tamil Nadu Boundary Validation
  -> ServiceAreaService.select_nearest_branch (/branches/nearest)
  -> JourneyService.create_journey_for_parcel (ShipmentJourney + ShipmentLeg)
  -> PickupAssignmentService.create_and_dispatch_pickup
       ├── Ring Expansion: 2 -> 5 -> 10 -> 20 km
       ├── Weighted Score: 50% ETA / 20% Branch / 15% Workload / 10% Capacity / 5% Reliability
       └── 30s Expiring Offer -> Atomic Lock (uq_active_offer_parcel_type)
  -> 75m Sender Arrival Geofence -> QR Verify -> Auto-Switch to Origin Branch
  -> Origin Branch Handover (Capacity Released)
  -> Hub Linehaul (A* / Dijkstra on Tamil Nadu Corridor Graph)
  -> Auto Last-Mile Agent Assignment -> POD / Attempt Log -> Journey COMPLETED
```

## Core Database Tables (`backend/app/models/dispatch_network.py`)
- `service_areas` (`ServiceArea`): All 38 Tamil Nadu districts with primary hub, fallback hub, PIN code, and serviceability state.
- `agent_presences` (`AgentPresence`): Online/availability toggle, GPS telemetry, concurrent task counters, and reliability score.
- `pickup_requests` (`PickupRequest`): Doorstep pickup orchestration, origin branch selection audit, and escalation state.
- `assignment_offers` (`AssignmentOffer`): Ranked offer scores, 30s expiry window, optimistic `version_id`, and unique index `uq_active_offer_parcel_type` blocking double-accept races.
- `shipment_journeys` & `shipment_legs`: Full leg-by-leg breakdown storing up to 3 alternative road routes per leg.
- `geofence_events` & `delivery_attempts`: Immutable geofence arrivals and failed/completed last-mile attempts.
