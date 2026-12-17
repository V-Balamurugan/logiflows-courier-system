# Inter-Hub & Regional Branch Transportation Network

## Hierarchical Network Decomposition (`JourneyService.create_journey_for_parcel`)
Shipments spanning different branches or districts are decomposed cleanly into connected legs:
1. `PICKUP_TO_SENDER`: First-mile field agent -> sender doorstep.
2. `PICKUP_TO_BRANCH`: Sender doorstep -> feasible origin branch.
3. `BRANCH_TO_ORIGIN_HUB`: Origin branch -> regional sorting hub (`parent_hub_id` or nearest active `is_hub=True` facility).
4. `HUB_TO_HUB`: Origin regional hub -> destination regional hub solved using admissible Haversine **A\*** (`astar_shortest_path`) and **Dijkstra** (`dijkstra_shortest_path`) across the Tamil Nadu hub topology.
5. `DEST_HUB_TO_BRANCH`: Destination regional hub -> destination delivery branch.
6. `LAST_MILE_TO_RECEIVER`: Destination delivery branch -> consignee doorstep.

## Hub-Bypass Optimization Policy
When a booking originates and terminates at the same branch within the same city (`<= 25 km` direct distance), `JourneyService` sets `bypass_hub=True`, omitting regional hub detours and generating a streamlined direct delivery plan.

## Inter-Hub Linehaul Execution (`POST /api/v1/shipments/{tracking_or_id}/dispatch-linehaul`)
Selects an active trunk vehicle ordered by `Vehicle.max_weight_kg`, records hash-chained `CustodyScan` transitions (`SORTING -> ORIGIN_HUB_INWARD -> HUB_OUTWARD -> DEST_HUB_INWARD -> DEST_INWARD`), and stores `corridor_trace` on `ShipmentJourney.selected_route_summary_json`.
