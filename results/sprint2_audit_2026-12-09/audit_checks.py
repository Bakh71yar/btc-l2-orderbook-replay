"""Audit frozen Sprint 2 artifacts without refitting or overwriting the study.

Run from the repository root with .venv/bin/python. Economic comparisons are
scale diagnostics, not a strategy, transaction-cost backtest or PnL estimate.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


OUT = Path(__file__).resolve().parent
RESULTS = Path("results/sprint2")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def midnight(day):
    return int(pd.Timestamp(day, tz="UTC").timestamp() * 1000)


def utc(timestamp):
    return pd.to_datetime(int(timestamp), unit="ms", utc=True).isoformat()


def main():
    protocol = json.loads((RESULTS / "protocol.json").read_text())
    metadata = json.loads((RESULTS / "run_metadata.json").read_text())
    source_checks = {
        name: sha256(name) == digest
        for name, digest in protocol["runtime_research_source_sha256"].items()
    }
    input_checks = {
        row["path"]: sha256(row["path"]) == row["sha256"]
        for row in protocol["inputs"]
    }
    artifact_checks = {
        name: sha256(RESULTS / name) == digest
        for name, digest in metadata["artifact_sha256"].items()
    }
    assert all(source_checks.values()) and all(input_checks.values())
    assert all(artifact_checks.values())

    columns = ["t_ms", "mid", "own_ret_100ms", "obi5", "y_1000"]
    frames = {
        Path(row["path"]).stem: pd.read_parquet(row["path"], columns=columns)
        for row in protocol["inputs"]
    }
    coefficients = pd.read_csv(RESULTS / "coefficients.csv")
    coefficients = coefficients[
        (coefficients.model == "obi5") & (coefficients.horizon_ms == 1000)
    ]
    pooled = pd.read_csv(RESULTS / "pooled_metrics.csv")
    metric = pooled[(pooled.model == "obi5") & (pooled.horizon_ms == 1000)].iloc[0]
    predictions, prices, targets, fold_records = [], [], [], []
    calibration_end = midnight(min(frames)) + 3_600_101
    for split in protocol["folds"]:
        day = split["test_day"]
        fold = f"{split['train_days'][0]}..{split['train_days'][-1]}->{day}"
        test = frames[day]
        finite = np.isfinite(test[["own_ret_100ms", "obi5", "y_1000"]]).all(axis=1)
        mask = finite & (test.t_ms < midnight(day) + 86_400_000 - 1000)
        test = test.loc[mask]
        selected = coefficients[coefficients.fold == fold]
        assert len(selected) == 2
        prediction = np.full(len(test), selected.intercept_bp.iloc[0])
        for row in selected.itertuples():
            prediction += ((test[row.feature].to_numpy() - row.train_mean)
                           / row.train_scale * row.coefficient_per_train_sd)
        train_count = 0
        last_train_anchor = -1
        for train_day in split["train_days"]:
            train = frames[train_day]
            good = np.isfinite(train[["own_ret_100ms", "obi5", "y_1000"]]).all(axis=1)
            good &= (train.t_ms >= calibration_end) & (train.t_ms < midnight(day) - 1000)
            train_count += int(good.sum())
            last_train_anchor = max(last_train_anchor, int(train.loc[good, "t_ms"].max()))
        assert train_count == int(selected.train_n.iloc[0])
        assert last_train_anchor + 1000 < midnight(day)
        assert int(test.t_ms.max()) + 1000 < midnight(day) + 86_400_000
        fold_records.append({
            "test_day": day, "train_days": split["train_days"],
            "train_n": train_count, "test_n": len(test),
            "last_train_anchor_utc": utc(last_train_anchor),
            "last_train_nominal_label_endpoint_utc": utc(last_train_anchor + 1000),
            "test_start_utc": utc(test.t_ms.iloc[0]),
            "test_last_anchor_utc": utc(test.t_ms.iloc[-1]),
            "test_last_nominal_label_endpoint_utc": utc(test.t_ms.iloc[-1] + 1000),
        })
        predictions.append(prediction)
        prices.append(test.mid.to_numpy())
        targets.append(test.y_1000.to_numpy())
    prediction = np.concatenate(predictions)
    price = np.concatenate(prices)
    target = np.concatenate(targets)
    assert len(target) == int(metric.test_n)
    reconstructed_mse = float(np.mean((target - prediction) ** 2))
    assert np.isclose(reconstructed_mse, metric.mse_bp2, rtol=1e-12)
    control_rmse = float(np.sqrt(metric.baseline_mse_bp2))
    model_rmse = float(np.sqrt(metric.mse_bp2))
    delta_rmse = control_rmse - model_rmse
    median_price = float(np.median(price))
    # Current reference only; historical/account-specific filters are not frozen.
    illustrative_tick = 0.1
    magnitude = np.abs(prediction)
    economics = {
        "observations": len(target), "median_mid_usdt": median_price,
        "control_mse_bp2": float(metric.baseline_mse_bp2),
        "model_mse_bp2": reconstructed_mse,
        "relative_mse_reduction": 1 - reconstructed_mse / metric.baseline_mse_bp2,
        "control_rmse_bp": control_rmse, "model_rmse_bp": model_rmse,
        "rmse_reduction_bp": delta_rmse,
        "relative_rmse_reduction": 1 - model_rmse / control_rmse,
        "illustrative_tick_usdt": illustrative_tick,
        "tick_bp_at_median": 10000 * illustrative_tick / median_price,
        "mid_half_tick_bp_at_median": 10000 * illustrative_tick / median_price / 2,
        "rmse_reduction_usdt_at_median": delta_rmse * median_price / 10000,
        "rmse_reduction_ticks_at_median": delta_rmse * median_price / 10000 / illustrative_tick,
        "abs_full_prediction_quantiles_bp": {
            str(q): float(np.quantile(magnitude, q)) for q in (0.5, 0.9, 0.95, 0.99, 0.999, 1)
        },
        "fraction_abs_prediction_above_cost_bp": {
            str(cost): float(np.mean(magnitude > cost)) for cost in (2, 4, 5.5, 7.5, 11)
        },
        "interpretation": "Error reduction is not expected PnL. Current indicative cost thresholds do not reconstruct January 2024 fees or passive fill economics.",
    }
    blocks = pd.read_csv(RESULTS / "loss_blocks.csv")
    blocks = blocks[(blocks.model == "obi5") & (blocks.horizon_ms == 1000)]
    dependence = []
    for duration_ms in (300_000, 900_000):
        work = blocks.copy()
        work["block_id"] //= duration_ms // 300_000
        work = work.groupby(["group", "block_id"], as_index=False)[
            ["count", "model_loss_sum", "baseline_loss_sum", "loss_improvement_sum"]
        ].sum()
        for day, group in work.groupby("group", sort=True):
            group = group.sort_values("block_id")
            losses = (group.loss_improvement_sum / group["count"]).to_numpy()
            dependence.append({
                "day": day, "block_ms": duration_ms, "blocks": len(group),
                "lag1_mean_loss_improvement_correlation": float(np.corrcoef(losses[:-1], losses[1:])[0, 1]),
            })
    report = {
        "audit_date": "2026-12-09 Europe/Berlin", "audited_study_commit": "6e1d14c",
        "source_hashes_match": source_checks, "processed_hashes_match": input_checks,
        "original_artifact_hashes_match": artifact_checks,
        "obi5_1s_fold_boundaries": fold_records, "economics": economics,
        "posthoc_dependence_diagnostics_not_new_confirmatory_tests": dependence,
        "model_refit": False, "original_outputs_modified": False,
    }
    (OUT / "checks.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"folds": fold_records, "economics": economics, "dependence": dependence}, indent=2))


if __name__ == "__main__":
    main()
