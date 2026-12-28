# Project State

Updated: 2026-12-28 (Europe/Berlin). Engineering baseline audit: `66d0baa`.

## Fresh verification (2026-12-28)

Clean clones; macOS 15.0 arm64 (Apple M3), Apple clang 15.0.0 (clang-1500.3.9.4),
CMake 4.5.0, Python 3.12.14. Initial run at `5ab3d82`; code and tests are unchanged since.

| Check | Result |
| --- | --- |
| Release | CTest 1/1; 61 cases / 1,279,873 assertions passed |
| ASan + UBSan | CTest 2/2, including the negative control |
| TSan | CTest 1/1 |
| Python from `research/requirements.lock` | 130 passed |

Not re-run: latency benchmarks and PnL replay; figures below are archived. All four
CI jobs passed on Ubuntu 24.04 (C++ jobs with GCC 13.3.0); the first green run is
52366253421 on public commit `ee4c706`.

## Sprint 3 post-audit corrections and repeated replay

Engine, regression tests and both amended protocols were frozen in `18b58e6`
before corrected PnL. Original output/source bytes are preserved separately in
[original archive](results/sprint3_original_0a08a21/report.md), with 61 file hashes
in preservation.json. Original audit evidence in results/sprint3_audit_2026-12-10
is unchanged. No market archives downloaded, forecast refits or parameter selection
from corrected PnL. Both experiments still use inspected Jan09..11 research days,
not a new independent strategy holdout.

S3-006..010 are corrected: every ACK retry rechecks all send gates; matching,
publication, receive and transport clocks have independent 500 ms bounds;
terminal public/own events drain before inclusive liquidation; fixed-point units
are validated and configured buffer used; verifier independently recomputes
source mids, each attribution component and intermediate equity/funding paths.
S3-011 sizing mismatch is addressed by a separate ten-lot partial-fill experiment
and explicit hypothetical labeling of one-lot rebates. Current MM sizing is not
proof of approval, 30-day share, account fees or January 2024 filters/terms.
Those broader commercial/historical eligibility gates remain OPEN.

**130 Python tests passed** (33 more than the audited 97). Regressions cover all
three ACK retry types after age expiry/closing, future/source/transport clocks,
exact terminal book/trade/own-message ties, unsupported units, nondefault buffer,
ten-lot partial fills/cancel races, client/venue separation and offsetting-component
or intermediate-path corruption. Complete one- and ten-lot synthetic replays repeat
byte-for-byte. Default collection is restricted to tests_python, excluding archived
source snapshots; 130 tests collected. No C++ source changed or build/latency rerun.

### Corrected one-lot experiment

Three-day raw replay completed: 90 daily/30 aggregate scenarios, 18 ledgers and
32,620 executions. Independent source-mid/component/path verification passed.
All 90 daily fills-count/gross/fees/funding/net totals equal the original values
(maximum net difference 0 USDT). Submission/cancel/stale-decision counters change
in 15/25/30 scenario rows respectively (maximum absolute difference 2 each).
These fee-repriced rows are not independent events. The fixes did not change
observed monetary PnL; boundary regressions still demonstrate the original defects.
Detailed comparison: results/sprint3/original_vs_corrected.csv.

Corrected OBI5 net USDT (maker fees, fixed 5.5 bp terminal taker fee and declared
1 bp absolute-position funding stress included):

| Latency per component | Maker 2 bp | Maker 0 bp | Hypothetical rebate -0.5 bp |
| ---: | ---: | ---: | ---: |
| 5 ms | -42.481702 | 6.346130 | 18.553088 |
| 10 ms | -32.743332 | 13.285542 | 24.792761 |
| 15 ms | -27.623137 | 15.924299 | 26.811158 |

One-lot orders (0.001 BTC) fail the current published MM ten-times-minimum sizing
criterion; negative maker-fee rows are arithmetic what-ifs, never a program-compliant
execution claim. Zero-maker Pro account entitlement remains separately unverified.
The existing 10 ms OBI attribution remains (USDT):
`6.280100 - 19.981050 + 27.411950 - 46.384944 - 0.069388 = -32.743332`.
Inventory peaked at 8 lots, below the cap of 10.

### Separate ten-lot sizing experiment

Initial maker order size 10 lots = 0.010 BTC; partial executions can be smaller.
Inventory cap 100 lots, buffer 20, penalty 0.1 tick/lot and capital reference
100,000 USDT preserve the original order-unit risk settings. These settings were
specified structurally before PnL, not optimized. This satisfies the published
current sizing criterion only, not the complete MM program or historical terms.

| Latency per component | Maker 2 bp | Maker 0 bp | Conditional rebate -0.5 bp |
| ---: | ---: | ---: | ---: |
| 5 ms | -201.650204 | 200.559115 | 301.111444 |
| 10 ms | -174.603099 | 200.482023 | 294.253303 |
| 15 ms | -168.071379 | 181.667948 | 269.102779 |

The complete ten-lot replay has 90 daily/30 aggregate scenarios, 18 ledgers and
36,735 executions. Peak inventory is 80 lots (0.080 BTC), below the 100-lot cap.
At fixed 10 ms, OBI5 has 5,877 maker execution rows / 40,457 executed
maker lots and turnover 1,881,020.5908 USDT. Maker 2 bp attribution (USDT):
`51.485000 - 182.699700 + 335.615700 - 378.162362 - 0.841737 = -174.603099`.
Minute-marked drawdown is 226.664793 USDT; descriptive annualized
Sharpe/Sortino are -13.730301/-21.929411.
Independent lookup/component/path/risk checks pass; maximum net-PnL residual is
2.85e-14 USDT, maximum turnover residual 1.17e-10 USDT. Full and partial execution
quantities also respect initial order size for every order ID. Results are not a
tenfold scaling of the one-lot policy and are not an attainable-rebate claim.

All rows retain the L2 FIFO/no-impact/constant-latency limitations. Increased size
makes the no-impact assumption more uncertain. Funding is a scenario, not dated
historical funding or a worst-case bound. Three days and minute-marked risk are
not stable Sharpe/Sortino or intraminute drawdown evidence. S3-001..005 calibration,
production mechanics, independent holdout and runtime-cache evidence limits remain
open; Sprint 4 synchronized receipt/decision/send/ack capture is still required.

Evidence: [corrected report](results/sprint3/report.md),
[ten-lot report](results/sprint3_size10/report.md),
[corrected verification](results/sprint3/verification.json),
[ten-lot verification](results/sprint3_size10/verification.json),
[execution contract](research/SPRINT3.md). Earlier sections below are historical
and superseded on Sprint 3 implementation/status by this amendment.

## Historical independent Sprint 3 audit status

Review of `0a08a21`: six new OPEN findings, one P1 / three P2 / two P3
(`AUDIT_LOG.md`, S3-006..011). ACK-triggered retries can reuse expired observations;
terminal liquidation preempts simultaneous public events. The publication-only
freshness gate also admits two real Jan09 timer times per delay with matching
state older than 500ms, including a 3939ms publication-lag delta. Numerical PnL
impact of these policy issues is unmeasured; original results are retained.

P1 economic applicability: the current published MM program's 10x-minimum sizing
criterion implies 0.01 BTC, whereas the simulated order is 0.001 BTC. Negative
maker tariffs remain what-if repricings, not proof this policy qualifies for the
program. Historical/account-specific exceptions are unverified.

97 Python tests passed again. Independent checks of all 18 ledgers / 32,620 fills,
90 daily / 30 aggregate scenarios found no cash/fee/attribution sign or arithmetic
defect; minute marks/funding also reconcile. The frozen engine remains unchanged;
no full replay or corrected PnL is claimed. Evidence: `results/sprint3_audit_2026-12-10/`.

## Original Sprint 3 execution baseline (superseded by corrections above)

Protocol and Python replay engine were committed as `a06100b` before the first
real PnL run. Existing Bybit BTCUSDT L2/trades for 2024-01-09..11 were replayed
without downloading data or refitting Sprint 2 coefficients. Baseline inventory
quotes and OBI5-only passive skew were evaluated at 5/10/15 ms **per component**
(publication-to-observation, entry, cancellation and response), with five maker
fees: 2, 0, -0.2, -0.35 and -0.5 bp per fill. Fees reprice identical executions.
This gives 90 daily and 30 aggregate scenarios on previously inspected research
days; it is not a new independent strategy holdout.

Orders are one lot (0.001 BTC), one per side, with a 10-lot inventory limit and
two-lot local headroom. FIFO starts behind 2x displayed depth; only exact-price
opposite-aggressor trades advance it. Cancellations do not advance the queue,
activation-time fills are excluded, and fills can race delayed cancellations.
Post-only checks use the reconstructed venue book on arrival. Feed older than
500 ms gates decisions; source integrity failures abort the whole replay.
Quote interval 200 ms, half-width/skew cap 5 ticks, inventory penalty 1 tick/lot.
Prices, quantities and cash principal are integers. No live gateway is added.

Three-day OBI5-skew net USDT, including the fixed 5.5 bp terminal taker fee and
separate 1 bp absolute-position funding stress at 08/16 UTC:

| Latency per component | Maker 2 bp | Maker 0 bp | Rebate -0.2 bp | Rebate -0.35 bp | Rebate -0.5 bp |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 5 ms | -42.481702 | 6.346130 | 11.228913 | 14.891000 | 18.553088 |
| 10 ms | -32.743332 | 13.285542 | 17.888430 | 21.340595 | 24.792761 |
| 15 ms | -27.623137 | 15.924299 | 20.279042 | 23.545100 | 26.811158 |

The fixed 10 ms / VIP0 example reconciles as follows (USDT):

| Strategy | Spread | Adverse cost | Inventory drift | Gross | Trading fees | Funding stress | Net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 6.451900 | 24.970450 | -10.770250 | -29.288800 | 54.046226 | 0.079043 | -83.414070 |
| OBI5 skew | 6.280100 | 19.981050 | 27.411950 | 13.711000 | 46.384944 | 0.069388 | -32.743332 |

At 10 ms, OBI5 has 4,964 maker fills versus baseline 5,809; observed peak inventory
is 8 lots for both. OBI5 turnover is 230,791.7698 USDT (23.079177x reference capital
10,000 USDT). Marked-minute maximum drawdown is 40.118841 USDT at maker 2 bp and
18.989046 USDT at maker 0 bp. Corresponding descriptive annualized minute-change
Sharpe/Sortino are -22.002466/-31.399701 and 8.915726/13.505348. Three days and
minute sampling do not establish stable risk ratios or intraminute drawdown bounds.
OBI5 loses on Jan10 even at zero maker fees. All fee/delay/baseline results survive;
the 15 ms outcome is not evidence that added latency improves a live strategy.

Verification: **97 Python tests passed**, including a complete repeated synthetic
replay with byte-identical output. Independent duplicate 10 ms OBI states match
fills, equity, cash and counters on all three real days. Every scenario reconciles
`Net = Spread - AdverseCost + InventoryDrift - TradingFees - FundingStress`;
daily positions start/end flat. Per-fill 1 s markouts are computed after replay,
never accessed by quoting. No C++ source changed; prior C++ build/latency figures
below are historical and were not rerun in this sprint.

Independent saved-ledger reconciliation checked 18 execution ledgers containing
32,620 fills (maker plus terminal taker); maximum cash/fee/attribution/turnover
residual is 1.4552e-11 USDT and global peak inventory 8 lots. The frozen engine
still matches `a06100b` byte-for-byte; source, cache and output hashes are retained.

Evidence: [report](results/sprint3_original_0a08a21/report.md), [aggregate metrics](results/sprint3_original_0a08a21/aggregate_metrics.csv),
[daily metrics](results/sprint3_original_0a08a21/daily_metrics.csv), [verification](results/sprint3_original_0a08a21/verification.json),
[protocol](research/sprint3_protocol.json) and [execution contract](research/SPRINT3.md).
Per-fill attribution and minute equity paths are archived in results/sprint3.

Disposition: restrictive L2 FIFO and constant delays are assumptions, not observed
individual queue position or physical receipt order. The 100 ms archive cannot
resolve true arrival depth at 5-15 ms. Historical account fees/filters/funding,
market impact, request throttling and private-stream recovery remain unverified.
Funding is an explicit scenario, not historical reconstruction or a proven bound.
No standalone processing-time delay is modeled. S2-004 archival timestamp limits
remain accepted; Sprint 4 synchronized receive/decision/send/ack capture and new
independent periods are the empirical gate. Retail maker 2 bp is negative at all
three delays; conditional zero-fee/rebate gains do not establish deployable edge.

The sections below preserve earlier Sprint 2/Sprint 1 evidence and their original
pre-execution findings; this section supersedes their forward-looking Sprint 3 status.

## Methodology amendment (2026-12-10; no data download/refit)

Verification: 91 Python tests passed, including explicit Bartlett/day-gap covariance, weighted loss ratios, correlated-null coverage and exact two-leg fee thresholds. No C++ source changed.

Newey-West HAC on stored 300s loss blocks corrects covariance between blocks;
primary 24 lags (2h), fixed sensitivities 6/12/48. OBI5/1s full OOS MSE 2.854142 bp²,
95% HAC CI [1.334606,4.373678]bp²; paired improvement 0.062399 bp²,
CI[0.049922,0.074876]bp²; relative reduction 2.13948%, CI[1.2084%,3.0706%].
Equal-MSE two-sided normal p=1.1049e-22, Bonferroni 21 p=2.3203e-21. Lead50 and
VPIN remain unconfirmed. These are conditional asymptotic results, not regime
certainty: correlated-null simulation coverage is 91.6% vs nominal 95% (IID 45.1%).
Dependence correction is implemented; residual calibration/three-day limits remain.
Original bootstrap results below are retained as historical outputs. New files:
results/sprint2/hac_metrics.csv, hac_method.json, fee_scenarios.json.

OBI5 is exclusively a market-making quote-skew/reservation-price input, not a
taker-entry signal. Fee-only maker-maker cycle break-even is approximately 4 bps
at VIP0, 0 bps at eligible zero-maker Pro 5/6, and -0.4/-0.7/-1 bps for G1 MM1/2/3.
Rebates and zero fees do not remove adverse selection, queue, inventory, funding
or emergency-exit costs. Current published scenarios checked 2026-12-10 are not
January 2024 account/filter/fee certification; net economics await Sprint 3 fills.

S2-004 exchange timestamps: ACCEPTED known archival limitation. Sprint 3 will
prespecify 5/10/15 ms data-availability/processing sensitivity plus entry/cancel/ack
latency. Simulation mitigates assumptions, cannot establish actual receipt order
or resolve 100 ms batching. Sprint 4 live receive/decision/send/ack timestamp capture
and clock uncertainty on independent periods is the empirical closure gate.
Historical nominal 1s is a recorded-asof return: observed source separation
599–1201ms, median 1000 ms; this measurement limit remains documented.

## Stage and audit resolution

Sprint 2 complete: real public archives acquired, reconstructed and evaluated in
one locked chronological research run. Code/protocol were committed as `97771e9`
before real OOS model results. Real execution timestamps are retained in the run
metadata; this documentation was finalized on 2026-12-09.

## Sprint 2 dataset and verification

Target: Bybit linear BTCUSDT perpetual L2 snapshots/deltas and trades. Leader
candidate: Binance USD-M BTCUSDT perpetual best quotes (BBO) and trades. Four
consecutive daily archives, 2024-01-08..11, selected for compatible public archive
availability rather than prediction outcomes. Binance BBO is not claimed to be
full L2, and aggregate percentage-band bookDepth is not substituted for L2.

| Verified item | Observed result |
| --- | ---: |
| Completed archives | 16 / 16 |
| Compressed raw bytes | 2,892,998,014 |
| Bybit L2 messages | 3,455,702 |
| Bybit individual trades | 11,196,631 |
| Binance BBO updates | 102,774,883 |
| Binance individual trades | 27,607,119 |
| Grid anchors after calibration exclusion | 6,839,997 |
| Python tests | 86 passed before first real OOS run |
| Walk-forward fold/model/horizon rows | 189 |
| Pooled model/horizon rows | 63 |
| Fixed 900s robustness rows | 21 |

All files passed streaming ZIP/gzip CRC during acquisition; eight Binance hashes
match official CHECKSUM files. All 16 raw hashes/sizes and retry ledgers were
independently rechecked. Bybit hashes are local fingerprints, not published
independent authenticity attestations. Four transient final-day HEAD/DNS errors
were retried with the same dates/products, preserving initial errors. Provenance:
`data/manifest.json`, `data/download_attempt_01.json`, and retry records.

All recorded L2 messages passed the declared native-window sequence/time/spread/
count checks. Positive publication-gap median is 100 ms and p99 is 104 ms on each
day; D2/D4 maximum gaps are 5705/12430 ms. Structural validity is not uninterrupted
wall-clock freshness: source gaps, stale prices, initial prefixes, recovery
segments and unavailable labels were masked. Files start near UTC 00:00:01.073
and include the following boundary snapshot; UTC grids and the one-second purge
prevent training labels crossing the OOS boundary.

The explicit Python `bybit_native_window` policy follows the maintained subscribed
top-500 view, with exact depth and continuity checks and no trim/fill. Its pre-model
coverage amendment and primary-source justification are recorded in
`research/coverage_policy_note.md`. Generic initial-prefix mode and the C++ immutable
coverage policy remain unchanged. Exact counts corroborate, not independently
prove, upstream prefix truth. C++ source, tests and latency were not rerun or
modified in Sprint 2; historical verified engineering results remain below.

## Sprint 2 chronology and protocol

50 ms anchor grid; horizons 10/25/50/100/250/500/1000 ms. OBI uses K=1/5/10 and
weights 1/k; primary K=5. VPIN-like unsigned aggressor imbalance uses 20 completed
volume buckets, with V=78.498283333333 BTC frozen from the excluded first UTC hour
of D1 (volume divided by 60). No unfinished bucket or future-price classification
is used. Initial calibration plus the assumed trade-publication delay is excluded.

Features use strict past-asof timestamps. Trades assume 100 ms publication delay;
leader delay 50 ms is primary, with fixed 0/10/100 ms sensitivities. These are
assumptions, not measured latencies. Labels use last observed valid mids at/before
t and t+h, never a later quote backfill. Future-input/future-label mutation tests,
segment/gap masks and prior-day trade tails check computational chronology.

Expanding train -> OOS: Jan08 -> Jan09; Jan08-09 -> Jan10; Jan08-10 -> Jan11.
Training labels reaching OOS are purged using the maximum one-second horizon.
Scales/intercepts/fixed ridge coefficients use earlier data only. No signal,
sign, horizon, depth or delay was selected using OOS outcomes. Both model and
control use the same valid observations. Primary family: 3 signals x 7 horizons,
Bonferroni 21. Paired-loss uncertainty uses 300s UTC blocks and a predeclared 900s
sensitivity, stratified by observed OOS day. Overlapping ticks are not independent
samples; the pooled primary 300s/900s analyses have 864/288 time blocks.

## Sprint 2 statistical results

Independent audit of `6e1d14c` (2026-12-09): all 6,839,997 anchors matched an
independent pandas backward-asof check for OBI5/y_1000. UTC train/OOS purge and
nine primary 1s training fits passed; 86 Python tests passed again. The 2.13948%
point estimate is reproduced. Consecutive paired-loss block correlations are
0.50-0.74 at 300s and 0.55-0.83 at 900s: nominal CI/p calibration remains
unresolved despite arithmetic reproduction and agreement of the two block scales.
OBI receipt-time availability and net economic value remain P1 evidence gaps.
See `AUDIT_LOG.md`, independent Sprint 2 audit, and `results/sprint2_audit_2026-12-09/`.

Representative predeclared 1000 ms horizon, pooled over three OOS days. IC is raw
signal/target Pearson correlation. Improvement = 1 - MSE(signal+controls) /
MSE(controls), i.e. relative MSE reduction, not an additive change in total R2.
Directional controls: own past 100 ms return. VPIN absolute-return controls:
own past absolute one-second return and trade intensity.

| Primary signal | OOS N | Raw feature IC | Relative MSE reduction | 95% block CI, same units | Bonferroni p | Positive daily folds |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| OBI5 -> signed return | 5,183,361 | 0.146907 | 2.13948% | [1.72675%, 2.6852%] | 0.010495 | 3/3 |
| Leader return, assumed 50ms delay -> signed return | 5,179,805 | 0.078869 | 0.33956% | [-0.14494%, 0.85560%] | 1 | 2/3 |
| VPIN-like20 -> absolute return | 5,183,253 | 0.006253 | -0.06474% | [-0.13394%, 0.01290%] | 1 | 0/3 |

OBI5 has positive paired improvement at 100/250/500/1000 ms: 4 of 12
cadence-supported primary cells. All four retain the criterion under 900s blocks;
at 1s the 900s CI is [1.63096%, 2.8608%]. The p=0.010495 value reaches the
2000-draw bootstrap's Bonferroni-adjusted resolution floor; it is not ultra-precise
external significance. Lead-lag has raw association but its incremental value is
not confirmed after controls/multiplicity. VPIN adds no confirmed predictive
value here and slightly worsens the point-estimate error at the supported horizons.
The VPIN model's larger prediction IC must not be attributed to VPIN: the model
also contains volatility/activity controls; the signal's own IC is only 0.006253.

These are conditional, four-day archival findings, not regime-robust or profitable
trading evidence. Observed 300s/900s inter-block dependence can understate
uncertainty; there are only three OOS days. Pooled OOS OBI10ms labels are
97.830699% zero (Jan11: 93.493892%; Jan09/10: about 99.999%) due to the published
feed cadence/phase. The 10/25/50ms cells are computed
diagnostics, not resolved underlying-book returns or actionable alpha evidence.
No observer receive timestamps or independently synchronized cross-venue clocks
exist. Computational no-lookahead is checked under declared availability
assumptions; physical cross-exchange causality is not fully proven.

Economic scale audit: control/full RMSE is 1.707788/1.689421 bp, a 0.018368bp
decrease (1.07552%). At median OOS price 46,435.95 and illustrative 0.1-USDT tick,
that error decrease is 0.085292 USDT/0.852919 ticks; it is not a return or profit.
Absolute full-model predictions have median/p99 0.240293/0.374576bp. Current
published Bybit base VIP0 maker/taker fees are 2/5.5bp per fill; illustrative
two-leg fees are 4/7.5/11bp. Current references do not certify January 2024/account
terms; historical filters/fees and fill/spread/latency accounting remain unmeasured.
References and calculations are retained with the independent audit.

Artifacts: `results/sprint2/report.md`, `data_quality.md`, three inspected PNGs,
fold/pooled metrics, coefficients, block errors, robustness CSV, exact source/input
hashes and execution logs. Raw/processed data stay local and ignored by Git;
metadata and results are versioned. Reproduction: `research/README.md`.

## Sprint 1 guarded-core audit resolution (retained)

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

## Prior C++ build and verification (unchanged)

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

## Last measured C++ latency (nanoseconds; unchanged)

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

Next: validate the fixed OBI model on new, longer independent periods before any
parameter changes; capture synchronized receipt-time feeds to assess actual
lead-lag and latency; then build conservative replay/fill/fee accounting and
inventory-aware quoting. Venue I/O, cancellation integration and remaining C++
allocation/performance validation are still required before deployment claims.

## Research hypothesis and results

Inventory-aware passive quoting with imbalance/lead-lag remains an unproven
hypothesis. Historical research venues/instrument/data are selected above; live
venue integration, fee tier and execution model are unselected. The generic C++
range contract is Binance-Spot-compatible, while the offline decoder implements
its explicitly distinct Bybit native-depth contract. No private-firm strategy is attributed.

| Research metric | Status |
| --- | --- |
| Net PnL / spread / adverse selection / inventory drift / fees | Not measured; no simulation |
| Sharpe / Sortino / maximum drawdown / turnover | Not measured |
| Train / chronological walk-forward OOS | Sprint 2 completed: three frozen expanding-day folds; longer independent validation still required |
