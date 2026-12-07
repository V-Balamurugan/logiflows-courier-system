"""ETA Regression Model Suite comparing Linear, Ridge, RandomForest, GradientBoosting & HistGradientBoosting."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd
from sklearn.ensemble import (
    GradientBoostingRegressor,
    HistGradientBoostingRegressor,
    RandomForestRegressor,
)
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import Pipeline

from app.ml.config import ALL_MODEL_FEATURES
from app.ml.evaluation import (
    compute_baseline_predictions_for_df,
    compute_empirical_residual_quantiles,
    evaluate_interval_coverage,
    evaluate_regression_metrics,
    evaluate_sliced_regression,
)
from app.ml.preprocessing import build_preprocessor, prepare_feature_frame


def predict_positive_eta(pipeline: Pipeline, df: pd.DataFrame) -> np.ndarray:
    """Run fitted ETA regression pipeline and clamp predictions safely to >= 60s."""
    X = prepare_feature_frame(df)
    preds = np.asarray(pipeline.predict(X), dtype=float)
    return np.maximum(60.0, preds)


def train_and_evaluate_eta_models(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    random_seed: int = 42,
) -> Dict[str, Any]:
    """
    Train 5 candidate ETA regressors strictly on train_df, select best on val_df MAE,
    evaluate on unseen test_df against the deterministic baseline, compute residual
    prediction intervals on val_df, and extract permutation feature importance.
    """
    X_train = prepare_feature_frame(train_df)
    y_train = np.maximum(60.0, train_df["target_remaining_seconds"].astype(float).to_numpy())
    X_val = prepare_feature_frame(val_df)
    y_val = np.maximum(60.0, val_df["target_remaining_seconds"].astype(float).to_numpy())
    X_test = prepare_feature_frame(test_df)
    y_test = np.maximum(60.0, test_df["target_remaining_seconds"].astype(float).to_numpy())

    # Deterministic baseline benchmark on val & test
    base_val_pred, _ = compute_baseline_predictions_for_df(val_df)
    base_test_pred, _ = compute_baseline_predictions_for_df(test_df)
    baseline_val_metrics = evaluate_regression_metrics(y_val, base_val_pred)
    baseline_test_metrics = evaluate_regression_metrics(y_test, base_test_pred)

    candidates: List[Tuple[str, Any, bool]] = [
        ("LinearRegression", LinearRegression(), True),
        ("RidgeRegression", Ridge(alpha=2.0), True),
        (
            "RandomForestRegressor",
            RandomForestRegressor(n_estimators=40, max_depth=12, max_features=0.7, min_samples_leaf=4, random_state=random_seed, n_jobs=-1),
            False,
        ),
        (
            "GradientBoostingRegressor",
            GradientBoostingRegressor(n_estimators=65, learning_rate=0.08, max_depth=4, random_state=random_seed),
            False,
        ),
        (
            "HistGradientBoostingRegressor",
            HistGradientBoostingRegressor(max_iter=90, learning_rate=0.08, max_depth=8, random_state=random_seed),
            False,
        ),
    ]

    results: List[Dict[str, Any]] = []
    fitted_pipelines: Dict[str, Pipeline] = {}

    for algo_name, estimator, scale_num in candidates:
        t0 = time.perf_counter()
        pipe = Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(scale_numeric=scale_num)),
                ("regressor", estimator),
            ]
        )
        pipe.fit(X_train, y_train)
        val_pred = predict_positive_eta(pipe, X_val)
        test_pred = predict_positive_eta(pipe, X_test)
        fit_sec = round(time.perf_counter() - t0, 3)

        val_m = evaluate_regression_metrics(y_val, val_pred)
        test_m = evaluate_regression_metrics(y_test, test_pred)
        fitted_pipelines[algo_name] = pipe
        results.append(
            {
                "algorithm": algo_name,
                "fit_seconds": fit_sec,
                "validation": val_m,
                "test": test_m,
            }
        )

    # Select solely based on held-out validation MAE (never training score!)
    results_sorted = sorted(results, key=lambda r: float(r["validation"]["mae_seconds"]))
    winner_meta = results_sorted[0]
    winner_algo = winner_meta["algorithm"]
    winner_pipe = fitted_pipelines[winner_algo]

    val_winner_pred = predict_positive_eta(winner_pipe, X_val)
    test_winner_pred = predict_positive_eta(winner_pipe, X_test)
    residual_quantiles = compute_empirical_residual_quantiles(y_val, val_winner_pred, confidence=0.80)
    interval_eval = evaluate_interval_coverage(y_test, test_winner_pred, residual_quantiles)
    sliced_eval = evaluate_sliced_regression(test_df, test_winner_pred)

    beats_baseline = bool(winner_meta["test"]["mae_seconds"] < baseline_test_metrics["mae_seconds"])

    # Compute global permutation importance on bounded held-out sample (max 250 rows for CPU speed)
    sample_X = X_val.iloc[: min(250, len(X_val))]
    sample_y = y_val[: min(250, len(y_val))]
    global_importance: List[Dict[str, Any]] = []
    try:
        perm = permutation_importance(
            winner_pipe,
            sample_X,
            sample_y,
            n_repeats=2,
            random_state=random_seed,
            scoring="neg_mean_absolute_error",
        )
        imp_pairs = sorted(
            zip(ALL_MODEL_FEATURES, perm.importances_mean),
            key=lambda x: abs(float(x[1])),
            reverse=True,
        )[:12]
        global_importance = [
            {"feature": fname, "importance_mae_seconds": round(float(val), 2)} for fname, val in imp_pairs
        ]
    except Exception:
        global_importance = []

    return {
        "task_type": "END_TO_END_ETA",
        "selected_algorithm": winner_algo,
        "pipeline": winner_pipe,
        "beats_baseline": beats_baseline,
        "baseline_comparison": {
            "baseline_algorithm": "DETERMINISTIC_BASELINE_V1",
            "baseline_val": baseline_val_metrics,
            "baseline_test": baseline_test_metrics,
            "selected_test": winner_meta["test"],
            "mae_improvement_seconds": round(
                float(baseline_test_metrics["mae_seconds"]) - float(winner_meta["test"]["mae_seconds"]), 2
            ),
        },
        "algorithms_compared": results_sorted,
        "evaluation_metrics": {
            "validation": winner_meta["validation"],
            "test": winner_meta["test"],
            "uncertainty_interval": interval_eval,
            "slices": sliced_eval,
        },
        "residual_quantiles": residual_quantiles,
        "global_importance": global_importance,
    }
