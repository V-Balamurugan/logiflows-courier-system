# Branch & Regional Sorting Hub Network

LogiFlows models both multi-tier hub-and-spoke logistics and hub-optional direct branch operations across all **29 Tamil Nadu dataset cities**.

---

## Proposed Standard-Profile Regional Hubs (8 Hubs)

| City | Hub Name | Role / Classification | PIN Code |
|---|---|---|---|
| Chennai | Chennai Northern Regional Hub | `NORTHERN_REGIONAL_HUB` | `600032` |
| Coimbatore | Coimbatore Western Regional Hub | `WESTERN_REGIONAL_HUB` | `641012` |
| Tiruchirappalli | Tiruchirappalli Central Regional Hub | `CENTRAL_REGIONAL_HUB` | `620001` |
| Madurai | Madurai Southern Regional Hub | `SOUTHERN_REGIONAL_HUB` | `625007` |
| Salem | Salem Northwest Regional Hub | `NORTHWEST_REGIONAL_HUB` | `636004` |
| Tirunelveli | Tirunelveli Far-South Regional Hub | `FAR_SOUTH_REGIONAL_HUB` | `627001` |
| Thoothukudi | Thoothukudi Coastal & Freight Hub | `COASTAL_FREIGHT_HUB` | `628001` |
| Thanjavur | Thanjavur Delta Regional Hub | `DELTA_REGIONAL_HUB` | `613001` |

*Note: Hub assignments represent the demonstration operating topology and are explicitly flagged `is_demo = True` (`source_type = 'DEMONSTRATION'`).*

---

## Capabilities Implemented
- **Facility Creation & Boundary Enforcement:** `POST /api/v1/branches` and `PUT /api/v1/branches/{id}` reject out-of-state coordinates (`HTTP 422`) via `point_in_tamil_nadu`.
- **Sorting, Storage & Loading Capacity:** Stored per hub (`handling_capacity_kg`, `sorting_capacity_per_hr`, `storage_capacity_kg`, `loading_capacity_kg`, `operating_hours`, `serviceable_pincodes`).
- **Hub Linkage & Suggestion Engine:** `GET /api/v1/branches/{id}/suggest-hub` evaluates candidate regional hubs within the same company using OSRM `/table` road travel matrix (or `1.30x` geodesic fallback) + capacity weights; `POST /api/v1/branches/{id}/assign-hub` attaches or detaches a branch cleanly.
- **Linehaul Reuse:** Hub-to-hub and branch-to-hub transfers reuse Phase 14 `ConsolidationBag`, `LinehaulManifest`, and `TransferDiscrepancy` workflows (`/linehaul` and `/branch-hubs`).
