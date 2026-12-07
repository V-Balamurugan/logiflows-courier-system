"""Standalone Phase 16 benchmark & model comparison runner reporting actual measured metrics on CPU."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ml.data_extraction import generate_synthetic_tamil_nadu_dataset
from app.ml.data_validation import validate_dataset
from app.ml.evaluation import chronological_shipment_split
from app.ml.models.delay_model import train_and_evaluate_delay_models
from app.ml.models.eta_model import predict_positive_eta, train_and_evaluate_eta_models
from app.ml.baseline import predict_baseline


def main() -> None:
    report = {}
    for n_shipments in (5000, 10000):
        t_gen = time.perf_counter()
        df = generate_synthetic_tamil_nadu_dataset(shipment_count=n_shipments, random_seed=42)
        val_info = validate_dataset(df)
        train_df, val_df, test_df = chronological_shipment_split(df)

        t_eta = time.perf_counter()
        eta_res = train_and_evaluate_eta_models(train_df, val_df, test_df, random_seed=42)
        eta_sec = round(time.perf_counter() - t_eta, 2)

        t_delay = time.perf_counter()
        delay_res = train_and_evaluate_delay_models(train_df, val_df, test_df, random_seed=42)
        delay_sec = round(time.perf_counter() - t_delay, 2)

        # Single & batch inference latency test
        single_row = test_df.iloc[[0]]
        t_inf = time.perf_counter()
        for _ in range(50):
            _ = predict_positive_eta(eta_res["pipeline"], single_row)
        single_ms = round(((time.perf_counter() - t_inf) / 50.0) * 1000.0, 2)

        t_batch = time.perf_counter()
        _ = predict_positive_eta(eta_res["pipeline"], test_df.iloc[:500])
        batch_500_ms = round((time.perf_counter() - t_batch) * 1000.0, 2)

        report[f"synthetic_{n_shipments}_shipments"] = {
            "total_snapshot_rows": val_info["record_count"],
            "feature_count": val_info["feature_count"],
            "splits": {"train": len(train_df), "val": len(val_df), "test": len(test_df)},
            "eta_training_seconds": eta_sec,
            "eta_selected_algorithm": eta_res["selected_algorithm"],
            "eta_beats_baseline": eta_res["beats_baseline"],
            "eta_baseline_test": eta_res["baseline_comparison"]["baseline_test"],
            "eta_algorithms": [
                {"algorithm": r["algorithm"], "fit_seconds": r["fit_seconds"], "val_mae_sec": r["validation"]["mae_seconds"], "test": r["test"]}
                for r in eta_res["algorithms_compared"]
            ],
            "eta_uncertainty_interval": eta_res["evaluation_metrics"]["uncertainty_interval"],
            "eta_slices": eta_res["evaluation_metrics"]["slices"],
            "delay_training_seconds": delay_sec,
            "delay_selected_algorithm": delay_res["selected_algorithm"],
            "delay_beats_baseline": delay_res["beats_baseline"],
            "delay_baseline_test": delay_res["baseline_comparison"]["baseline_test"],
            "delay_algorithms": [
                {"algorithm": r["algorithm"], "fit_seconds": r["fit_seconds"], "test": r["test"]}
                for r in delay_res["algorithms_compared"]
            ],
            "latency_single_inference_ms": single_ms,
            "latency_batch_500_ms": batch_500_ms,
            "elapsed_total_sec": round(time.perf_counter() - t_gen, 2),
        }

    out_path = Path(__file__).resolve().parents[1] / "ml_benchmark_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Benchmark saved to {out_path}")
    print(json.dumps({k: {"rows": v["total_snapshot_rows"], "eta_winner": v["eta_selected_algorithm"], "eta_beats_base": v["eta_beats_baseline"], "eta_test_mae_m": v["eta_algorithms"][0]["test"]["mae_minutes"], "base_test_mae_m": v["eta_baseline_test"]["mae_minutes"], "delay_winner": v["delay_selected_algorithm"], "delay_roc_auc": v["delay_algorithms"][0]["test"]["roc_auc"], "single_ms": v["latency_single_inference_ms"]} for k, v in report.items()}, indent=2))


if __name__ == "__main__":
    main()
