# Project State

Updated: 2026-12-08 (Europe/Berlin). Baseline audit: `66d0baa`.

## Stage and audit resolution

Sprint 2 is in progress: a locked public-archive download/reconstruction/feature/
walk-forward pipeline and Python tests are implemented. The declared dataset is
BTCUSDT on Bybit linear and Binance USD-M for 2024-01-08..11. At protocol/code
freeze, large archive downloads are still running and no real OOS model results
have been calculated. `data/manifest.json` tracks verified completion; partial
raw files are not treated as data. The original C++ results below are retained.

Research policy and the pre-outcome native-depth coverage amendment are in
`research/protocol.json` and `research/coverage_policy_note.md`. The research
decoder has an explicit Bybit native top-500 window contract; C++ generic
snapshot coverage remains unchanged. This source is about 100 ms cadence, so
10/25/50 ms labels are resolution-limited. Without receive timestamps, the study
can verify computational chronology under declared availability assumptions but
cannot prove physical cross-venue causality.

Sprint 1 core plus guarded feed/recovery integration implemented. No demonstrated
P0/CRITICAL existed in the audit. All three P1/HIGH findings A-001, A-002 and A-003
are addressed for the supported normalized feed -> guarded quote path. The lower
level L2Book remains a reconstruction primitive, not authority to submit orders.

- A-001: owner-driven bounded bootstrap/replay and retry state machine, exact
  generation/session/request tokens, same-domain sequence floor, and fresh
  advancing diff required after snapshot. Ordinary reconnect retains the floor;
  only an explicit genuine sequence-domain reset permits lower sequence IDs.
- A-002: coherent out-of-band atomic health invalidates on full-ring loss or
  disconnect even without a later packet. Gate validates local monotonic clocks,
  producer receive age and continuity; stale sequence traffic cannot renew it.
- A-003: sorted complete/prefix coverage metadata, immutable safe-price bounds,
  and configured multi-level decision depth; unknown deeper updates never widen
  the certified snapshot domain. Exhaustion triggers gated recovery.
- A-004/P2: UBSan compile policy is fatal, with a separate negative control that
  requires both a signed-overflow diagnostic and nonzero process exit.

No new blocking defect was found by independent source review. Open P2 work:
whole-process allocator evidence (A-005), loaded-slot/cache behavior (A-006), and
full depth/batch/error workload matrix (A-007). A-008 remains open: individual
latency samples are not archived. A-009 is mitigated by the new external timeout
runner; direct standalone binary loops remain unbounded. See AUDIT_LOG.md.

## Build and verification

Fresh build directories: `build-fixes`, `build-fixes-asan`, `build-fixes-tsan`.
All project targets use `-std=c++20 -O3 -march=native -Wall -Wextra -Wpedantic
-Werror`; ASan/UBSan adds `-fno-sanitize-recover=all`. Catch2 3.8.1 remains a separate
uninstrumented upstream runner; project test TUs and core accesses are instrumented.

| Check | Executed result |
| --- | --- |
| Clean-directory release compile and CTest | Passed |
| Direct release test run, RNG seed 388 | 61 cases / 1,279,873 assertions passed |
| ASan + fatal UBSan CTest | 2/2 passed: project suite + negative-control wrapper |
| TSan CTest | 1/1 passed; no report in executed project suite |
| UBSan negative control | Intentional overflow rejected with exit 1 despite halt_on_error=0 |
| Legacy concurrent transport | 1M 128-byte payloads, ordering/integrity |
| Guarded concurrent pipeline | 100k events, consumer-owned state and quote consistency |
| Allocation scope | 0 intercepted current-thread C++ allocations through guarded setup, recovery, 10k event/quote cycles and disconnect |
| Failure/recovery regressions | Crossed REST-response tokens, rollback, explicit reset, terminal loss, stale backlog, silence, invalid clocks, bounded retries/bootstrap, aged replay, coverage/depth exhaustion passed |

Allocation interception does not detect direct C malloc/realloc or worker-thread
allocation. Fixed-array source review found no allocating supported hot-path
operation; the broader allocator audit remains open. Sanitizer success is evidence
for executed paths, not a proof over all interleavings.

Commands, source/binary hashes and full CTest outputs are archived under
`results/fixes_2026-12-08/`. Compiler: Apple Clang 15.0.0, arm64. Hardware identity
references the prior verified M3/Mac15,12/16-GiB/128-byte-cache-line inventory; it
was not queried again during this fix run. Current OS/compiler strings are in
`environment.json`.

## Latest measured latency (nanoseconds)

Canonical first of three new unsanitized release runs, selected by order rather
than lowest latency. Previous Sprint 1 and audit records are retained unchanged.

| Workload | Samples | p50 ns | p99 ns | p99.9 ns |
| --- | ---: | ---: | ---: | ---: |
| Clock / barrier baseline | 200,000 | 41 | 42 | 83 |
| L2: one replacement at 128/side | 200,000 | 125 | 417 | 1208 |
| L2: eight replacements at 128/side | 200,000 | 208 | 292 | 500 |
| L2: alternating best delete/reinsert | 200,000 | 125 | 292 | 500 |
| L2: alternating front insert/delete | 200,000 | 125 | 333 | 541 |
| SPSC: local push+pop, 224-byte event | 200,000 | 0 | 42 | 42 |
| SPSC: two-thread RTT, 224 bytes each way | 100,000 | 209 | 292 | 584 |
| Guarded publish + apply + quote, eight updates | 200,000 | 209 | 292 | 541 |

The local pair's recorded zero median is below the observed **41 ns** positive
clock step, not zero work. Timer overhead is included; no subtraction or trimming.
Warmup: 20k/case. 128 live levels/side, capacity 256; synthetic deterministic
inputs. Per-operation steady_clock and nearest-rank percentiles. Inputs/storage,
validation, sorting and CSV writing are outside timing; results are consumed and
compiler barriers materialize state. Guarded case includes publication, event
copy, health/session, bounded pump, sequence/timestamp/coverage and quote gate;
it is same-thread and does not measure inter-thread queueing or network latency.
RTT is a two-thread/two-queue handshake, not one-way feed or tick-to-trade latency.

All three run checksums match. One-update L2 p99.9 spans 250-1208 ns; eight-update
p99.9 292-500 ns; RTT p99.9 584-667 ns; guarded path p99.9 541-542 ns. The noisier
first run is retained. Scheduling, affinity, DVFS, thermals and background load
were uncontrolled; causation of cross-run tail differences is not established.
No task compilation/tests ran during measurements. The harness limits each
process to 30 seconds and archives nonzero/timeout outcomes.

Reproduce into a new output directory:

```sh
python3 scripts/run_benchmarks.py --build build-fixes --output results/new_run --runs 3 --samples 200000 --timeout 30
```

## Supported boundary and next work

RecoveringBook is the only supported source of authorized quote observations.
Network producer never mutates its book. GuardedQuotes carries the coherent feed
stamp and sequence; a future gateway must call current() immediately before
submission. Authorization cannot freeze a concurrent producer or retract orders
already resting at a venue. Snapshot request tokens are scheduled automatically
on faults/timeouts, but a real HTTP/WebSocket client, REST response decoder,
exchange coverage certification and order cancellation/gateway are not implemented.
The normalized tests and request/response interface do not claim live readiness.
Prefix coverage assumes the venue actually supplies a contiguous best-outward
snapshot. Caller times must share a local monotonic clock and thresholds need
venue calibration. Poll/quotes must run before decisions; no background thread
invalidates book state on behalf of an idle engine.

Next: implement the venue I/O boundary servicing snapshot requests, captured
replay, and live fault/cancellation integration. Extend allocation/performance
validation for remaining P2 issues before deployment claims.

## Research hypothesis and results

Inventory-aware passive quoting with imbalance/lead-lag remains an unproven
hypothesis. Venue/instrument/fees/data are not selected; sequence semantics are
Binance-Spot-compatible only. No private-firm strategy is attributed.

| Research metric | Status |
| --- | --- |
| Net PnL / spread / adverse selection / inventory drift / fees | Not measured; no simulation |
| Sharpe / Sortino / maximum drawdown / turnover | Not measured |
| Train / chronological walk-forward OOS | Not performed |
