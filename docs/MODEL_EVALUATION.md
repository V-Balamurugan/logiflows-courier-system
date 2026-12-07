# Phase 16 Model Evaluation & Experimental Benchmark Report

> **Provenance Disclaimer:** Verified operational completed history in the workspace database currently totals `< 50` non-demo deliveries (`54` total delivered parcels across mostly demo seeds, alongside `2,238` Tamil Nadu CSV directory company records). Therefore, all trained ML metrics below measure controlled synthetic Tamil Nadu scenario generalization (`data_source="SYNTHETIC"`) on unseen chronological test splits (`15%`). These metrics do **not** claim live real-world field accuracy until live deliveries exceed `ML_MIN_TRAINING_RECORDS`.

## 1. Benchmark Setup (`backend/scripts/evaluate_phase16_models.py`)

- **Chronological Shipment Split:** Oldest `70%` train / next `15%` validation / latest `15%` held-out test (`0` overlapping `shipment_id` across partitions).
- **Features:** `45` point-in-time sanitized inputs (`FEATURE_SCHEMA_VERSION=1.0.0`), zero PII and zero future columns.
- **CPU Inference Latency Measured (`10,000`-shipment winner):** `32.33 ms` mean single inference (`50` iterations) and `44.41 ms` for `500`-row batch inference.

## 2. ETA Regression Model Comparison (`END_TO_END_ETA`)

### A. 5,000 Synthetic Shipments (`23,586` Snapshots — `16,504` train / `3,558` val / `3,524` test)

| Algorithm | Fit Time (s) | Test MAE (min) | Test RMSE (min) | Test MedAE (min) | Test $R^2$ | Within $\pm 30\text{m}$ | Within $\pm 60\text{m}$ |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Deterministic Baseline (`DETERMINISTIC_BASELINE_V1`)** | — | `134.17` | `186.76` | `89.81` | `0.7185` | `23.18%` | `39.84%` |
| **HistGradientBoostingRegressor (Selected)** | `2.83` | **`24.18`** | **`35.78`** | **`16.60`** | **`0.9897`** | **`74.21%`** | **`92.68%`** |
| RandomForestRegressor | `4.93` | `27.26` | `39.83` | `18.10` | `0.9872` | `69.78%` | `89.53%` |
| GradientBoostingRegressor | `29.61` | `27.72` | `39.61` | `19.38` | `0.9873` | `68.33%` | `89.39%` |
| LinearRegression | `1.60` | `27.89` | `39.18` | `20.52` | `0.9876` | `67.51%` | `90.24%` |
| RidgeRegression | `1.08` | `28.01` | `39.35` | `20.68` | `0.9875` | `67.22%` | `90.12%` |

- **80% Empirical Residual Prediction Interval Coverage (Unseen Test):** **`80.45%`** (`74.19 min` mean interval width).
- **Sliced Regression MAE (5k Test Set):**
  - `corridor:local` (`n=904`): **`16.48 min`** (`89.71%` within $\pm 30\text{m}$)
  - `corridor:interdistrict` (`n=2,620`): **`26.84 min`** (`68.85%` within $\pm 30\text{m}$)
  - `stage:LAST_MILE_ETA` (`n=750`): `17.29 min` | `stage:PICKUP_ETA` (`n=750`): `26.82 min` | `stage:LINEHAUL_ETA` (`n=524`): `27.95 min`
  - `vehicle:BIKE` (`n=880`): `16.42 min` | `vehicle:VAN` (`n=24`): `18.57 min`

### B. 10,000 Synthetic Shipments (`47,222` Snapshots — `33,057` train / `7,076` val / `7,089` test)

- **Selected Winner:** `HistGradientBoostingRegressor` (`fit=5.47s`, Test MAE **`23.15 min`**, Test RMSE **`35.17 min`**, Test MedAE **`15.46 min`**, $R^2$ **`0.9899`**, `77.02%` within $\pm 30\text{m}$ vs Deterministic Baseline `136.99 min` MAE).
- Note on small slices: `vehicle:VAN` (`n=12`) is explicitly flagged `insufficient_samples=True` (`< 20` samples).

## 3. Delay Risk Classification Comparison (`DELAY_CLASSIFICATION`)

### A. 5,000 Synthetic Shipments (`3,307` SLA-Bounded Test Snapshots, `7.71%` Delayed Rate)

| Algorithm | Fit Time (s) | Threshold | Precision | Recall | F1 | ROC-AUC | PR-AUC | Brier Score |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Deterministic Baseline Heuristic** | — | `0.50` | `0.9939` | `0.6353` | `0.7751` | `0.9977` | `0.9750` | `0.0188` |
| **HistGradientBoostingClassifier (Selected)** | `8.29` | `0.25` | `0.8909` | `0.9608` | `0.9245` | `0.9958` | `0.9210` | `0.0113` |
| GradientBoostingClassifier | `32.95` | `0.45` | `0.9245` | `0.9608` | `0.9423` | `0.9977` | `0.9693` | `0.0096` |
| RandomForestClassifier | `1.09` | `0.60` | `0.8710` | `0.9529` | `0.9101` | `0.9978` | `0.9727` | `0.0117` |
| LogisticRegression | `1.30` | `0.65` | `0.8819` | `0.9373` | `0.9087` | `0.9980` | `0.9799` | `0.0112` |

### B. 10,000 Synthetic Shipments (`6,693` SLA-Bounded Test Snapshots, `8.44%` Delayed Rate)

- **Selected Winner (`LogisticRegression`, tuned threshold `0.75`):** Fit `2.29s`, Precision `0.9306`, Recall `0.9735`, F1 **`0.9516`**, ROC-AUC **`0.9992`**, PR-AUC **`0.9922`**, Brier **`0.0089`** (vs Baseline Recall `0.5965`, F1 `0.7472`, Brier `0.0223`; Confusion Matrix: `TN=6087, FP=41, FN=15, TP=550`).
