# Project State

Updated: 2026-12-08 (Europe/Berlin).

## Stage

Sprint 1 complete: integer, bounded transactional L2 book; lock-free SPSC;
Catch2 unit/differential/concurrency/allocation tests; release microbenchmarks.
This is a research core, not a live market-making or matching engine.

## Current skeptical audit

Review of `473592f` on 2026-12-08: no in-contract core race/corruption or allocating
hot-path operation found. Open findings: 3 P1 live-feed blockers, 4 P2 validation/
performance issues and 2 P3 evidence/tooling issues; see `AUDIT_LOG.md` A-001..009.
Recovery generation/bootstrap, terminal loss/freshness signaling and snapshot
coverage enforcement must precede any live quoting. The default UBSan CTest gate
can pass despite a diagnostic; a separate negative control reproduced this.
Actual release, fatal-UBSan+ASan and TSan suites passed again (26 cases /
1,279,461 assertions each). Cursor separation is correct; adjacent 224-byte slots
can share cache lines, with performance impact still unmeasured.

Evidence: `results/audit_2026-12-08/`. One additional identical-binary release run
recorded one/eight-update L2 p99.9 250/292 ns and SPSC RTT p99.9 709 ns. It does not
replace the historical table below; scheduling and background load were uncontrolled.

## Research hypothesis

Inventory-aware passive quoting may benefit from local order book imbalance and
cross-market lead-lag signals after realistic execution costs. Profitability is
unproven; no particular production strategy is attributed to Quadrature.

## Build and correctness checks

Host: Apple M3, Mac15,12, arm64, 8 physical/logical cores, 16 GiB RAM,
128-byte cache lines; macOS Darwin 24.0.0. Apple Clang 15.0.0, CMake 4.5.0.
Exact commands, compiler build string and file hashes: `results/sprint1/environment.json`.

Project compiler flags: `-std=c++20 -O3 -march=native -Wall -Wextra -Wpedantic -Werror`.
Catch2 3.8.1 is vendored; no build-time network is required. Its separate upstream
runner is not compiled with project-specific strict warnings or sanitizers.

| Check | Observed result |
| --- | --- |
| Release build | Passed with required flags; compiler commands archived |
| Catch2 suite | 26 cases, 1,279,461 assertions passed; direct run seed 388 |
| Differential L2 test | 20,000 deterministic complete batches matched independent `std::map` reference |
| SPSC concurrent integrity | 1,000,000 128-byte payloads, all fields ordered/intact |
| Integrated pipeline | 100,000 normalized depth events, two threads, correct book/sequence |
| Allocation test | 0 intercepted C++ allocations during construction, 10,000 book/queue events, gap and recovery; probe self-test passed |
| ASan + UBSan | Entire suite passed; no sanitizer report in executed project tests |
| ThreadSanitizer | Entire suite passed; no data-race report in executed project tests |
| Sprint 1 independent source review | No blocking core defect found then; direct `<initializer_list>` include fixed. Current prioritized findings are above. |

Allocation interception covers `operator new`/`new[]`, aligned/nothrow variants,
in the calling thread only. It does not intercept direct `malloc/realloc` or
other threads. Source inspection found no allocating operations in the supported
book/event/queue hot paths. Tests are evidence, not proof for every execution.

## Measured latency (nanoseconds)

Canonical **first run**, selected by order rather than best result. Three complete
unsanitized release runs are archived in `results/sprint1/run_0{1,2,3}.csv`.

| Workload | Samples | p50 ns | p99 ns | p99.9 ns |
| --- | ---: | ---: | ---: | ---: |
| Timer / compiler-barrier baseline | 200,000 | 41 | 42 | 42 |
| L2: one existing-level replacement | 200,000 | 125 | 209 | 375 |
| L2: eight existing-level replacements | 200,000 | 208 | 250 | 333 |
| L2: alternating best deletion/reinsertion | 200,000 | 125 | 250 | 292 |
| L2: alternating front insertion/deletion | 200,000 | 125 | 208 | 250 |
| SPSC: local push+pop pair, 224-byte event | 200,000 | 0* | 42 | 42 |
| SPSC: two-thread round trip, 224 bytes each way | 100,000 | 209 | 292 | 541 |

`*` Zero is the recorded quantized duration, not zero execution cost. The minimum
observed positive clock step is **41 ns**, despite `steady_clock`'s nominal 1 ns
duration unit. Local-pair median is below this timer's resolution; no claim of
0 ns queue latency is valid. Timer overhead is included, never subtracted.

Across all three runs, one-replacement p50 was 84-125 ns and p99.9 209-375 ns;
eight-replacement p99.9 was 292-333 ns; SPSC round-trip p99.9 was 292-541 ns.
Do not treat one warm-cache run as a deployment guarantee.

Method: 20,000 warmups per case; capacity 256/side with 128 initially live levels
per side; deterministic synthetic events; whole-batch validation and bank-copy
cost included; per-operation `steady_clock` timing; nearest-rank percentiles.
Inputs and sample storage are allocated outside timed regions, results are
consumed, compiler barriers prevent elision, validation/sorting are untimed.
No task compilation/tests ran during the recorded measurements. Threads were
unpinned; scheduler, frequency, thermals and background load were uncontrolled.
Round trip includes two queues, busy-waiting and the OS. This is neither one-way
feed latency nor live tick-to-trade/exchange latency. No real feed was benchmarked.

## Research and delivery boundaries

Playwright successfully read official Binance/Boost sources and the C++20 draft
through an isolated headless instance after the shared MCP profile was busy.
Context7/sequential-thinking were unavailable; primary documentation substituted.
Sources, storage alternatives and assumptions: `docs/RESEARCH.md`.

The core detects sequence gaps, hides invalid books and recovers via a supplied
snapshot. Automatic REST fetch/retry, snapshot coverage, session epochs and
transport-overflow signaling are not implemented. Oversized snapshots/events are
rejected, not truncated. The adapter must certify coverage; 256 is not a claim
that a finite top-256 exchange snapshot reconstructs every deeper level.

| Research metric | Status |
| --- | --- |
| Net PnL / spread / adverse selection / inventory drift / fees | Not measured; no trading simulation |
| Sharpe / Sortino / max drawdown / turnover | Not measured |
| Train / walk-forward out-of-sample validation | Not performed |
| Venue / instrument / fee tier / historical dataset | Not selected; sequencing contract is Binance-Spot-compatible only |

## Next sprint

Implement a venue-specific capture/recovery adapter with bounded bootstrap buffers,
loss/session-epoch signaling, coverage checks and deterministic captured-event
replay. Test bootstrap races, gaps and overflow before adding strategy decisions.
Then select timestamped L2/trade data, fees and compatible instruments. Compare
passive and inventory-aware baselines, signal ablations and chronological holdout
results under conservative execution assumptions.
