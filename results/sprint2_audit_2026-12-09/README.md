# Independent Sprint 2 audit evidence

Audit date: 2026-12-09 (Europe/Berlin). Audited study commit: `6e1d14c`;
research source/tests remain identical to frozen pre-result commit `97771e9`.
See [AUDIT_LOG.md](../../AUDIT_LOG.md), independent Sprint 2 audit, for priorities,
scope and acceptance criteria. Original study outputs were not overwritten.

## Reproduce from the repository root

The existing project Python environment and local ignored Parquet/NPZ inputs are
required. No download, raw-data replay, parameter tuning or execution simulation
is performed by these checks.

```sh
.venv/bin/python -m pytest -q tests_python
.venv/bin/python results/sprint2_audit_2026-12-09/audit_checks.py
.venv/bin/python results/sprint2_audit_2026-12-09/asof_probe.py
PYTHONPATH=. .venv/bin/python results/sprint2_audit_2026-12-09/fold_probe.py
PYTHONPATH=. .venv/bin/python results/sprint2_audit_2026-12-09/coefficients_probe.py
PYTHONPATH=. .venv/bin/python results/sprint2_audit_2026-12-09/statistics_probe.py
```

The test suite passed **86 tests** in this audit. `audit_checks.py` writes
`checks.json`; other probes print JSON, retained in the corresponding `.json`
files. Their outputs were parsed and checked for expected zero differences.

## Alignment and splits

- `asof_probe.py/json`: independent `pandas.merge_asof` joins against existing
  reconstructed-book caches, without importing `build_day()`. Checks all
  6,839,997 processed anchors, including exact timestamps, invalid/missing states,
  segments, long gaps and file-end masks. OBI5 and y_1000 mismatches: **zero**,
  with absolute tolerance 1e-12 and matching NaNs. Timing distributions use the
  exact control-valid/day-purged OBI5 OOS subset of 5,183,361 rows. All-row label
  counts are also shown separately. Cached books are not an independent raw-feed
  reconstruction; cache/provenance limits remain S2-013.
- `checks.json`: actual three OBI5/1s fold train counts and UTC boundaries.
  Latest training anchor is 23:59:58.950, label endpoint 23:59:59.950; earliest
  OOS anchor is next-day 00:00:01.200. OOS final-second purge also holds.
- `fold_probe.py/json`: grid and finite/control-valid boundary diagnostics for
  all four files and three primary models. First-day rows are training-file
  diagnostics, not an additional OOS fold.
- `coefficients_probe.py/json`: nine independent verification fits on real
  prior-day train rows, using frozen algorithms/settings, covering three primary
  models at 1s over three folds. Counts/scales/means/coefficients/intercepts match
  stored values with observed numerical difference zero. These verification
  fits do not tune a model or replace the original results.

## Statistics and economic scale

`statistics_probe.py/json` reconciles all 63 pooled and 189 fold point metrics
with archived paired-loss block sums. It reproduces original OBI5/1s 300s and
900s bootstrap outputs with original seeds 389 and 394. Arithmetic agreement
does not validate nominal confidence coverage or the dependence model.

`audit_checks.py/json` reconstructs OOS predictions from saved coefficients
without refitting. Full MSE matches the original value. The relative MSE
reduction is 2.13948%, but relative RMSE reduction is 1.07552%: 1.707788 ->
1.689421bp. At median mid 46,435.95, a reference 0.1-USDT tick is 0.021535bp;
the 0.018368bp RMSE decrease corresponds to 0.852919 such ticks. This error
reduction is not expected markout or PnL. Mid-price half-tick increments and
continuous conditional means also mean that a sub-tick error reduction is not
automatically useless.

Absolute full-model predictions have median/p99 0.240293/0.374576bp, maximum
3.091450bp. Current illustrative two-leg base fees are 4/7.5/11bp; none of those
predictions exceeds the 4bp reference threshold. This does not model passive
spread capture, adverse selection conditional on fills, queue priority, VIP or
rebates, inventory exits, slippage or funding, and is not a strategy backtest.

`reference_costs.json` records values read from the public
[Bybit VIP0 fee page](https://www.bybit.com/en/help-center/article/Trading-Fee-Structure)
and [BTCUSDT instrument API](https://api.bybit.com/v5/market/instruments-info?category=linear&symbol=BTCUSDT)
on the audit date. They are current reference values, not verified historical
January 2024 filters or account-specific fees. No trading account was accessed.

The posthoc dependence diagnostic in `checks.json` measures consecutive mean
paired-loss lag-1 correlation for each observed OOS day. Values remain
0.55-0.83 even for 900s blocks. No new significance criterion or selected block
length replaces the frozen procedure; the effect's point estimate remains
positive while uncertainty calibration requires further evidence.

## Provenance and limits

Seven research source fingerprints, four processed Parquet fingerprints and
fourteen original result-artifact fingerprints match the recorded run.
`SHA256SUMS` fingerprints this audit's own evidence. The raw archives' CRCs were
not rerun, and no new full model-family evaluation or C++ checks were performed.
The study's existing exchange-time availability assumptions remain assumptions;
no collector receipt timestamps were invented.

The supplied injection scanner plus manual reading checked 18 original research,
test, report and state text files with no task-redirecting instruction found.
This heuristic text check is not proof about arbitrary obfuscation, binary data
or every external page layer. No dependency was installed for the audit.
