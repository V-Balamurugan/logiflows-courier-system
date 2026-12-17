"""Delay Classification Model Suite comparing Logistic, RandomForest, GradientBoosting & HistGradientBoosting."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd
from sklearn.ensemble import (
    GradientBoostingClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.pipeline import Pipeline

from app.ml.config import ALL_MODEL_FEATURES
from app.ml.evaluation import (
    compute_baseline_predictions_for_df,
    evaluate_classification_metrics,
    evaluate_sliced_classification,
)
from app.ml.preprocessing import build_preprocessor, prepare_feature_frame


def predict_delay_probability(pipeline: Pipeline, df: pd.DataFrame) -> np.ndarray:
    """Return calibrated-bounded delay probability in [0.0, 1.0]."""
    X = prepare_feature_frame(df)
    if hasattr(pipeline, "predict_proba"):
        probs = np.asarray(pipeline.predict_proba(X)[:, 1], dtype=float)
    else:
        probs = np.asarray(pipeline.predict(X), dtype=float)
    return np.clip(probs, 0.0, 1.0)


def _tune_f1_threshold(y_val: np.ndarray, val_prob: np.ndarray) -> float:
    best_th = 0.50
    best_f1 = -1.0
    for th in np.linspace(0.25, 0.75, 11):
        m = evaluate_classification_metrics(y_val, val_prob, threshold=float(th))
        if m["f1"] > best_f1:
            best_f1 = m["f1"]
            best_th = float(th)
    return round(best_th, 2)


def train_and_evaluate_delay_models(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    random_seed: int = 42,
) -> Dict[str, Any]:
    """
    Train delay classifiers ONLY on shipments that have a valid promised SLA deadline.
    Evaluates class imbalance cleanly via balanced class weights without resampling before split.
    """
    tr = train_df[train_df["has_promised_deadline"].astype(bool) & train_df["target_is_delayed"].notna()].copy()
    va = val_df[val_df["has_promised_deadline"].astype(bool) & val_df["target_is_delayed"].notna()].copy()
    te = test_df[test_df["has_promised_deadline"].astype(bool) & test_df["target_is_delayed"].notna()].copy()

    if len(tr) < 20 or len(va) < 6 or len(te) < 6 or tr["target_is_delayed"].nunique() < 2:
        raise ValueError(
            "Insufficient SLA-bounded labeled delay/on-time class variety in split to train delay classifier."
        )

    X_train = prepare_feature_frame(tr)
    y_train = tr["target_is_delayed"].astype(int).to_numpy()
    X_val = prepare_feature_frame(va)
    y_val = va["target_is_delayed"].astype(int).to_numpy()
    X_test = prepare_feature_frame(te)
    y_test = te["target_is_delayed"].astype(int).to_numpy()

    _, base_val_prob = compute_baseline_predictions_for_df(va)
    _, base_test_prob = compute_baseline_predictions_for_df(te)
    baseline_val_m = evaluate_classification_metrics(y_val, base_val_prob, threshold=0.50)
    baseline_test_m = evaluate_classification_metrics(y_test, base_test_prob, threshold=0.50)

    candidates: List[Tuple[str, Any, bool]] = [
        ("LogisticRegression", LogisticRegression(max_iter=400, class_weight="balanced", random_state=random_seed), True),
        (
            "RandomForestClassifier",
            RandomForestClassifier(
                n_estimators=40, max_depth=12, max_features="sqrt", min_samples_leaf=4, class_weight="balanced", random_state=random_seed, n_jobs=-1
            ),
            False,
        ),
        (
            "GradientBoostingClassifier",
            GradientBoostingClassifier(n_estimators=65, learning_rate=0.08, max_depth=4, random_state=random_seed),
            False,
        ),
        (
            "HistGradientBoostingClassifier",
            HistGradientBoostingClassifier(
                max_iter=90, learning_rate=0.08, max_depth=8, class_weight="balanced", random_state=random_seed
            ),
            False,
        ),
    ]

    results: List[Dict[str, Any]] = []
    fitted: Dict[str, Tuple[Pipeline, float]] = {}

    for algo_name, estimator, scale_num in candidates:
        t0 = time.perf_counter()
        pipe = Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(scale_numeric=scale_num)),
                ("classifier", estimator),
            ]
        )
        pipe.fit(X_train, y_train)
        val_prob = predict_delay_probability(pipe, X_val)
        tuned_th = _tune_f1_threshold(y_val, val_prob)
        test_prob = predict_delay_probability(pipe, X_test)
        fit_sec = round(time.perf_counter() - t0, 3)

        val_m = evaluate_classification_metrics(y_val, val_prob, threshold=tuned_th)
        test_m = evaluate_classification_metrics(y_test, test_prob, threshold=tuned_th)
        fitted[algo_name] = (pipe, tuned_th)
        results.append(
            {
                "algorithm": algo_name,
                "fit_seconds": fit_sec,
                "tuned_threshold": tuned_th,
                "validation": val_m,
                "test": test_m,
            }
        )

    # Prefer highest PR-AUC + lowest Brier score on held-out validation split
    def _rank_key(r: Dict[str, Any]) -> Tuple[float, float]:
        pr = r["validation"].get("pr_auc") or 0.0
        brier = r["validation"].get("brier_score") if r["validation"].get("brier_score") is not None else 1.0
        return (-float(pr), float(brier))

    results_sorted = sorted(results, key=_rank_key)
    winner_meta = results_sorted[0]
    winner_algo = winner_meta["algorithm"]
    winner_pipe, winner_th = fitted[winner_algo]

    test_winner_prob = predict_delay_probability(winner_pipe, X_test)
    sliced_eval = evaluate_sliced_classification(te, test_winner_prob, threshold=winner_th)

    winner_brier = float(winner_meta["test"]["brier_score"] if winner_meta["test"]["brier_score"] is not None else 1.0)
    base_brier = float(baseline_test_m["brier_score"] if baseline_test_m["brier_score"] is not None else 1.0)
    winner_pr = float(winner_meta["test"]["pr_auc"] or 0.0)
    base_pr = float(baseline_test_m["pr_auc"] or 0.0)
    beats_baseline = bool((winner_brier <= base_brier) or (winner_pr > base_pr))

    sample_X = X_val.iloc[: min(200, len(X_val))]
    sample_y = y_val[: min(200, len(y_val))]
    global_importance: List[Dict[str, Any]] = []
    try:
        perm = permutation_importance(
            winner_pipe,
            sample_X,
            sample_y,
            n_repeats=2,
            random_state=random_seed,
            scoring="roc_auc" if len(np.unique(sample_y)) >= 2 else "accuracy",
        )
        imp_pairs = sorted(
            zip(ALL_MODEL_FEATURES, perm.importances_mean),
            key=lambda x: abs(float(x[1])),
            reverse=True,
        )[:12]
        global_importance = [
            {"feature": fname, "importance_score": round(float(val), 4)} for fname, val in imp_pairs
        ]
    except Exception:
        global_importance = []

    return {
        "task_type": "DELAY_CLASSIFICATION",
        "selected_algorithm": winner_algo,
        "pipeline": winner_pipe,
        "tuned_threshold": winner_th,
        "beats_baseline": beats_baseline,
        "class_imbalance_report": {
            "train_positive_rate": round(float(y_train.mean()), 4),
            "val_positive_rate": round(float(y_val.mean()), 4),
            "test_positive_rate": round(float(y_test.mean()), 4),
            "mitigation": "class_weight=balanced (training split only; zero pre-split resampling)",
        },
        "baseline_comparison": {
            "baseline_algorithm": "DETERMINISTIC_BASELINE_V1",
            "baseline_val": baseline_val_m,
            "baseline_test": baseline_test_m,
            "selected_test": winner_meta["test"],
            "brier_improvement": round(base_brier - winner_brier, 4),
        },
        "algorithms_compared": results_sorted,
        "evaluation_metrics": {
            "validation": winner_meta["validation"],
            "test": winner_meta["test"],
            "slices": sliced_eval,
            "brier_check": round(float(brier_score_loss(y_test, test_winner_prob)), 4),
        },
        "global_importance": global_importance,
    }
