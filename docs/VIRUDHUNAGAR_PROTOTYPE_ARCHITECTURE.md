# Virudhunagar District Prototype Architecture (Phase 18.1)

## Architectural Principle

> **Build for one district today, scale to all districts tomorrow.**

Phase 18.1 configures **LogiFlows Global Limited** into a localized, fully functional **Virudhunagar district prototype** while preserving every enterprise module built across Phases 1–18: centralized multi-company governance, manual-first courier lifecycle, GPFD fair 1 km auto-dispatch & 15-minute escalation, QR two-party custody handovers, OSRM/OR-Tools road optimization, receiver OTP + signature proof-of-delivery, Phase 16 ML ETA/delay inference, Phase 17 Transactional Outbox + PlatformWorker + SSE + EN/TA notifications, and Phase 18 INR financial ledgers.

---

## Geographical Master & Operational Separation

```text
Country (IN)
 └─ GeoState (TN — Tamil Nadu)
     └─ GeoDistrict (VIRUDHUNAGAR [ACTIVE], MADURAI [VERIFIED_INACTIVE], ...36 TN Districts)
         ├─ ServiceZone (VNR-CENTRAL, VNR-WEST, VNR-SOUTH, VNR-EAST)
         └─ GeoLocality (11 verified Virudhunagar towns/villages)
             └─ Branch / Hub (3 Hubs + 9 Branches across 3 demo courier orgs)
```

- **Reference Master vs Active Scope:** `geo_states`, `geo_districts`, `service_zones`, and `geo_localities` store geographical definitions independently of operational activations. Other Tamil Nadu districts remain inactive (`is_operational = false`, `activation_status = "INACTIVE"`) until explicitly activated by Super Admin.
- **Database Schema (`4d5e6f7a8b9c_phase18_1_regional_architecture.py`):** Adds `geo_states`, `geo_districts`, `service_zones`, `geo_localities`, `region_activation_policies`, `organization_service_regions`, `branch_service_areas`, and optional `district_id`, `service_zone_id`, `facility_type` columns on `branches`.

---

## Configuration Precedence & Environment Separation

| Precedence | Source | Authority |
|---|---|---|
| 1 | Security Invariants (`ENVIRONMENT=production`) | Always rejects demo accounts, `DEMO_DATA_ENABLED=true`, simulated GPS, test OTPs, and sandbox payments |
| 2 | Database `RegionActivationPolicy` (`policy_key="default"`) | Governs runtime `active_districts`, `allow_inter_district_shipments`, and dynamic district activation/draining without restarts |
| 3 | Environment Config (`backend/app/core/config.py`, `.env.virudhunagar.example`) | Sets bootstrap defaults (`DEPLOYMENT_PROFILE=virudhunagar_prototype`, `ACTIVE_STATE=TN`, `ACTIVE_DISTRICTS=VIRUDHUNAGAR`, `ALLOW_INTER_DISTRICT_SHIPMENTS=false`) |

Default workflow mode remains **`LOGISTICS_WORKFLOW_MODE=manual`** (`AUTO_PICKUP_ASSIGNMENT_ENABLED=false`, `AUTO_LAST_MILE_ASSIGNMENT_ENABLED=false`). Automated GPFD dispatch remains opt-in per courier organization via `DispatchPolicy`.
