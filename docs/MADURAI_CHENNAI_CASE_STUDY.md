# Madurai -> Chennai End-to-End Case Study (Phase 15)

## Scenario Definition
- **Origin Doorstep Pin:** `24 80 Feet Road, Anna Nagar, Madurai` (`9.9219, 78.1449`, PIN `625020`, `Madurai` District)
- **Destination Doorstep Pin:** `114 Velachery Main Road, Velachery, Chennai` (`12.9791, 80.2185`, PIN `600042`, `Chennai` District)
- **Network:** `Madurai Anna Nagar Branch` (`MDU-ANN-CS`) -> `Madurai Regional Sorting Hub` (`MDU-HUB-CS`) -> `Chennai Guindy Regional Hub` (`CHN-HUB-CS`) -> `Chennai Velachery Branch` (`CHN-VEL-CS`)
- **Executable Reproducer:** `python -m app.cli seed-madurai-chennai-case-study` (`backend/app/services/madurai_chennai_case_study.py`)

## Observed Execution Summary (Verified on Local DB & Test Suite)
- **38 Service Areas Seeded:** Confirmed `38` district `ServiceArea` rows provisioned.
- **Origin Branch Selected:** `Madurai Anna Nagar Branch` (skipped busy/inactive closer candidates).
- **Rapido Privacy Check:** `pre_accept_pii_masked = True`, unlocked `post_accept_pii_masked = False` only after `accept_offer`.
- **75m Geofence & Destination Auto-Switch:** `Arrived at Sender` verified within 75m; `verify_and_pickup_parcel` returned `destination_switched = True` and activated route to `Madurai Anna Nagar Branch`; `handover_at_origin_branch` returned `agent_capacity_released = True`.
- **Inter-Hub & Last-Mile Completion:** 6 connected legs (`PICKUP_TO_SENDER`, `PICKUP_TO_BRANCH`, `BRANCH_TO_ORIGIN_HUB`, `HUB_TO_HUB`, `DEST_HUB_TO_BRANCH`, `LAST_MILE_TO_RECEIVER`) completed end-to-end (`final_parcel_status = DELIVERED`, `journey_status = COMPLETED`, `all_legs_completed = True`).
- **Public Tracking Safety:** Verified unauthenticated `/api/v1/tracking/public/{tracking_number}/journey` masked agent identities and phone PII cleanly.
