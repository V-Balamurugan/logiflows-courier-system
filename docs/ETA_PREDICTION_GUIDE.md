# Phase 16 Stage-Aware ETA Prediction & Uncertainty Guide

## 1. Stage-Aware Total Duration Formulation

For any active shipment at stage $s$, the predicted remaining duration is decomposed over uncompleted applicable stages:

$$\hat{T}_{\text{rem}}(s) = \sum_{k \ge s, \, k \notin \text{Skipped}} \hat{d}_k$$

Stages in canonical order:
1. `PICKUP_ETA` — Dispatch assignment through physical pickup confirmation.
2. `ORIGIN_BRANCH_ETA` — Transit from pickup coordinates to origin branch inward scan.
3. `BRANCH_PROCESSING` — Sorting, consolidation, and manifest dispatch wait (skipped on local direct deliveries).
4. `LINEHAUL_ETA` — Inter-branch / inter-hub corridor travel (skipped on local direct deliveries).
5. `LAST_MILE_ETA` — Destination branch outward assignment to final receiver POD verification.

## 2. Deterministic Baseline (`DETERMINISTIC_BASELINE_V1`)

The stage-aware deterministic baseline computes $\hat{d}_k$ directly from OSRM / Haversine road travel distance, active vehicle speed profile, branch queue backlog & historical medians, and remaining stop counts. It serves automatically whenever:
- No verified `ACTIVE` ML model exists in `ml_model_registry`.
- Model checksum/HMAC verification fails.
- Live monitoring detects MAE degradation beyond `ML_MAX_MAE_DEGRADATION_SECONDS`.
- `ML_ENABLED=false` or inference raises an unexpected error.

## 3. Empirical Residual Prediction Intervals (`80%` Target Coverage)

Rather than presenting point timestamps as guarantees, LogiFlows computes asymmetric residual offsets $(q_{\alpha/2}, q_{1-\alpha/2})$ on held-out validation residuals $e_i = y_i - \hat{y}_i$ ($\alpha = 0.20$):

$$\text{Window} = \left[\hat{y} + q_{0.10}, \; \hat{y} + q_{0.90}\right]$$

Baseline predictions report `HEURISTIC_RANGE`, whereas promoted ML predictions report `EMPIRICAL_RESIDUAL_INTERVAL` with explicit calibration disclaimers.
