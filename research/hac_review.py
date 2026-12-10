"""Post-audit Newey-West inference on frozen OOS block sums; no refit/network.

Bandwidths were chosen for this amendment before computing its results, not
preregistered with the original prediction study. Missing/day-boundary pairs
are never treated as adjacent observations. Normal inference is asymptotic.
"""
import json
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import norm

PRIMARY_LAGS = 24  # 24 x 300 seconds = two hours.
LAGS = (6, 12, 24, 48)


def hac_cov(scores, days, ids, lags):
    scores = np.asarray(scores, dtype=float)
    days, ids = np.asarray(days), np.asarray(ids)
    if scores.ndim == 1:
        scores = scores[:, None]
    if lags < 0 or len(scores) < 2 or not np.isfinite(scores).all():
        raise ValueError("Need finite scores, at least two blocks and nonnegative lags")
    if days.shape != (len(scores),) or ids.shape != (len(scores),):
        raise ValueError("Day and time identifiers must match scores")
    meat = scores.T @ scores
    for day in np.unique(days):
        positions = np.flatnonzero(days == day)
        lookup = {int(ids[i]): i for i in positions}
        for lag in range(1, lags + 1):
            pairs = [(i, lookup[int(ids[i]) - lag]) for i in positions
                     if int(ids[i]) - lag in lookup]
            if not pairs:
                continue
            left, right = np.array(pairs).T
            cross = scores[left].T @ scores[right]
            meat += (1 - lag / (lags + 1)) * (cross + cross.T)
    return meat * len(scores) / (len(scores) - 1)


def infer(blocks, lags):
    n = blocks['count'].to_numpy(float)
    sums = blocks[['model_loss_sum', 'baseline_loss_sum', 'loss_improvement_sum']].to_numpy(float)
    total = n.sum()
    mean = sums.sum(axis=0) / total
    residuals = sums - n[:, None] * mean
    cov = hac_cov(residuals, blocks['group'].to_numpy(), blocks['block_id'].to_numpy(), lags) / total**2
    result = {'n': int(total), 'blocks': len(n), 'lags': lags, 'bandwidth_seconds': lags * 300}
    for i, name in enumerate(('model_mse', 'control_mse', 'paired_improvement')):
        se = np.sqrt(max(0., cov[i, i]))
        result.update({name: mean[i], name+'_se': se,
                       name+'_ci_low': mean[i] - 1.95996398454 * se,
                       name+'_ci_high': mean[i] + 1.95996398454 * se})
    # The meaningful p-value tests equal forecast errors, not the trivial null MSE=0.
    se = result['paired_improvement_se']
    result['p_equal_mse'] = float(2 * norm.sf(abs(mean[2] / se))) if se else float(mean[2] == 0)
    ratio = mean[2] / mean[1]
    gradient = np.array([0., -mean[2] / mean[1]**2, 1 / mean[1]])
    ratio_se = np.sqrt(max(0., gradient @ cov @ gradient))
    result.update(relative_mse_reduction=ratio, relative_se=ratio_se,
                  relative_ci_low=ratio - 1.95996398454 * ratio_se,
                  relative_ci_high=ratio + 1.95996398454 * ratio_se)
    return result


def coverage_diagnostic(seed=388, runs=1000):
    rng = np.random.default_rng(seed)
    # Stationary AR(1) block losses; no claims about real intraday nonstationarity.
    x = rng.normal(size=runs)
    series = []
    for _ in range(864):
        x = .8 * x + np.sqrt(1 - .8**2) * rng.normal(size=runs)
        series.append(x.copy())
    a = np.array(series).T
    means = a.mean(axis=1)
    residual = a - means[:, None]
    variance = (residual**2).sum(axis=1)
    hac = variance.copy()
    # Three separate 288-block days, with covariance pairs only inside days.
    for lag in range(1, PRIMARY_LAGS + 1):
        for start in (0, 288, 576):
            hac += 2 * (1 - lag / (PRIMARY_LAGS + 1)) * (
                residual[:, start+lag:start+288] * residual[:, start:start+288-lag]).sum(axis=1)
    iid_se = np.sqrt(variance * 864/863) / 864
    hac_se = np.sqrt(np.maximum(hac, 0) * 864/863) / 864
    return {'seed': seed, 'runs': runs, 'ar1_rho': .8, 'true_mean': 0,
            'iid_95_coverage': float(np.mean(abs(means) <= 1.95996398454*iid_se)),
            'hac_95_coverage': float(np.mean(abs(means) <= 1.95996398454*hac_se)),
            'iid_type1': float(np.mean(abs(means) > 1.95996398454*iid_se)),
            'hac_type1': float(np.mean(abs(means) > 1.95996398454*hac_se)),
            'limitation': 'Synthetic stationary AR1 diagnostic, not proof of nominal coverage for three real days'}


def main():
    directory = Path('results/sprint2')
    source = directory/'loss_blocks.csv'
    blocks = pd.read_csv(source)
    rows = []
    for (model, horizon), group in blocks.groupby(['model', 'horizon_ms']):
        group = group.sort_values(['group', 'block_id'])
        for lag in LAGS:
            row = dict(model=model, horizon_ms=int(horizon), **infer(group, lag))
            primary = model in ('obi5', 'lead_d50', 'vpin')
            row['primary_family'] = primary
            row['p_bonferroni_21'] = min(1., 21 * row['p_equal_mse']) if primary else np.nan
            rows.append(row)
    pd.DataFrame(rows).to_csv(directory/'hac_metrics.csv', index=False)
    metadata = {'amendment_date': '2026-12-10', 'primary_lags': PRIMARY_LAGS,
                'sensitivity_lags': LAGS, 'kernel': 'Bartlett, day-separated actual-time lag pairs',
                'small_sample_factor': 'B/(B-1)', 'input_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'model_refit': False, 'downloaded_market_data': False,
                'ci': 'Asymptotic normal 95%; MSE and paired difference in bp^2; ratio via delta method',
                'p_value_null': 'Equal model/control population MSE; two-sided paired HAC normal test',
                'caveat': 'Conditional fixed fitted forecasts; three days cannot establish regime robustness or consistent long-memory/nonstationary inference',
                'coverage_diagnostic': coverage_diagnostic()}
    (directory/'hac_method.json').write_text(json.dumps(metadata, indent=2)+'\n')


if __name__ == '__main__':
    main()
