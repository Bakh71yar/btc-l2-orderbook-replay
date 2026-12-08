# Research Brief

Updated: 2026-12-08. Stage: Sprint 1 engineering baseline; no trading results.

Audit resolution: all three P1/HIGH guarded-path findings A-001..003 addressed;
no P0/CRITICAL was demonstrated. Fatal UBSan gate A-004 is fixed. Remaining
allocation/performance evidence gaps and per-sample/standalone-loop limitations
are listed in AUDIT_LOG.md. Real HTTP/WebSocket/gateway integration is not built.

## Question

Can local depth imbalance and cross-market information improve the net performance
of inventory-aware passive quoting under conservative execution assumptions?

## Implemented engineering baseline

C++20 market-by-price book with int64 tick/lot levels, fixed sorted arrays,
whole-event transactions through two inline banks, inclusive sequence checking,
and fail-closed snapshot recovery. One owner consumes complete normalized events
through a bounded lock-free SPSC with acquire/release publication and reclamation.
Guarded feed integration now adds generation-tagged loss, owner-driven bootstrap/
retry request tokens, same-domain freshness/floor checks and bounded prefix coverage.
A real HTTP/WebSocket client, order gateway and strategy are not implemented.

Tradeoff: contiguous storage and explicit atomic-batch correctness at the cost of
O(depth) bank copying and insertion/deletion. Capacity/coverage are explicit;
oversized data is rejected instead of silently turning an unknown book into top N.

61 Catch2 cases / 1,279,873 assertions passed, including 20,000 differential
batches, a 1M-payload concurrent stress test, and 100k-event primitive and guarded
concurrent pipelines.
Release, ASan/UBSan and TSan checks passed. C++ allocation interception measured
zero allocations in supported book/queue operations; its current-thread/new-only
scope is documented. Strict flags include C++20, O3, march=native and Werror.

## Latest measured latency

Apple M3 host inventory from prior verification; arm64 / Apple Clang 15.0.0.
First of three new release runs, 20k warmup, 128 levels/side, capacity 256.
Nanoseconds, timer overhead included, unpinned synthetic workload.

| Operation | p50 | p99 | p99.9 |
| --- | ---: | ---: | ---: |
| One-level L2 replacement | 125 | 417 | 1208 |
| Eight-level L2 batch | 208 | 292 | 500 |
| Two-thread SPSC RTT, 224 bytes each way | 209 | 292 | 584 |
| Guarded publish + apply + quote, eight updates | 209 | 292 | 541 |

Book/guarded: 200k samples; RTT: 100k. Observed clock step 41 ns. Across runs,
one-update p99.9 was 250-1208 ns; guarded p99.9 541-542 ns. The first run's larger
tail was retained. No controlled performance-regression cause was established.
Guarded case includes health, sequence, timestamp and coverage checks in one
thread; it is not feed or tick-to-trade latency. New logs, compile commands and
fingerprints: results/fixes_2026-12-08/. Previous records remain unchanged.

## Proposed research experiment

Build an event-driven C++ replay core and Python calibration workflow. Compare
simple passive quoting, an Avellaneda-Stoikov baseline, and incremental additions
of OBI and lead-lag. Fit parameters only on earlier data and evaluate on later
periods. Report net PnL, risk, turnover, fills, and latency sensitivity. Reconcile
PnL attribution without overlapping adverse selection and inventory movement.

## Evidence boundary

Engineering evidence exists for the core above. No historical dataset, execution
simulation, PnL, Sharpe, Sortino, drawdown, turnover or out-of-sample performance
has been produced. Venue, fee tier and compatible instruments remain unselected.
No claim is made about Quadrature's private systems or strategies.

## Questions for expert feedback

1. For a bounded L2 core, which measured workloads justify dense price bands or
   prevalidated in-place updates over a transactional sorted-array baseline?
2. What depth-coverage and queue-position assumptions make an L2 replay sufficiently
   conservative when cancellation identities are unobservable?
3. Which forecast horizon should govern quotes under uncertain cancellation latency,
   cross-market basis and feed-clock/receive-time differences?
4. Which benchmark/time convention cleanly separates spread, adverse selection and
   inventory drift while reconciling to cash-plus-marked-position wealth?
5. Which chronological holdouts and ablations distinguish an execution improvement
   from redundant imbalance/lead-lag alpha after fees and latency?

## Primary references

- [Quadrature public description](https://www.quadrature.ai/)
- [Avellaneda and Stoikov: High-frequency trading in a limit order book](https://math.nyu.edu/inmemoriam/avellaneda/HighFrequencyTrading.pdf)
- [Gould and Bonart: Queue Imbalance as a One-Tick-Ahead Price Predictor](https://arxiv.org/abs/1512.03492)
- [Albers et al.: Fragmentation, Price Formation, and Cross-Impact in Bitcoin Markets](https://arxiv.org/abs/2108.09750)
