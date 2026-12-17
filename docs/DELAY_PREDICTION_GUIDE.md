# Phase 16 Shipment Delay Prediction & Risk Threshold Guide

## 1. Scope of Promised SLA Labels

- Delay classification targets (`target_is_delayed = 1[t_delivered > t_promised]`) are constructed **strictly** for shipments with an explicit promised deadline (`expected_delivery_date` or `delivery_window_end`).
- Shipments lacking a committed SLA are labeled `risk_level = "NO_SLA"` (`delay_probability = null`) rather than fabricated as on-time.
- `CANCELLED`, `RETURN_TO_ORIGIN`, `RETURN_IN_TRANSIT`, and `RETURNED_TO_SENDER` shipments are excluded from active transit SLA delay classification.

## 2. Algorithms & Imbalance Handling

`backend/app/ml/models/delay_model.py` trains and compares four CPU-efficient binary classifiers strictly on the chronological training partition (zero pre-split resampling):
- `LogisticRegression` (`class_weight="balanced"`, `max_iter=400`)
- `RandomForestClassifier` (`class_weight="balanced"`, depth `12`)
- `GradientBoostingClassifier`
- `HistGradientBoostingClassifier` (`class_weight="balanced"`)

## 3. Configurable Risk Tiers & Deduplicated Alerting

| Risk Tier | Probability Range | Operational Action & UI Labeling |
| :--- | :--- | :--- |
| **LOW** | $< 30\%$ | Green badge + CheckCircle icon ("LOW RISK") |
| **MEDIUM** | $30\% \le p < 60\%$ | Amber badge + AlertTriangle icon ("MEDIUM RISK") |
| **HIGH** | $60\% \le p < 80\%$ | Orange badge + ShieldAlert icon ("HIGH RISK"); triggers manager alert |
| **CRITICAL** | $\ge 80\%$ | Rose badge + AlertOctagon icon ("CRITICAL RISK"); triggers manager alert & customer ETA window notice when shifted $\ge 20\text{ min}$ |

Alerts use unique hourly `dedup_key` values (`mlrisk:{parcel_id}:{risk_level}:{YYYYMMDDHH}`) in both `ml_delay_risk_alerts` and `NotificationRecord` to prevent notification storms.
