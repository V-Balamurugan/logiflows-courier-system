"""Chronological shipment-grouped splitting, regression/classification metrics, slices & uncertainty calibration."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    median_absolute_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)

from app.ml.baseline import predict_baseline


def chronological_shipment_split(
    df: pd.DataFrame,
    *,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Split dataset strictly chronologically by unique shipment ID (70/15/15) so snapshots
    of the same parcel never span across train, validation, or test partitions.
    """
    work = df.copy()
    work["_pred_ts"] = pd.to_datetime(work["prediction_timestamp"], utc=True, format="ISO8601")

    ship_order = (
        work.groupby("shipment_id", as_index=False)["_pred_ts"]
        .min()
        .sort_values(["_pred_ts", "shipment_id"], ascending=[True, True])
        .reset_index(drop=True)
    )
    n_ships = len(ship_order)
    if n_ships < 6:
        raise ValueError(f"At least 6 distinct shipments required for chronological 70/15/15 split, got {n_ships}")

    train_end = max(1, int(round(n_ships * train_frac)))
    val_end = max(train_end + 1, int(round(n_ships * (train_frac + val_frac))))
    val_end = min(val_end, n_ships - 1)

    train_ids = set(ship_order.iloc[:train_end]["shipment_id"].tolist())
    val_ids = set(ship_order.iloc[train_end:val_end]["shipment_id"].tolist())
    test_ids = set(ship_order.iloc[val_end:]["shipment_id"].tolist())

    train_df = work[work["shipment_id"].isin(train_ids)].drop(columns=["_pred_ts"]).reset_index(drop=True)
    val_df = work[work["shipment_id"].isin(val_ids)].drop(columns=["_pred_ts"]).reset_index(drop=True)
    test_df = work[work["shipment_id"].isin(test_ids)].drop(columns=["_pred_ts"]).reset_index(drop=True)
    return train_df, val_df, test_df


def evaluate_regression_metrics(y_true_sec: np.ndarray, y_pred_sec: np.ndarray) -> Dict[str, Any]:
    """Compute MAE, RMSE, MedAE, R2, and tolerance accuracy bands in seconds and minutes."""
    yt = np.asarray(y_true_sec, dtype=float)
    yp = np.maximum(60.0, np.asarray(y_pred_sec, dtype=float))
    abs_err = np.abs(yt - yp)

    mae_sec = float(mean_absolute_error(yt, yp))
    rmse_sec = float(np.sqrt(np.mean((yt - yp) ** 2)))
    medae_sec = float(median_absolute_error(yt, yp))
    r2_val = float(r2_score(yt, yp)) if len(yt) >= 2 and np.std(yt) > 0 else None

    return {
        "sample_count": int(len(yt)),
        "mae_seconds": round(mae_sec, 2),
        "mae_minutes": round(mae_sec / 60.0, 2),
        "rmse_seconds": round(rmse_sec, 2),
        "rmse_minutes": round(rmse_sec / 60.0, 2),
        "medae_seconds": round(medae_sec, 2),
        "medae_minutes": round(medae_sec / 60.0, 2),
        "r2": round(r2_val, 4) if r2_val is not None else None,
        "within_15m_pct": round(float(np.mean(abs_err <= 900.0)) * 100.0, 2),
        "within_30m_pct": round(float(np.mean(abs_err <= 1800.0)) * 100.0, 2),
        "within_60m_pct": round(float(np.mean(abs_err <= 3600.0)) * 100.0, 2),
        "within_120m_pct": round(float(np.mean(abs_err <= 7200.0)) * 100.0, 2),
    }


def compute_baseline_predictions_for_df(df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
    """Run deterministic baseline across a DataFrame to produce directly comparable test metrics."""
    etas: List[float] = []
    probs: List[float] = []
    for row in df.to_dict(orient="records"):
        res = predict_baseline(
            row,
            meta={
                "prediction_timestamp": row["prediction_timestamp"],
                "current_shipment_stage": row["current_shipment_stage"],
                "is_interdistrict": int(row.get("is_interdistrict", 0)) == 1,
                "has_promised_deadline": bool(row.get("has_promised_deadline", False)),
            },
        )
        etas.append(float(res["predicted_duration_seconds"]))
        probs.append(float(res["delay_probability"]) if res["delay_probability"] is not None else 0.0)
    return np.asarray(etas, dtype=float), np.asarray(probs, dtype=float)


def compute_empirical_residual_quantiles(
    y_val_true_sec: np.ndarray,
    y_val_pred_sec: np.ndarray,
    *,
    confidence: float = 0.80,
) -> Dict[str, float]:
    """Compute asymmetric empirical residual quantiles on validation errors for conformal/empirical intervals."""
    residuals = np.asarray(y_val_true_sec, dtype=float) - np.asarray(y_val_pred_sec, dtype=float)
    alpha = max(0.02, min(0.5, 1.0 - confidence))
    low_q = float(np.quantile(residuals, alpha / 2.0))
    high_q = float(np.quantile(residuals, 1.0 - (alpha / 2.0)))
    return {
        "confidence": float(confidence),
        "lower_residual_offset_sec": round(low_q, 2),
        "upper_residual_offset_sec": round(high_q, 2),
        "median_residual_sec": round(float(np.median(residuals)), 2),
    }


def evaluate_interval_coverage(
    y_test_true_sec: np.ndarray,
    y_test_pred_sec: np.ndarray,
    residual_quantiles: Dict[str, float],
) -> Dict[str, float]:
    """Evaluate empirical residual interval coverage on unseen test shipments."""
    yt = np.asarray(y_test_true_sec, dtype=float)
    yp = np.maximum(60.0, np.asarray(y_test_pred_sec, dtype=float))
    low = np.maximum(60.0, yp + float(residual_quantiles["lower_residual_offset_sec"]))
    high = np.maximum(low + 60.0, yp + float(residual_quantiles["upper_residual_offset_sec"]))
    covered = (yt >= low) & (yt <= high)
    return {
        "target_confidence": float(residual_quantiles["confidence"]),
        "empirical_test_coverage_pct": round(float(np.mean(covered)) * 100.0, 2),
        "mean_interval_width_minutes": round(float(np.mean(high - low) / 60.0), 2),
    }


def evaluate_sliced_regression(df: pd.DataFrame, y_pred_sec: np.ndarray) -> Dict[str, Dict[str, Any]]:
    """Report regression accuracy honestly per corridor scope, stage, vehicle category & service type."""
    slices: Dict[str, Dict[str, Any]] = {}
    work = df.copy()
    work["_y_true"] = work["target_remaining_seconds"].astype(float)
    work["_y_pred"] = np.maximum(60.0, np.asarray(y_pred_sec, dtype=float))

    def _add_slice(label: str, sub: pd.DataFrame) -> None:
        if len(sub) < 5:
            slices[label] = {
                "sample_count": int(len(sub)),
                "insufficient_samples": True,
                "note": "Insufficient evaluation samples (<5) for reliable statistics",
            }
            return
        m = evaluate_regression_metrics(sub["_y_true"].to_numpy(), sub["_y_pred"].to_numpy())
        m["insufficient_samples"] = len(sub) < 20
        slices[label] = m

    _add_slice("corridor:local", work[work["is_interdistrict"] == 0])
    _add_slice("corridor:interdistrict", work[work["is_interdistrict"] == 1])
    for st in sorted(work["current_shipment_stage"].astype(str).unique()):
        _add_slice(f"stage:{st}", work[work["current_shipment_stage"].astype(str) == st])
    for svc in sorted(work["service_type"].astype(str).unique()):
        _add_slice(f"service:{svc}", work[work["service_type"].astype(str) == svc])
    for vc in sorted(work["vehicle_category"].astype(str).unique()):
        _add_slice(f"vehicle:{vc}", work[work["vehicle_category"].astype(str) == vc])
    return slices


def evaluate_classification_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    *,
    threshold: float = 0.50,
) -> Dict[str, Any]:
    """Evaluate delay classification precision, recall, F1, ROC-AUC, PR-AUC, Brier & calibration."""
    yt = np.asarray(y_true, dtype=int)
    yp = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    y_hat = (yp >= threshold).astype(int)

    unique_classes = np.unique(yt)
    roc_auc = float(roc_auc_score(yt, yp)) if len(unique_classes) >= 2 else None
    pr_auc = float(average_precision_score(yt, yp)) if len(unique_classes) >= 2 else None
    brier = float(brier_score_loss(yt, yp)) if len(yt) > 0 else None

    cm = confusion_matrix(yt, y_hat, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))

    # 5-bin probability calibration curve summary
    calib_bins: List[Dict[str, Any]] = []
    edges = np.linspace(0.0, 1.0, 6)
    for idx in range(len(edges) - 1):
        lo, hi = float(edges[idx]), float(edges[idx + 1])
        mask = (yp >= lo) & (yp < hi if idx < len(edges) - 2 else yp <= hi)
        if bool(mask.any()):
            calib_bins.append(
                {
                    "bin": f"{lo:.1f}-{hi:.1f}",
                    "count": int(mask.sum()),
                    "mean_predicted_prob": round(float(yp[mask].mean()), 4),
                    "observed_delay_rate": round(float(yt[mask].mean()), 4),
                }
            )

    return {
        "sample_count": int(len(yt)),
        "positive_count": int(yt.sum()),
        "positive_rate": round(float(yt.mean()), 4) if len(yt) else 0.0,
        "threshold": float(threshold),
        "precision": round(float(precision_score(yt, y_hat, zero_division=0)), 4),
        "recall": round(float(recall_score(yt, y_hat, zero_division=0)), 4),
        "f1": round(float(f1_score(yt, y_hat, zero_division=0)), 4),
        "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
        "pr_auc": round(pr_auc, 4) if pr_auc is not None else None,
        "brier_score": round(brier, 4) if brier is not None else None,
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "calibration_bins": calib_bins,
    }


def evaluate_sliced_classification(df: pd.DataFrame, y_prob: np.ndarray, threshold: float = 0.50) -> Dict[str, Dict[str, Any]]:
    """Slice delay classification metrics across local vs interdistrict & service types."""
    slices: Dict[str, Dict[str, Any]] = {}
    work = df.copy()
    work["_prob"] = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    for label, cond in [
        ("corridor:local", work["is_interdistrict"] == 0),
        ("corridor:interdistrict", work["is_interdistrict"] == 1),
    ]:
        sub = work[cond]
        if len(sub) < 10 or sub["target_is_delayed"].nunique() < 2:
            slices[label] = {"sample_count": int(len(sub)), "insufficient_samples": True}
        else:
            m = evaluate_classification_metrics(
                sub["target_is_delayed"].astype(int).to_numpy(),
                sub["_prob"].to_numpy(),
                threshold=threshold,
            )
            m["insufficient_samples"] = len(sub) < 25
            slices[label] = m
    for svc in sorted(work["service_type"].astype(str).unique()):
        sub = work[work["service_type"].astype(str) == svc]
        if len(sub) < 10 or sub["target_is_delayed"].nunique() < 2:
            slices[f"service:{svc}"] = {"sample_count": int(len(sub)), "insufficient_samples": True}
        else:
            m = evaluate_classification_metrics(
                sub["target_is_delayed"].astype(int).to_numpy(),
                sub["_prob"].to_numpy(),
                threshold=threshold,
            )
            m["insufficient_samples"] = len(sub) < 25
            slices[f"service:{svc}"] = m
    return slices
