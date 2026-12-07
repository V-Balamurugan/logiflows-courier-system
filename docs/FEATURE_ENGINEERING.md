# Phase 16 Feature Engineering & Target Leakage Prevention

## 1. Point-in-Time Feature Groups (`45` Canonical Inputs)

- **Shipment Features (`10`):** `weight_kg`, `volumetric_weight_kg`, `volume_cbm`, `chargeable_weight_kg`, `creation_hour`, `day_of_week`, `is_weekend`, `elapsed_hours`, `completed_stages_count`, `remaining_stages_count`, plus categorical `service_type`, `delivery_priority`, `current_shipment_stage`.
- **Geographic & Route Features (`9`):** `road_distance_km`, `baseline_road_duration_minutes`, `remaining_distance_km`, `coordinate_confidence`, `is_interdistrict`, `origin_district`, `destination_district`, `origin_city`, `destination_city`, `route_provider`.
- **Branch & Hub Features (`6`):** `branch_pending_count`, `branch_sorting_backlog`, `branch_historical_processing_minutes` (strictly calculated using `completed_at < prediction_timestamp`), `branch_available_staff`, `branch_historical_delay_rate`, `manifest_waiting_minutes`.
- **Vehicle Features (`7`):** `vehicle_category`, `vehicle_max_weight_kg`, `vehicle_current_payload_kg`, `vehicle_utilization_pct`, `vehicle_assigned_stops`, `vehicle_remaining_route_km`, `vehicle_in_maintenance`.
- **Delivery Agent Operational Aggregates (`7`):** `agent_active_assignments`, `agent_pending_stops`, `agent_distance_to_pickup_km`, `agent_recent_workload`, `agent_historical_service_minutes`, `agent_gps_age_seconds`, `agent_gps_accuracy_m`.
- **Promised SLA Features (`2`):** `sla_total_budget_hours`, `sla_remaining_hours`.

## 2. Privacy & Leakage Guardrails (`assert_no_leakage_or_pii_columns`)

- **Strictly Excluded PII / Sensitive Data:** Sender/receiver names, phones, emails, street addresses, password hashes, OTP salts/digests, QR tokens, signature binary strings, and personal employee demographic attributes.
- **Strictly Excluded Post-Prediction Targets:** `actual_delivery_date`, `actual_duration_seconds`, `was_delayed_actual`, `pod_delivered_at`, and future GPS pings (`recorded_at > prediction_timestamp`).
- **Temporal Validation Check:** Every dataset row validates `feature_availability_timestamp <= prediction_timestamp <= target_observation_timestamp`.
