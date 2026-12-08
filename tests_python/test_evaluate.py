"""Checks for train-only fitting, purging and dependence-aware inference."""

import numpy as np
import pandas as pd
import pytest
import json
from pathlib import Path

from research.evaluate import (
    BLOCK_MS, FAMILY_SIZE, FEATURE_COLUMNS, HORIZONS_MS, Moments, SPECS,
    block_inference, correlation, evaluate_frames, expanding_folds, fit_ridge,
    loss_blocks, midnight_ms, predict_ridge, training_mask,
    reblock, robustness_table,
    validate_inputs, fingerprint,
)


def test_folds_are_strictly_earlier_expanding_windows():
    folds = expanding_folds(["2025-01-04", "2025-01-01", "2025-01-03", "2025-01-02"])
    assert folds == [(("2025-01-01",), "2025-01-02"),
                     (("2025-01-01", "2025-01-02"), "2025-01-03"),
                     (("2025-01-01", "2025-01-02", "2025-01-03"), "2025-01-04")]
    assert all(max(train) < test for train, test in folds)
    with pytest.raises(ValueError):
        expanding_folds(["2025-01-01", "2025-01-01"])


def test_maximum_label_horizon_is_purged_before_oos_boundary():
    times = np.array([999, 1000, 8999, 9000, 9999, 10000], dtype=np.int64)
    mask = training_mask(times, test_start_ms=10000, calibration_end_ms=1000)
    assert mask.tolist() == [False, True, True, False, False, False]
    assert np.all(times[mask] + 1000 < 10000)


def test_oos_mutation_cannot_change_training_scaler_or_fit():
    train_x = np.arange(60, dtype=float).reshape(20, 3)
    train_y = 0.4 * train_x[:, 0] - 0.8 * train_x[:, 1] + 3
    prefix = fit_ridge(train_x, train_y)
    mean_before = prefix.x_mean.copy()
    coef_before = prefix.coefficients.copy()
    expected = predict_ridge(prefix, np.array([[10.0, 11.0, 12.0]]))
    # Predictions cannot refit/recenter on an extreme future test population.
    _ = predict_ridge(prefix, np.full((1000, 3), 1e9))
    np.testing.assert_array_equal(prefix.x_mean, mean_before)
    np.testing.assert_array_equal(prefix.coefficients, coef_before)
    np.testing.assert_allclose(predict_ridge(prefix, np.array([[10.0, 11.0, 12.0]])), expected)
    # Appending unrelated future data does not alter a fit on the selected prefix.
    all_x = np.vstack([train_x, np.full((1000, 3), -1e12)])
    all_y = np.r_[train_y, np.full(1000, 1e15)]
    repeated = fit_ridge(all_x[:20], all_y[:20])
    np.testing.assert_array_equal(repeated.x_mean, prefix.x_mean)
    np.testing.assert_array_equal(repeated.coefficients, prefix.coefficients)


def test_mergeable_day_moments_match_single_train_fit():
    rng = np.random.default_rng(388)
    x = rng.normal(size=(700, 4)) + np.array([100, -20, 0, 3])
    y = x @ np.array([0.3, -0.5, 0.0, 0.9]) + rng.normal(size=700) * 0.02
    whole = fit_ridge(x, y)
    moments = Moments(4)
    moments.add(x[:200], y[:200])
    moments.add(x[200:500], y[200:500])
    moments.add(x[500:], y[500:])
    merged = moments.fit()
    np.testing.assert_allclose(merged.x_mean, whole.x_mean, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(merged.coefficients, whole.coefficients, rtol=1e-11, atol=1e-11)
    np.testing.assert_allclose(predict_ridge(merged, x), predict_ridge(whole, x), atol=1e-10)


def test_constant_feature_and_invalid_fit_boundaries():
    model = fit_ridge(np.ones((10, 1)), np.arange(10, dtype=float))
    np.testing.assert_allclose(predict_ridge(model, np.ones((3, 1))), np.full(3, 4.5))
    with pytest.raises(ValueError):
        fit_ridge(np.array([[np.inf], [1.0]]), np.array([1.0, 2.0]))
    with pytest.raises(ValueError):
        fit_ridge(np.array([[1.0]]), np.array([2.0]))
    with pytest.raises(ValueError):
        predict_ridge(model, np.zeros((3, 2)))


def test_block_sums_preserve_zero_returns_and_contiguous_time_chunks():
    times = np.array([0, 1, BLOCK_MS - 1, BLOCK_MS, BLOCK_MS + 1])
    y = np.array([0.0, 0.0, 1.0, -1.0, 2.0])
    baseline = np.zeros(5)
    prediction = np.array([0.0, 0.0, 0.5, -0.5, 1.0])
    blocks = loss_blocks(times, y, prediction, baseline, "day1")
    assert blocks["count"].tolist() == [3, 2]
    assert blocks["count"].sum() == 5
    assert blocks["loss_improvement_sum"].sum() == pytest.approx(
        np.square(y - baseline).sum() - np.square(y - prediction).sum())


def test_bootstrap_uses_paired_block_improvement_not_iid_ic_pvalue():
    blocks = pd.DataFrame({"group": ["day1"] * 10 + ["day2"] * 10,
                           "block_id": np.arange(20), "count": np.full(20, 100),
                           "model_loss_sum": np.full(20, 50.0),
                           "baseline_loss_sum": np.full(20, 100.0),
                           "loss_improvement_sum": np.full(20, 50.0)})
    result = block_inference(blocks, draws=1000)
    assert result["blocks"] == 20
    assert result["loss_improvement"] == pytest.approx(0.5)
    assert result["r2_ci_low"] == pytest.approx(0.5)
    assert result["r2_ci_high"] == pytest.approx(0.5)
    assert result["p_value"] == pytest.approx(1 / 1001)
    blocks["loss_improvement_sum"] = 0.0
    blocks["model_loss_sum"] = blocks["baseline_loss_sum"]
    no_effect = block_inference(blocks, draws=1000)
    assert no_effect["p_value"] == 1.0
    assert no_effect["r2_ci_low"] == 0.0


def test_protocol_primary_family_and_directionless_vpin_target_are_fixed():
    primary = [spec for spec in SPECS if spec.primary]
    assert [spec.name for spec in primary] == ["obi5", "lead_d50", "vpin"]
    assert next(spec for spec in primary if spec.name == "vpin").target == "absolute"
    assert FAMILY_SIZE == 21
    assert np.isnan(correlation(np.ones(10), np.arange(10, dtype=float)))


def test_coarser_blocks_preserve_errors_without_crossing_day_model_or_horizon():
    blocks = pd.DataFrame({"group": ["day1"] * 6 + ["day2"] * 6,
                           "block_id": list(range(6)) * 2,
                           "model": ["vpin"] * 12, "horizon_ms": [100] * 12,
                           "count": np.full(12, 100),
                           "model_loss_sum": np.arange(12, dtype=float),
                           "baseline_loss_sum": np.arange(12, dtype=float) + 1,
                           "loss_improvement_sum": np.ones(12)})
    coarser = reblock(blocks)
    assert len(coarser) == 4
    assert coarser.groupby("group")["block_id"].apply(list).tolist() == [[0, 1], [0, 1]]
    assert coarser["count"].tolist() == [300, 300, 300, 300]
    for name in ("model_loss_sum", "baseline_loss_sum", "loss_improvement_sum"):
        assert coarser[name].sum() == blocks[name].sum()
    with pytest.raises(ValueError):
        reblock(blocks, block_ms=500000)


def test_full_fold_fit_is_invariant_to_future_test_labels():
    rng = np.random.default_rng(42)
    frames = {}
    for day in ("2024-01-08", "2024-01-09"):
        n = 1000
        data = {"t_ms": midnight_ms(day) + 7_200_000 + np.arange(n) * 3000,
                "mid": np.full(n, 40000.0), "book_age_ms": np.full(n, 50)}
        for feature in FEATURE_COLUMNS:
            data[feature] = rng.normal(size=n)
        for horizon in HORIZONS_MS:
            data[f"y_{horizon}"] = (0.25 * data["obi5"] + rng.normal(size=n))
            data[f"y_{horizon}"][::5] = 0.0
        frames[day] = pd.DataFrame(data)
    folds, pooled, coefficients, blocks = evaluate_frames(frames, draws=100)
    assert len(folds) == len(SPECS) * len(HORIZONS_MS)
    assert len(pooled) == len(folds)
    assert pooled["zero_target_fraction"].ge(0.2).all()
    assert pooled.loc[pooled.horizon_ms < 100, "primary_positive_evidence"].eq(False).all()
    assert blocks["count"].gt(0).all()
    robustness = robustness_table(blocks, pooled, draws=100)
    assert len(robustness) == 21
    assert robustness["block_ms"].eq(900000).all()
    assert robustness.loc[robustness.horizon_ms < 100, "positive_both_block_scales"].eq(False).all()
    changed = {day: frame.copy() for day, frame in frames.items()}
    for horizon in HORIZONS_MS:
        changed["2024-01-09"][f"y_{horizon}"] *= -1000
    _, changed_pooled, changed_coefficients, _ = evaluate_frames(changed, draws=100)
    pd.testing.assert_frame_equal(coefficients, changed_coefficients)
    assert not pooled["mse_bp2"].equals(changed_pooled["mse_bp2"])


def test_real_cli_provenance_rejects_missing_extra_and_changed_processed_days(tmp_path):
    protocol = json.loads(Path("research/protocol.json").read_text())
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(json.dumps(protocol))
    processed = tmp_path / "processed"
    processed.mkdir()
    quality = {"protocol_sha256": fingerprint(protocol_path), "days": {},
               "source_sha256": {name: fingerprint(Path(name)) for name in
                                 ["research/prepare.py", "research/orderbook.py", "research/flow.py"]}}
    for day in protocol["dates"]:
        path = processed / f"{day}.parquet"
        path.write_bytes(b"not read until provenance is accepted")
        quality["days"][day] = {
            "orderbook": {"emitted_records": 1}, "bybit_trades": {"rows": 1},
            "binance_bookTicker": {"rows": 1}, "binance_trades": {"rows": 1},
            "anchors": 1, "processed_sha256": fingerprint(path)}
    quality_path = tmp_path / "quality.json"
    quality_path.write_text(json.dumps(quality))
    paths, _, _ = validate_inputs(processed, protocol_path, quality_path)
    assert [path.stem for path in paths] == protocol["dates"]
    extra = processed / "unexpected.parquet"
    extra.write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="extra"):
        validate_inputs(processed, protocol_path, quality_path)
    extra.unlink()
    original = paths[0].read_bytes()
    paths[0].write_bytes(b"mutated")
    with pytest.raises(ValueError, match="hash differs"):
        validate_inputs(processed, protocol_path, quality_path)
    paths[0].write_bytes(original)
    quality["source_sha256"]["research/flow.py"] = "changed-source"
    quality_path.write_text(json.dumps(quality))
    with pytest.raises(ValueError, match="Preparation source changed"):
        validate_inputs(processed, protocol_path, quality_path)
    quality["source_sha256"]["research/flow.py"] = fingerprint(Path("research/flow.py"))
    quality_path.write_text(json.dumps(quality))
    paths[-1].unlink()
    with pytest.raises(ValueError, match="missing"):
        validate_inputs(processed, protocol_path, quality_path)


def test_real_cli_requires_frozen_protocol_and_all_four_source_products(tmp_path):
    protocol = json.loads(Path("research/protocol.json").read_text())
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(json.dumps(protocol))
    processed = tmp_path / "processed"
    processed.mkdir()
    quality = {"protocol_sha256": "incorrect", "days": {}}
    for day in protocol["dates"]:
        (processed / f"{day}.parquet").write_bytes(b"fixture")
    quality_path = tmp_path / "quality.json"
    quality_path.write_text(json.dumps(quality))
    with pytest.raises(ValueError, match="frozen research protocol"):
        validate_inputs(processed, protocol_path, quality_path)
    quality["protocol_sha256"] = fingerprint(protocol_path)
    quality["days"] = {day: {} for day in protocol["dates"]}
    quality_path.write_text(json.dumps(quality))
    with pytest.raises(ValueError, match="four required source products"):
        validate_inputs(processed, protocol_path, quality_path)
