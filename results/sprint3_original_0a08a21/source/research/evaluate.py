"""Prespecified, purged expanding-window evaluation of archival microstructure.

This module never chooses a feature, sign, horizon or latency from OOS results.
Only timestamped, already-causal processed inputs are accepted; it does not turn
exchange timestamps into measured observer receive timestamps.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


HORIZONS_MS = (10, 25, 50, 100, 250, 500, 1000)
PURGE_MS = max(HORIZONS_MS)
BLOCK_MS = 300_000
SENSITIVITY_BLOCK_MS = 900_000
RIDGE = 1e-6
SEED = 388
BOOTSTRAP_DRAWS = 2000
FAMILY_SIZE = 3 * len(HORIZONS_MS)
ARCHIVE_BOOK_CADENCE_MS = 100


@dataclass(frozen=True)
class ModelSpec:
    name: str
    target: str
    baseline: tuple[str, ...]
    features: tuple[str, ...]
    signal: str | None
    primary: bool = False


SPECS = (
    ModelSpec("obi1", "signed", ("own_ret_100ms",),
              ("own_ret_100ms", "obi1"), "obi1"),
    ModelSpec("obi5", "signed", ("own_ret_100ms",),
              ("own_ret_100ms", "obi5"), "obi5", True),
    ModelSpec("obi10", "signed", ("own_ret_100ms",),
              ("own_ret_100ms", "obi10"), "obi10"),
    *(ModelSpec(f"lead_d{delay}", "signed", ("own_ret_100ms",),
                ("own_ret_100ms", f"leader_ret_100ms_d{delay}"),
                f"leader_ret_100ms_d{delay}", delay == 50)
      for delay in (0, 10, 50, 100)),
    ModelSpec("combined", "signed", ("own_ret_100ms",),
              ("own_ret_100ms", "obi10", "leader_ret_100ms_d50", "signed_flow"), None),
    ModelSpec("vpin", "absolute", ("own_absret_1s", "trade_intensity_1s"),
              ("own_absret_1s", "trade_intensity_1s", "vpin"), "vpin", True),
)
FEATURE_COLUMNS = tuple(dict.fromkeys(feature for spec in SPECS for feature in spec.features))
REQUIRED_COLUMNS = ("t_ms", "mid", "book_age_ms", *FEATURE_COLUMNS,
                    *(f"y_{horizon}" for horizon in HORIZONS_MS))


@dataclass(frozen=True)
class RidgeModel:
    count: int
    x_mean: np.ndarray
    x_scale: np.ndarray
    coefficients: np.ndarray
    intercept: float


class Moments:
    """Mergeable centered moments avoid concatenating all training-day matrices."""

    def __init__(self, features: int):
        self.count = 0
        self.x_mean = np.zeros(features, dtype=np.float64)
        self.y_mean = 0.0
        self.xx = np.zeros((features, features), dtype=np.float64)
        self.xy = np.zeros(features, dtype=np.float64)

    def add(self, x: np.ndarray, y: np.ndarray) -> None:
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        if x.ndim != 2 or y.ndim != 1 or len(x) != len(y) or x.shape[1] != len(self.x_mean):
            raise ValueError("Training arrays must have matching (N,P) and (N,) shapes")
        if not len(y):
            return
        if not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError("Training moments require finite, preselected observations")
        count = len(y)
        x_mean = x.mean(axis=0)
        y_mean = float(y.mean())
        centered_x = x - x_mean
        centered_y = y - y_mean
        xx = centered_x.T @ centered_x
        xy = centered_x.T @ centered_y
        if not self.count:
            self.count = count
            self.x_mean = x_mean
            self.y_mean = y_mean
            self.xx = xx
            self.xy = xy
            return
        total = self.count + count
        weight = self.count * count / total
        delta_x = x_mean - self.x_mean
        delta_y = y_mean - self.y_mean
        self.xx += xx + weight * np.outer(delta_x, delta_x)
        self.xy += xy + weight * delta_x * delta_y
        self.x_mean += delta_x * (count / total)
        self.y_mean += delta_y * (count / total)
        self.count = total

    def fit(self, ridge: float = RIDGE) -> RidgeModel:
        if self.count < 2 or ridge <= 0:
            raise ValueError("At least two train observations and positive ridge are required")
        variance = np.maximum(np.diag(self.xx) / self.count, 0.0)
        scale = np.sqrt(variance)
        scale[scale < 1e-12] = 1.0
        covariance = (self.xx / self.count) / np.outer(scale, scale)
        cross = (self.xy / self.count) / scale
        coefficients = np.linalg.solve(covariance + ridge * np.eye(len(scale)), cross)
        return RidgeModel(self.count, self.x_mean.copy(), scale,
                          coefficients, self.y_mean)


def fit_ridge(train_x: np.ndarray, train_y: np.ndarray, ridge: float = RIDGE) -> RidgeModel:
    """Fit standardization, intercept and coefficients using supplied train rows only."""
    x = np.asarray(train_x, dtype=np.float64)
    if x.ndim != 2:
        raise ValueError("Training X must be a matrix")
    moments = Moments(x.shape[1])
    moments.add(x, train_y)
    return moments.fit(ridge)


def predict_ridge(model: RidgeModel, x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != len(model.x_mean):
        raise ValueError("Prediction feature dimensions do not match trained model")
    return model.intercept + ((x - model.x_mean) / model.x_scale) @ model.coefficients


def expanding_folds(days: Iterable[str]) -> list[tuple[tuple[str, ...], str]]:
    dates = sorted(days)
    if len(dates) < 2 or len(set(dates)) != len(dates):
        raise ValueError("Need at least two unique chronological days")
    return [(tuple(dates[:index]), dates[index]) for index in range(1, len(dates))]


def midnight_ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000)


def fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_inputs(processed: Path, protocol_path: Path,
                    quality_path: Path) -> tuple[list[Path], dict, dict]:
    """Validate complete frozen inputs before reading features or outcome columns."""
    protocol = json.loads(protocol_path.read_text())
    quality = json.loads(quality_path.read_text())
    days = protocol.get("dates")
    if not isinstance(days, list) or len(days) < 3 or len(set(days)) != len(days) or days != sorted(days):
        raise ValueError("Frozen protocol must declare at least three unique chronological dates")
    for day in days:
        if not isinstance(day, str) or datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%d") != day:
            raise ValueError("Frozen protocol dates must be exact YYYY-MM-DD values")
    expected = {f"{day}.parquet" for day in days}
    actual = {path.name for path in processed.glob("*.parquet")}
    if actual != expected:
        raise ValueError(f"Daily Parquet set differs from frozen protocol: missing={sorted(expected-actual)}, extra={sorted(actual-expected)}")
    fixed = {"grid_ms": 50, "horizons_ms": list(HORIZONS_MS),
             "inference_block_seconds": BLOCK_MS // 1000, "seed": SEED,
             "inference_sensitivity_block_seconds": SENSITIVITY_BLOCK_MS // 1000,
             "vpin_completed_buckets": 20, "vpin_calibration_hours": 1,
             "leader_assumed_delays_ms": [0, 10, 50, 100],
             "trade_assumed_publication_delay_ms": 100,
             "strict_availability_quantum_ms": 1,
             "obi_levels": [1, 5, 10], "obi_weights": "1/k"}
    for name, value in fixed.items():
        if protocol.get(name) != value:
            raise ValueError(f"Frozen protocol {name} differs from evaluator's prespecified implementation")
    if quality.get("protocol_sha256") != fingerprint(protocol_path):
        raise ValueError("Quality record does not match the current frozen research protocol")
    if set(quality.get("days", {})) != set(days):
        raise ValueError("Quality record must cover exactly every frozen protocol day")
    paths = []
    products = ("orderbook", "bybit_trades", "binance_bookTicker", "binance_trades")
    for day in days:
        record = quality["days"][day]
        if any(not isinstance(record.get(product), dict) or not record[product] for product in products):
            raise ValueError(f"{day}: quality record lacks one of the four required source products")
        if any(record[product].get("rows", 0) <= 0 for product in products[1:]):
            raise ValueError(f"{day}: trade/bookTicker products must contain positive row counts")
        if record["orderbook"].get("emitted_records", 0) <= 0:
            raise ValueError(f"{day}: quality record has no reconstructed orderbook observations")
        path = processed / f"{day}.parquet"
        if record.get("processed_sha256") != fingerprint(path):
            raise ValueError(f"{day}: processed Parquet hash differs from preparation quality record")
        if not isinstance(record.get("anchors"), int) or record["anchors"] <= 0:
            raise ValueError(f"{day}: missing positive processed-anchor count")
        paths.append(path)
    preparation_sources = quality.get("source_sha256", {})
    if not {"research/prepare.py", "research/orderbook.py", "research/flow.py"}.issubset(preparation_sources):
        raise ValueError("Preparation quality must fingerprint prepare/orderbook/flow source files")
    for name, expected_hash in preparation_sources.items():
        path = Path(name)
        if not path.is_file() or fingerprint(path) != expected_hash:
            raise ValueError(f"Preparation source changed since processed features were built: {name}")
    return paths, protocol, quality


def training_mask(t_ms: np.ndarray, test_start_ms: int, calibration_end_ms: int) -> np.ndarray:
    """A conservative max-horizon purge, independent of the selected target horizon."""
    t_ms = np.asarray(t_ms, dtype=np.int64)
    return (t_ms >= calibration_end_ms) & (t_ms < test_start_ms - PURGE_MS)


def correlation(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 2:
        return float("nan")
    x_centered = x - x.mean()
    y_centered = y - y.mean()
    denominator = np.sqrt(np.dot(x_centered, x_centered) * np.dot(y_centered, y_centered))
    return float(np.dot(x_centered, y_centered) / denominator) if denominator > 0 else float("nan")


def loss_blocks(t_ms: np.ndarray, y: np.ndarray, prediction: np.ndarray,
                baseline: np.ndarray, group: str) -> pd.DataFrame:
    """Keep whole contiguous UTC 300s blocks; never bootstrap individual overlapping labels."""
    block_ids, inverse = np.unique(np.asarray(t_ms, dtype=np.int64) // BLOCK_MS,
                                   return_inverse=True)
    model_loss = np.square(y - prediction)
    baseline_loss = np.square(y - baseline)
    return pd.DataFrame({
        "group": group,
        "block_id": block_ids,
        "count": np.bincount(inverse),
        "model_loss_sum": np.bincount(inverse, weights=model_loss),
        "baseline_loss_sum": np.bincount(inverse, weights=baseline_loss),
        "loss_improvement_sum": np.bincount(inverse, weights=baseline_loss - model_loss),
    })


def block_inference(blocks: pd.DataFrame, draws: int = BOOTSTRAP_DRAWS,
                    seed: int = SEED, block_ms: int = BLOCK_MS) -> dict[str, float | int]:
    """Stratified non-overlapping-block bootstrap, conditional on observed days.

    A few archive days do not establish regime robustness. The centered bootstrap
    p-value tests paired MSE improvement, not a naive IID correlation t-statistic.
    """
    if draws < 100:
        raise ValueError("At least 100 bootstrap draws are required")
    count = float(blocks["count"].sum())
    baseline_sum = float(blocks["baseline_loss_sum"].sum())
    observed = float(blocks["loss_improvement_sum"].sum()) / count if count else float("nan")
    result: dict[str, float | int] = {"blocks": len(blocks), "block_ms": block_ms,
                                    "bootstrap_draws": draws,
                                    "loss_improvement": observed}
    if len(blocks) < 8 or count <= 0 or baseline_sum <= 0:
        result.update(loss_ci_low=float("nan"), loss_ci_high=float("nan"),
                      r2_ci_low=float("nan"), r2_ci_high=float("nan"),
                      p_value=float("nan"))
        return result
    rng = np.random.default_rng(seed)
    bootstrap_count = np.zeros(draws)
    bootstrap_improvement = np.zeros(draws)
    bootstrap_baseline = np.zeros(draws)
    bootstrap_centered = np.zeros(draws)
    for _, group in blocks.groupby("group", sort=True):
        counts = group["count"].to_numpy(dtype=np.float64)
        improvements = group["loss_improvement_sum"].to_numpy(dtype=np.float64)
        baselines = group["baseline_loss_sum"].to_numpy(dtype=np.float64)
        centered = improvements - observed * counts
        # Bound bootstrap working memory even if a run spans many days.
        for start in range(0, draws, 128):
            end = min(start + 128, draws)
            indices = rng.integers(0, len(group), size=(end - start, len(group)))
            bootstrap_count[start:end] += counts[indices].sum(axis=1)
            bootstrap_improvement[start:end] += improvements[indices].sum(axis=1)
            bootstrap_baseline[start:end] += baselines[indices].sum(axis=1)
            bootstrap_centered[start:end] += centered[indices].sum(axis=1)
    loss_draws = bootstrap_improvement / bootstrap_count
    r2_draws = np.divide(bootstrap_improvement, bootstrap_baseline,
                         out=np.full(draws, np.nan), where=bootstrap_baseline > 0)
    null_draws = bootstrap_centered / bootstrap_count
    low, high = np.quantile(loss_draws, (0.025, 0.975))
    r2_low, r2_high = np.nanquantile(r2_draws, (0.025, 0.975))
    p_value = (1 + np.count_nonzero(np.abs(null_draws) >= abs(observed))) / (draws + 1)
    result.update(loss_ci_low=float(low), loss_ci_high=float(high),
                  r2_ci_low=float(r2_low), r2_ci_high=float(r2_high), p_value=float(p_value))
    return result


def reblock(blocks: pd.DataFrame, block_ms: int = SENSITIVITY_BLOCK_MS) -> pd.DataFrame:
    """Merge adjacent original UTC blocks without crossing day/model/horizon strata."""
    if block_ms < BLOCK_MS or block_ms % BLOCK_MS:
        raise ValueError("Sensitivity block duration must be an integer multiple of original blocks")
    keys = [name for name in ("model", "horizon_ms", "group") if name in blocks]
    if "group" not in keys:
        raise ValueError("OOS day/fold group is required for sensitivity reblocking")
    work = blocks.copy()
    work["block_id"] = work["block_id"] // (block_ms // BLOCK_MS)
    sums = ["count", "model_loss_sum", "baseline_loss_sum", "loss_improvement_sum"]
    return work.groupby([*keys, "block_id"], sort=True, as_index=False)[sums].sum()


def robustness_table(blocks: pd.DataFrame, pooled: pd.DataFrame,
                     draws: int = BOOTSTRAP_DRAWS) -> pd.DataFrame:
    """Prespecified 900s uncertainty sensitivity; never refit or select parameters."""
    rows = []
    for index, record in enumerate(pooled[pooled.primary_family].itertuples()):
        original = blocks[(blocks.model == record.model) & (blocks.horizon_ms == record.horizon_ms)]
        coarse = reblock(original)
        inference = block_inference(coarse, draws, SEED + index, SENSITIVITY_BLOCK_MS)
        p_value = inference["p_value"]
        adjusted = min(1.0, p_value * FAMILY_SIZE) if np.isfinite(p_value) else float("nan")
        baseline_sum = float(coarse.baseline_loss_sum.sum())
        incremental_r2 = float(coarse.loss_improvement_sum.sum()) / baseline_sum \
            if baseline_sum > 0 else float("nan")
        positive = bool(record.resolution_supported and np.isfinite(adjusted) and
                        adjusted < 0.05 and incremental_r2 > 0)
        rows.append({"model": record.model, "target": record.target,
                     "horizon_ms": record.horizon_ms,
                     "resolution_supported": record.resolution_supported,
                     "incremental_r2": incremental_r2, **inference,
                     "p_bonferroni_21": adjusted,
                     "positive_900s_evidence": positive,
                     "positive_both_block_scales": bool(record.primary_positive_evidence and positive)})
    return pd.DataFrame(rows)


def _finite_rows(frame: pd.DataFrame, spec: ModelSpec, horizon: int) -> np.ndarray:
    columns = (*spec.features, f"y_{horizon}")
    return np.isfinite(frame.loc[:, columns].to_numpy(dtype=np.float64)).all(axis=1)


def _metric_record(spec: ModelSpec, horizon: int, fold: str,
                   y: np.ndarray, prediction: np.ndarray, baseline: np.ndarray,
                   null_prediction: float, feature: np.ndarray | None,
                   train_count: int) -> dict:
    mse = float(np.mean(np.square(y - prediction)))
    baseline_mse = float(np.mean(np.square(y - baseline)))
    null_mse = float(np.mean(np.square(y - null_prediction)))
    nonzero = y != 0
    return {
        "fold": fold, "model": spec.name, "target": spec.target,
        "horizon_ms": horizon, "primary_family": spec.primary,
        "resolution_supported": horizon >= ARCHIVE_BOOK_CADENCE_MS,
        "train_n": train_count, "test_n": len(y),
        "prediction_ic": correlation(prediction, y),
        "feature_ic": correlation(feature, y) if feature is not None else float("nan"),
        "mse_bp2": mse, "baseline_mse_bp2": baseline_mse, "null_mse_bp2": null_mse,
        "incremental_r2": 1 - mse / baseline_mse if baseline_mse > 0 else float("nan"),
        "r2_vs_train_mean": 1 - mse / null_mse if null_mse > 0 else float("nan"),
        "zero_target_fraction": float(np.mean(~nonzero)),
        "direction_accuracy_nonzero": float(np.mean(np.sign(prediction[nonzero]) == np.sign(y[nonzero])))
            if spec.target == "signed" and nonzero.any() else float("nan"),
        "baseline_direction_accuracy_nonzero": float(np.mean(np.sign(baseline[nonzero]) == np.sign(y[nonzero])))
            if spec.target == "signed" and nonzero.any() else float("nan"),
        "target_mean_bp": float(y.mean()), "prediction_mean_bp": float(prediction.mean()),
    }


def _fit_fold(train_frames: list[pd.DataFrame], spec: ModelSpec, horizon: int,
              split_ms: int, calibration_end_ms: int) -> tuple[RidgeModel, RidgeModel]:
    full_moments = Moments(len(spec.features))
    baseline_moments = Moments(len(spec.baseline))
    for frame in train_frames:
        mask = training_mask(frame["t_ms"].to_numpy(), split_ms, calibration_end_ms)
        mask &= _finite_rows(frame, spec, horizon)
        y = frame[f"y_{horizon}"].to_numpy(dtype=np.float64)[mask]
        if spec.target == "absolute":
            y = np.abs(y)
        full_moments.add(frame.loc[mask, spec.features].to_numpy(dtype=np.float64), y)
        baseline_moments.add(frame.loc[mask, spec.baseline].to_numpy(dtype=np.float64), y)
    return full_moments.fit(), baseline_moments.fit()


class CorrelationMoments:
    def __init__(self):
        self.count = 0
        self.mean_x = self.mean_y = self.xx = self.yy = self.xy = 0.0

    def add(self, x: np.ndarray, y: np.ndarray) -> None:
        count = len(y)
        if not count:
            return
        mean_x, mean_y = float(x.mean()), float(y.mean())
        dx, dy = x - mean_x, y - mean_y
        xx, yy, xy = float(dx @ dx), float(dy @ dy), float(dx @ dy)
        if not self.count:
            self.count, self.mean_x, self.mean_y = count, mean_x, mean_y
            self.xx, self.yy, self.xy = xx, yy, xy
            return
        total = self.count + count
        weight = self.count * count / total
        delta_x, delta_y = mean_x - self.mean_x, mean_y - self.mean_y
        self.xx += xx + weight * delta_x * delta_x
        self.yy += yy + weight * delta_y * delta_y
        self.xy += xy + weight * delta_x * delta_y
        self.mean_x += delta_x * count / total
        self.mean_y += delta_y * count / total
        self.count = total

    def value(self) -> float:
        denominator = np.sqrt(self.xx * self.yy)
        return self.xy / denominator if denominator > 0 else float("nan")


def evaluate_frames(frames: dict[str, pd.DataFrame], draws: int = BOOTSTRAP_DRAWS
                    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Evaluate fixed models; all frames must contain root-built causal features/labels."""
    days = sorted(frames)
    folds = expanding_folds(days)
    # Root preprocessing assumes 100ms trade publication delay; the first
    # calibration-hour total cannot be used at or before its delayed availability.
    calibration_end = midnight_ms(days[0]) + 3_600_000 + 101
    for day, frame in frames.items():
        missing = set(REQUIRED_COLUMNS) - set(frame.columns)
        if missing:
            raise ValueError(f"{day}: missing processed columns {sorted(missing)}")
        times = frame["t_ms"].to_numpy(dtype=np.int64)
        if len(times) and (np.any(np.diff(times) <= 0) or
                           times[0] < midnight_ms(day) or times[-1] >= midnight_ms(day) + 86_400_000):
            raise ValueError(f"{day}: timestamps must be strictly increasing inside the UTC day")
    fold_records, pooled_records, coefficients, block_records = [], [], [], []
    for spec_index, spec in enumerate(SPECS):
        for horizon in HORIZONS_MS:
            local_records, local_blocks = [], []
            prediction_ic = CorrelationMoments()
            feature_ic = CorrelationMoments()
            for fold_index, (train_days, test_day) in enumerate(folds):
                fold_name = f"{train_days[0]}..{train_days[-1]}->{test_day}"
                model, baseline_model = _fit_fold([frames[day] for day in train_days], spec,
                                                  horizon, midnight_ms(test_day), calibration_end)
                test = frames[test_day]
                mask = _finite_rows(test, spec, horizon)
                mask &= test["t_ms"].to_numpy() < midnight_ms(test_day) + 86_400_000 - PURGE_MS
                if not mask.any():
                    raise ValueError(f"No finite OOS rows for {fold_name}/{spec.name}/{horizon}")
                x = test.loc[mask, spec.features].to_numpy(dtype=np.float64)
                y = test[f"y_{horizon}"].to_numpy(dtype=np.float64)[mask]
                if spec.target == "absolute":
                    y = np.abs(y)
                prediction = predict_ridge(model, x)
                baseline = predict_ridge(baseline_model,
                                         test.loc[mask, spec.baseline].to_numpy(dtype=np.float64))
                feature = test[spec.signal].to_numpy(dtype=np.float64)[mask] if spec.signal else None
                record = _metric_record(spec, horizon, fold_name, y, prediction, baseline,
                                        model.intercept, feature, model.count)
                blocks = loss_blocks(test["t_ms"].to_numpy()[mask], y, prediction, baseline, test_day)
                if spec.primary:
                    record.update(block_inference(blocks, draws, SEED + fold_index))
                fold_records.append(record)
                local_records.append(record)
                local_blocks.append(blocks)
                prediction_ic.add(prediction, y)
                if feature is not None:
                    feature_ic.add(feature, y)
                for feature_index, feature_name in enumerate(spec.features):
                    coefficients.append({"fold": fold_name, "model": spec.name,
                                         "horizon_ms": horizon, "feature": feature_name,
                                         "train_mean": model.x_mean[feature_index],
                                         "train_scale": model.x_scale[feature_index],
                                         "coefficient_per_train_sd": model.coefficients[feature_index],
                                         "intercept_bp": model.intercept, "train_n": model.count})
            blocks = pd.concat(local_blocks, ignore_index=True)
            blocks["model"], blocks["horizon_ms"] = spec.name, horizon
            block_records.append(blocks)
            counts = np.array([record["test_n"] for record in local_records], dtype=float)
            weight = counts / counts.sum()
            pooled = {"fold": "pooled_oos", "model": spec.name, "target": spec.target,
                      "horizon_ms": horizon, "primary_family": spec.primary,
                      "resolution_supported": horizon >= ARCHIVE_BOOK_CADENCE_MS,
                      "test_n": int(counts.sum()), "oos_days": len(folds),
                      "prediction_ic": prediction_ic.value(),
                      "feature_ic": feature_ic.value() if spec.signal else float("nan"),
                      "positive_fold_fraction": float(np.mean([r["incremental_r2"] > 0 for r in local_records]))}
            for metric in ("mse_bp2", "baseline_mse_bp2", "null_mse_bp2", "zero_target_fraction",
                           "target_mean_bp", "prediction_mean_bp"):
                pooled[metric] = float(sum(w * record[metric] for w, record in zip(weight, local_records)))
            pooled["incremental_r2"] = 1 - pooled["mse_bp2"] / pooled["baseline_mse_bp2"] \
                if pooled["baseline_mse_bp2"] > 0 else float("nan")
            pooled["r2_vs_train_mean"] = 1 - pooled["mse_bp2"] / pooled["null_mse_bp2"] \
                if pooled["null_mse_bp2"] > 0 else float("nan")
            pooled.update(block_inference(blocks, draws, SEED + spec_index))
            pooled["p_bonferroni_21"] = min(1.0, pooled["p_value"] * FAMILY_SIZE) \
                if spec.primary and np.isfinite(pooled["p_value"]) else float("nan")
            pooled["primary_positive_evidence"] = bool(
                spec.primary and horizon >= ARCHIVE_BOOK_CADENCE_MS and
                np.isfinite(pooled["p_bonferroni_21"]) and pooled["p_bonferroni_21"] < 0.05 and
                pooled["incremental_r2"] > 0)
            pooled_records.append(pooled)
            print(f"evaluated {spec.name}, h={horizon}ms, OOS N={pooled['test_n']:,}", flush=True)
    return (pd.DataFrame(fold_records), pd.DataFrame(pooled_records),
            pd.DataFrame(coefficients), pd.concat(block_records, ignore_index=True))


def _plots(pooled: pd.DataFrame, folds: pd.DataFrame, output: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    models = (("obi5", "OBI 5: signed-return target"),
              ("lead_d50", "Leader return, 50ms delay: signed target"),
              ("vpin", "Completed-bucket VPIN proxy: absolute target"))
    figure, axes = plt.subplots(1, 3, figsize=(15, 4), constrained_layout=True)
    for axis, (model, title) in zip(axes, models):
        data = pooled[pooled.model == model].sort_values("horizon_ms")
        axis.plot(data.horizon_ms, data.feature_ic, "o-", color="#2463a6")
        axis.axhline(0, color="black", linewidth=0.7)
        axis.axvspan(9, ARCHIVE_BOOK_CADENCE_MS, color="#f2cb82", alpha=0.4)
        axis.set(xscale="log", xlabel="Forecast horizon (ms)", ylabel="Pooled OOS Pearson IC", title=title)
        axis.grid(alpha=0.2)
    figure.suptitle("Archival event-time association; shaded horizons below book cadence")
    figure.savefig(output / "predictive_power.png", dpi=160)
    plt.close(figure)

    figure, axes = plt.subplots(1, 3, figsize=(15, 4), constrained_layout=True)
    for axis, (model, title) in zip(axes, models):
        data = pooled[pooled.model == model].sort_values("horizon_ms")
        mean = data.incremental_r2.to_numpy()
        low, high = data.r2_ci_low.to_numpy(), data.r2_ci_high.to_numpy()
        # Quantile intervals need not straddle the observed point in finite samples.
        axis.plot(data.horizon_ms, mean, "o-", color="#2463a6")
        axis.vlines(data.horizon_ms, low, high, color="#2463a6", linewidth=1)
        axis.axhline(0, color="black", linewidth=0.7)
        axis.axvspan(9, ARCHIVE_BOOK_CADENCE_MS, color="#f2cb82", alpha=0.4)
        axis.set(xscale="log", xlabel="Forecast horizon (ms)", ylabel="Incremental OOS R²", title=title)
        axis.grid(alpha=0.2)
    figure.suptitle("Paired MSE vs fixed controls; 95% 300s-block bootstrap intervals")
    figure.savefig(output / "oos_incremental_r2.png", dpi=160)
    plt.close(figure)

    figure, axes = plt.subplots(1, 3, figsize=(15, 4), constrained_layout=True)
    for axis, (model, title) in zip(axes, models):
        pivot = folds[folds.model == model].pivot(index="fold", columns="horizon_ms", values="incremental_r2")
        values = pivot.to_numpy()
        limit = max(float(np.nanmax(np.abs(values))), 1e-5)
        image = axis.imshow(values, aspect="auto", cmap="RdBu", vmin=-limit, vmax=limit)
        axis.set_xticks(range(len(pivot.columns)), [str(h) for h in pivot.columns])
        axis.set_yticks(range(len(pivot.index)), [label.rsplit("->", 1)[-1] for label in pivot.index])
        axis.set(xlabel="Horizon (ms)", ylabel="OOS UTC day", title=title)
        figure.colorbar(image, ax=axis, label="Incremental R²")
    figure.suptitle("Expanding-window fold stability; no OOS parameter selection")
    figure.savefig(output / "fold_stability.png", dpi=160)
    plt.close(figure)


def protocol_record(days: list[str], input_files: list[Path], draws: int,
                    research_protocol_path: Path | None = None,
                    quality_path: Path | None = None, quality: dict | None = None) -> dict:
    return {
        "protocol_version": 1, "seed": SEED, "horizons_ms": HORIZONS_MS,
        "max_horizon_purge_ms": PURGE_MS, "calibration_hours_first_day_excluded": 1,
        "calibration_boundary_additional_ms": 101,
        "ridge_penalty": RIDGE, "model_selection": "fixed before OOS evaluation; no selection",
        "models": [spec.__dict__ for spec in SPECS],
        "folds": [{"train_days": train, "test_day": test} for train, test in expanding_folds(days)],
        "uncertainty": {"method": "stratified non-overlapping UTC block bootstrap",
                        "block_ms": BLOCK_MS, "draws": draws, "nominal_interval": 0.95,
                        "fixed_sensitivity_block_ms": SENSITIVITY_BLOCK_MS,
                        "hypothesis": "two-sided paired MSE improvement over model-specific controls",
                        "multiplicity": "Bonferroni on 3 prespecified signals x 7 horizons = 21",
                        "interpretation": "conditional within-day exploratory inference; few-day regime robustness unproven"},
        "resolution": {"archive_book_cadence_ms": ARCHIVE_BOOK_CADENCE_MS,
                       "subcadence_horizons_computed_but_not_primary_evidence": [10, 25, 50],
                       "anchor_grid_ms": 50},
        "causality": ["Feature timestamp/asof and gap validity are preprocessing responsibilities",
                      "Only training observations fit scales, intercepts and coefficients",
                      "No training label can end at or after OOS start; maximum-horizon purge used",
                      "VPIN is an unsigned direct-side volume-imbalance proxy; target is absolute return",
                      "Archive exchange timestamps do not prove physical cross-venue observer causality",
                      "Return targets use last valid quote at/before horizon endpoint, not first later quote",
                      "Zero returns retained; directional accuracy conditional on nonzero returns is descriptive",
                      "Prediction statistics are not fill, fee, PnL or profitability evidence"],
        "inputs": [{"path": str(path), "size_bytes": path.stat().st_size,
                    "sha256": fingerprint(path)} for path in input_files],
        "frozen_research_protocol": {"path": str(research_protocol_path), "sha256": fingerprint(research_protocol_path)}
            if research_protocol_path is not None else None,
        "preparation_quality": {"path": str(quality_path), "sha256": fingerprint(quality_path)}
            if quality_path is not None else None,
        "observed_orderbook_cadence_by_day": {
            day: record["orderbook"].get("positive_cadence_ms", {})
            for day, record in quality.get("days", {}).items()} if quality is not None else {},
        "runtime_research_source_sha256": {str(path): fingerprint(path)
            for path in sorted(Path(__file__).parent.glob("*.py"))},
        "preparation_source_hashes_verified": bool(quality and quality.get("source_sha256")),
        "evaluation_source_sha256": fingerprint(Path(__file__)),
    }


def _report(pooled: pd.DataFrame, folds: pd.DataFrame, output: Path, protocol: dict,
            robustness: pd.DataFrame) -> None:
    primary = pooled[pooled.primary_family].sort_values(["model", "horizon_ms"])
    lines = ["# Sprint 2: archival microstructure predictive study", "",
             "## Evidence boundary", "",
             "Real archive inputs are evaluated chronologically with expanding training windows. "
             "Only event-time predictive associations are measured: observer receive timestamps, "
             "clock synchronization and actual executable cross-venue latency are unavailable. "
             "This report does not establish a profitable strategy or a fill/PnL model.", "",
             "The Bybit source cadence is 100 ms and anchors are 50 ms. Results at 10/25/50 ms "
             "are computed diagnostics below the book's effective cadence; they cannot qualify "
             "as primary evidence of actionable subcadence prediction.", "",
             "## Locked evaluation protocol", "",
             f"Initial one-hour calibration plus its 100ms assumed publication delay is excluded. Maximum-horizon purge: {PURGE_MS} ms. "
             f"All scales/coefficients use train only; fixed ridge={RIDGE}. "
             "OBI is tested against own past return controls; lead-lag uses fixed leader returns "
             "and the same controls. VPIN predicts absolute future return against own volatility "
             "and trade-intensity controls. Primary OBI depth is 5, primary leader delay 50 ms, "
             "primary VPIN averages 20 completed volume buckets; preprocessing freezes bucket size "
             "from initial calibration. No horizon/depth/delay was selected from OOS.", "",
             f"Uncertainty uses {protocol['uncertainty']['draws']} bootstrap draws of entire "
             "300-second UTC blocks, stratified by OOS day. Intervals are conditional, exploratory "
             "and do not establish regime robustness from a few days. P-values test paired MSE "
             "improvement, not IID correlation significance; Bonferroni includes all 21 planned "
             "primary signal/horizon cells. No significance inference is made from IC alone.", "",
             "## Primary pooled OOS results", "",
             "| Signal | h ms | OOS N | Raw feature IC | Incremental R² | 95% R² interval | Bonferroni p | Cadence supported |",
             "| --- | ---: | ---: | ---: | ---: | --- | ---: | --- |"]
    cadence_lines = ["## Observed orderbook publication cadence", "",
                     "The following positive inter-observation gaps come from the complete "
                     "preparation quality record, not from model outcomes. Native feed cadence, "
                     "missing/gap masks and assumed availability latency remain different quantities.", "",
                     "| UTC day | Minimum ms | Median ms | p99 ms | Maximum ms |",
                     "| --- | ---: | ---: | ---: | ---: |"]
    for day, cadence in protocol.get("observed_orderbook_cadence_by_day", {}).items():
        cadence_lines.append(f"| {day} | {cadence.get('min', 'unavailable')} "
                             f"| {cadence.get('p50', 'unavailable')} "
                             f"| {cadence.get('p99', 'unavailable')} "
                             f"| {cadence.get('max', 'unavailable')} |")
    cadence_lines.extend(["", "The exact preparation-quality and frozen-protocol hashes, processed-file "
                          "hashes and runtime research-source fingerprints are recorded in `protocol.json`.", ""])
    insertion = lines.index("## Locked evaluation protocol")
    lines[insertion:insertion] = cadence_lines
    for row in primary.itertuples():
        lines.append(f"| {row.model} | {row.horizon_ms} | {row.test_n:,} | {row.feature_ic:.5g} "
                     f"| {row.incremental_r2:.5g} | [{row.r2_ci_low:.5g}, {row.r2_ci_high:.5g}] "
                     f"| {row.p_bonferroni_21:.5g} | {'yes' if row.resolution_supported else 'no'} |")
    eligible = primary[primary.resolution_supported]
    positives = eligible[eligible.primary_positive_evidence]
    robust_positives = robustness[robustness.positive_both_block_scales]
    lines += ["", "## Interpretation", "",
              f"{len(positives)} of {len(eligible)} cadence-supported primary cells have positive "
              "incremental OOS R² and a Bonferroni p-value below 0.05. This threshold is an "
              "exploratory archival result rather than external validation. Consult every cell, "
              "negative result, per-day sign and full sensitivity table; do not promote the best "
              "row into a strategy claim.", "",
              f"Only {len(robust_positives)} cadence-supported primary cells also retain positive "
              "Bonferroni-significant paired improvement under the separately fixed 900-second "
              "block sensitivity. Neither block length was selected from results. More stable "
              "evidence requires agreement of both scales, not whichever produces the smaller "
              "p-value. Even 900 seconds can be shorter than the roughly 20-minute nominal VPIN "
              "history (actual volume-bucket durations vary). Long-range dependence and only "
              "three OOS days can still understate uncertainty; these remain conditional "
              "within-day diagnostics, not regime-robust inference.", "",
              "VPIN is directionless and can primarily capture activity/volatility. It must not be "
              "described as a calibrated probability that a trade is informed. Leader results "
              "depend on assumed clock alignment and data availability delay. Basis/common-market "
              "movement, transport asymmetry, stale quotes and finite snapshot coverage can affect "
              "apparent lead-lag. Delay0/10/100 and OBI1/10/combined models are fixed sensitivities, "
              "not additional confirmed discoveries.", "",
              "## Artifacts", "",
              "- `fold_metrics.csv`: all chronological folds, targets and fixed models.",
              "- `pooled_metrics.csv`: all OOS metrics, block intervals and multiplicity results.",
              "- `coefficients.csv`: train means/scales/intercepts/coefficients for audit.",
              "- `loss_blocks.csv`: paired error sums for each contiguous 300-second block.",
              "- `robustness_900s.csv`: fixed coarser-block sensitivity from the same stored errors, no refit.",
              "- `protocol.json`: exact models, input hashes, split/purge and inference settings.",
              "- `predictive_power.png`, `oos_incremental_r2.png`, `fold_stability.png`.", ""]
    (output / "report.md").write_text("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed", type=Path, default=Path("data/processed"))
    parser.add_argument("--output", type=Path, default=Path("results/sprint2"))
    parser.add_argument("--research-protocol", type=Path, default=Path("research/protocol.json"))
    parser.add_argument("--quality", type=Path, default=Path("data/quality.json"))
    parser.add_argument("--bootstrap-draws", type=int)
    args = parser.parse_args(argv)
    files, frozen_protocol, quality = validate_inputs(args.processed, args.research_protocol, args.quality)
    draws = frozen_protocol.get("bootstrap_draws", BOOTSTRAP_DRAWS)
    if not isinstance(draws, int) or draws < 100:
        parser.error("Frozen protocol must specify at least 100 bootstrap draws")
    if args.bootstrap_draws is not None and args.bootstrap_draws != draws:
        parser.error("Bootstrap draws must match the frozen research protocol")
    frames = {path.stem: pd.read_parquet(path, columns=list(REQUIRED_COLUMNS)) for path in files}
    if any(len(frames[day]) != quality["days"][day]["anchors"] for day in frames):
        raise ValueError("Processed row counts differ from preparation quality record")
    folds, pooled, coefficients, blocks = evaluate_frames(frames, draws)
    args.output.mkdir(parents=True, exist_ok=True)
    folds.to_csv(args.output / "fold_metrics.csv", index=False)
    pooled.to_csv(args.output / "pooled_metrics.csv", index=False)
    coefficients.to_csv(args.output / "coefficients.csv", index=False)
    blocks.to_csv(args.output / "loss_blocks.csv", index=False)
    robustness = robustness_table(blocks, pooled, draws)
    robustness.to_csv(args.output / "robustness_900s.csv", index=False)
    protocol = protocol_record(sorted(frames), files, draws, args.research_protocol, args.quality, quality)
    (args.output / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n")
    _plots(pooled, folds, args.output)
    _report(pooled, folds, args.output, protocol, robustness)
    print(f"Saved {len(folds)} fold rows and {len(pooled)} pooled rows to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
