# Sprint 2: public-archive microstructure study

This pipeline downloads actual exchange archives, reconstructs the recorded L2
view, builds past-only features and evaluates fixed models on later UTC days.
It is a prediction study, not a simulator of fills, fees or executable profits.

## Reproduce

Python 3.12 and approximately 10 GB of free storage are recommended. Raw archives
alone are approximately 2.9 GB for the declared four-day selection. Install only
in a project environment; the lock records the versions used for this run.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r research/requirements.lock
.venv/bin/python -m research.download --start 2024-01-08 --end 2024-01-11 --workers 8 --timeout 1800
.venv/bin/python -m pytest -q tests_python
.venv/bin/python -m research.prepare
MPLCONFIGDIR=data/cache/matplotlib .venv/bin/python -m research.evaluate
```

Download needs public HTTPS access, no credentials. Raw files and processed
matrices are ignored by Git; manifests, quality records, source, tests and final
results are versioned. Partial archives stay `.part`; only length/hash/CRC-verified
files are promoted. Binance's official CHECKSUM is checked. Bybit's recorded hash
is a local fingerprint, not an independently published authenticity signature.
No arbitrary ZIP members are extracted to filesystem paths.

## Dataset and scope

Four consecutive UTC days: 2024-01-08 through 2024-01-11. Target is Bybit linear
BTCUSDT perpetual; leader candidate is Binance USD-M BTCUSDT perpetual. Separate
venues have distinct books, basis and execution mechanics. Lead-lag features use
returns rather than an unadjusted cross-venue price gap.

| Product | Public archive |
| --- | --- |
| Bybit native orderbook500 snapshots/deltas | `https://quote-saver.bycsi.com/orderbook/linear/BTCUSDT/{date}_BTCUSDT_ob500.data.zip` |
| Bybit individual trades | `https://public.bybit.com/trading/BTCUSDT/BTCUSDT{date}.csv.gz` |
| Binance USD-M best bid/ask updates | `https://data.binance.vision/data/futures/um/daily/bookTicker/BTCUSDT/BTCUSDT-bookTicker-{date}.zip` |
| Binance USD-M individual trades | Same archive tree under `trades`, with `BTCUSDT-trades-{date}.zip` |

Binance's `bookDepth` percentage bands are not treated as genuine price-level
L2 diffs. The secondary venue's bookTicker supplies best quotes for lead-lag,
not an invented full Binance book. This selection uses dates for which the older
bookTicker archive is available; it is not a representative sample of all regimes.

Primary contracts: [Bybit depth feed](https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook),
[Bybit FAQ](https://bybit-exchange.github.io/docs/faq),
[official pybit reconstruction](https://github.com/bybit-exchange/pybit/blob/master/pybit/_websocket_stream.py),
[Binance public-data specification](https://github.com/binance/binance-public-data/blob/master/README.md),
[Binance bookTicker availability notice](https://github.com/binance/binance-public-data/issues/334).

## Reconstruction and availability

Bybit prices/quantities are parsed exactly into int64-compatible ticks/lots
(price scale 10, BTC quantity scale 1000). A complete event updates both sides
before invariants and features. No arbitrary truncation, interpolation or invented
snapshot fills missing data. Sequence, timestamp, spread and subscribed-window
checks quarantine bad states until a genuine snapshot.

The named `bybit_native_window` research mode follows the maintained subscribed
depth and requires exactly the advertised positive levels per side after each
complete event, plus continuity. That invariant corroborates but cannot itself
prove the venue contract. The generic `initial_prefix` policy stays available
and C++ production coverage rules are unchanged. The protocol amendment was made
after a schema-only feasibility diagnostic, before any predictive outcomes. See
`coverage_policy_note.md` for source evidence and the rejected initial assumption.

Bybit `ts` and Binance `event_time` are exchange-generated publication timestamps;
Bybit `cts` and trade timestamps are matching/execution time. None is a collector
receive timestamp. Archive CSVs are explicitly canonicalized by their recorded
time; that does not reconstruct the order a real client received them.

Features use strictly earlier milliseconds. Trade availability assumes a fixed
100 ms delay from rounded-up execution time; leader delays 0/10/50/100 ms are
prespecified sensitivities. These are assumptions, not measured latencies.
Cross-venue clock/transport uncertainty prevents a claim of fully proven physical
causality, even when the implemented train/feature chronology contains no future
observations. True receipt-time validation requires a separately captured feed.

## Locked signals and targets

- OBI at K=1,5,10, weights `1/k`; K=5 is primary.
- VPIN-like unsigned imbalance over 20 **completed** equal-volume buckets.
  Bucket volume is the first UTC hour's Bybit BTC volume divided by 60, frozen
  for all later training/testing. Calibration anchors are excluded and buckets
  start afterward. Direct aggressor sides replace future-price trade classification.
  This is a realized imbalance proxy, not a calibrated probability of information.
- Leader's trailing 100 ms return, with primary assumed delay 50 ms; own trailing
  100 ms return is a control. Signed flow is an additional combined-model feature.
- VPIN predicts absolute future return, controlled for past absolute return and
  trade intensity; it is not assigned an artificial directional sign.

Targets are `10000 * log(mid_asof(t+h) / mid_asof(t))`, in basis points. Both
prices are last recorded observations at or before their endpoints, never the
first quote after the horizon. Invalid states, long gaps, stale prices and segment
changes are excluded. Zeros remain in the primary sample. The grid is 50 ms and
horizons are 10/25/50/100/250/500/1000 ms.

The observed historical orderbook cadence is about 100 ms. Computed 10/25/50 ms
targets are held-feed diagnostics, not accurately resolved underlying-market
returns or evidence of actionable subcadence alpha.

## Walk-forward and inference

Expanding folds: D1 -> D2, D1-2 -> D3, D1-3 -> D4. A conservative 1-second purge
prevents training labels reaching OOS. Scales, intercepts and small fixed ridge
coefficients fit only prior data. No OOS tuning of signal, sign, depth, delay or
horizon is permitted. Prefix-invariance and future-label mutation tests enforce
the implemented chronology.

Models compare against own-return or volatility/activity controls on identical
valid rows. Report raw OOS IC, paired MSE, incremental R2, train-mean baseline,
zero fraction, coefficients and every daily result. Uncertainty uses complete
300-second UTC blocks stratified by OOS day, not IID tick tests; 900-second blocks
are a fixed robustness check. Bonferroni corrects all 21 primary signal/horizon
cells. These conditional, few-day intervals do not establish regime robustness;
persistent toxicity can require longer dependence blocks and independent periods.

`data/quality.json` records exclusions and input counts. `results/sprint2/` contains
full metrics, hashes, protocol, reports and plots. No statistical result is a PnL
claim; execution research still needs queue uncertainty, fees, funding, latency
and out-of-sample market regimes.
