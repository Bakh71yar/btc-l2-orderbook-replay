# Research Brief

Updated: 2026-12-08. Stage: Sprint 1 engineering baseline; no trading results.

Audit status: 3 P1 live-integration blockers (recovery epochs/bootstrap, terminal
loss/freshness, snapshot coverage), 4 P2 validation/performance issues, 2 P3 tooling/
evidence issues. No in-contract core race/corruption or hot-path allocator was
found. Release, ASan with fatal UBSan, and TSan suites passed again. A separate
negative control nevertheless showed that the default CTest UBSan configuration
can stay green after a diagnostic. Adjacent event slots may share cache lines;
their loaded-queue cost remains unmeasured. Details: `AUDIT_LOG.md`, A-001..009.

## Question

Can local depth imbalance and cross-market information improve the net performance
of inventory-aware passive quoting under conservative execution assumptions?

## Implemented engineering baseline

C++20 market-by-price book with int64 tick/lot levels, fixed sorted arrays,
whole-event transactions through two inline banks, inclusive sequence checking,
and fail-closed snapshot recovery. One owner consumes complete normalized events
through a bounded lock-free SPSC with acquire/release publication and reclamation.
No live adapter, automatic REST recovery or strategy is implemented yet.

Tradeoff: contiguous storage and explicit atomic-batch correctness at the cost of
O(depth) bank copying and insertion/deletion. Capacity/coverage are explicit;
oversized data is rejected instead of silently turning an unknown book into top N.

26 Catch2 cases / 1,279,461 assertions passed, including 20,000 differential
batches, a 1M-payload concurrent stress test and a 100k-event integrated pipeline.
Release, ASan/UBSan and TSan checks passed. C++ allocation interception measured
zero allocations in supported book/queue operations; its current-thread/new-only
scope is documented. Strict flags include C++20, O3, march=native and Werror.

## Measured latency

Apple M3 / arm64, Apple Clang 15.0.0; first of three release runs, 20k warmup,
128 levels/side, capacity 256. Nanoseconds; timer overhead included.

| Operation | p50 | p99 | p99.9 |
| --- | ---: | ---: | ---: |
| One-level L2 replacement | 125 | 209 | 375 |
| Eight-level L2 batch | 208 | 250 | 333 |
| Alternating best delete/reinsert | 125 | 250 | 292 |
| Two-thread SPSC round trip (224 bytes each way) | 209 | 292 | 541 |

Book: 200k samples/case; round trip: 100k. Observed positive clock step 41 ns;
the local push/pop median is below resolution. Unpinned warm-cache synthetic
workloads do not measure feed/order latency. No benchmark from another repository
was reproduced or used as our result. Raw repetitions and environment are archived
in `results/sprint1/`; full methodology is in `PROJECT_STATE.md`.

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
