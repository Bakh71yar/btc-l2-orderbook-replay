"""Reconcile frozen loss sums and reproduce the original uncertainty arithmetic."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.evaluate import block_inference, reblock


root = Path("results/sprint2")
blocks = pd.read_csv(root / "loss_blocks.csv")
pooled = pd.read_csv(root / "pooled_metrics.csv")
folds = pd.read_csv(root / "fold_metrics.csv")
robustness = pd.read_csv(root / "robustness_900s.csv")
errors = {"pooled": [], "folds": []}
for table, name in ((pooled, "pooled"), (folds, "folds")):
    for row in table.itertuples():
        selected = blocks[(blocks.model == row.model) & (blocks.horizon_ms == row.horizon_ms)]
        if name == "folds":
            selected = selected[selected.group == row.fold.split("->")[-1]]
        count = int(selected["count"].sum())
        assert count == row.test_n
        mse = selected.model_loss_sum.sum() / count
        control = selected.baseline_loss_sum.sum() / count
        reduction = 1 - mse / control
        errors[name].extend([abs(mse - row.mse_bp2), abs(control - row.baseline_mse_bp2),
                             abs(reduction - row.incremental_r2)])
        assert np.isclose(mse, row.mse_bp2, atol=1e-12, rtol=1e-12)
        assert np.isclose(control, row.baseline_mse_bp2, atol=1e-12, rtol=1e-12)
        assert np.isclose(reduction, row.incremental_r2, atol=1e-12, rtol=1e-12)
selected = blocks[(blocks.model == "obi5") & (blocks.horizon_ms == 1000)]
primary = pooled[(pooled.model == "obi5") & (pooled.horizon_ms == 1000)].iloc[0]
coarse = robustness[(robustness.model == "obi5") & (robustness.horizon_ms == 1000)].iloc[0]
inference = {}
for duration, seed, data, expected in (
    (300000, 389, selected, primary),
    (900000, 394, reblock(selected), coarse),
):
    actual = block_inference(data, draws=2000, seed=seed, block_ms=duration)
    for key in ("loss_improvement", "loss_ci_low", "loss_ci_high", "r2_ci_low", "r2_ci_high", "p_value"):
        assert np.isclose(actual[key], expected[key], atol=1e-12, rtol=1e-12), key
    inference[str(duration)] = actual
zero_rows = folds[(folds.model == "obi5") & (folds.horizon_ms == 10)]
record = {
    "pooled_rows_verified": len(pooled), "fold_rows_verified": len(folds),
    "maximum_absolute_metric_differences": {name: max(values) for name, values in errors.items()},
    "obi5_1s_original_bootstrap_reproduced": inference,
    "obi5_10ms_pooled_zero_fraction": float(pooled[(pooled.model == "obi5") & (pooled.horizon_ms == 10)].iloc[0].zero_target_fraction),
    "obi5_10ms_daily_zero_fraction": {row.fold.split("->")[-1]: row.zero_target_fraction for row in zero_rows.itertuples()},
    "meaning": "Arithmetic reproduction, not a proof of statistical calibration or economic value.",
}
print(json.dumps(record, indent=2))
