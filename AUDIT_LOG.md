# Audit Log

Updated: 2026-12-10 (Europe/Berlin). Initial skeptical review of `473592f`;
P1 resolution follows audit commit `66d0baa`.

## Portfolio cleanup verification — 2026-12-28

Release, ASan/UBSan and TSan builds and the 130 Python tests were re-run from clean
clones and passed. No engine, research code, test or recorded result was changed.
Corrected documentation: the brief still described S3-006..010 as open. No finding
status changes. Not re-run: latency benchmarks and PnL replay. All four
CI jobs passed on Ubuntu 24.04 (C++ jobs with GCC 13.3.0); the first green run is
52366253421 on public commit `ee4c706`. Nineteen evidence files under `results/` contain
absolute local paths; they are retained unmodified as recorded evidence.

## Sprint 3 correction verification — 2026-12-10

Code, regression tests and both corrected protocols were frozen in `18b58e6`
before repeated PnL. Original output/source bytes are preserved under
results/sprint3_original_0a08a21 (61 preservation hashes); original audit artifacts
are unchanged. Both complete Jan09..11 raw replays exited successfully without
market-data downloads, forecast refits or selection using corrected PnL.

| Finding | Current disposition | Correction and executed evidence |
| --- | --- | --- |
| S3-006 / P2 | CLOSED implementation defect | A common send gate checks fresh publication, matching/receive/transport clocks, absolute stop time, closing latch and configured inventory headroom. All filled/cancelled/rejected ACK retries use it. Nine regressions cover expiry and both closing mechanisms; exact 500 ms and future-clock boundaries are checked. |
| S3-007 / P2 | CLOSED implementation defect | Public trades/books and queued own events at T drain before liquidation, following normal tie priorities. Complete replay regression includes a terminal bid jump 100 -> 200 ticks, same-time public trade and own cancel; liquidation and terminal markouts use the inclusive new book. |
| S3-008 / P2 | CLOSED temporal-contract defect | FeedObservation retains ts/cts/receive, and four distinct 500 ms bounds apply on every send. Raw-backed 3939 ms publication-lag regression and all six audited Jan09 clock cases are rejected; later publication cannot make matching-stale state tradable. Archive batching/physical receipt uncertainty remains S2-004. |
| S3-009 / P3 | CLOSED configuration defect | Unsupported tick/lot scales fail before source I/O. Configured risk buffer is used and must cover two full orders; unsupported sizing/cadence is rejected. Mismatched-unit, nondefault buffer and MM sizing regressions pass. |
| S3-010 / P3 | CLOSED verifier defect | Independent checker imports no execution/attribution functions. It rebuilds source fill/markout mids, each component, cash/inventory/notional/funding paths and daily/aggregate risk. Negative controls with offsetting adverse/drift or corrupted intermediate paths leave terminal totals unchanged but are rejected. Both full real experiments pass. |
| S3-011 / P1 | SIZING MISMATCH ADDRESSED; account eligibility remains unverified | One-lot rebates explicitly labeled hypothetical and inapplicable to the published sizing criterion. Separate prespecified 10-lot experiment supports partial execution, 100-lot cap/20-lot buffer and normalized inventory penalty. Initial 0.010 BTC size meets the current sizing criterion only, not approval/30-day share/account/historical terms. No program-compliant or attainable-rebate claim is made. |

130 Python tests passed (audited baseline 97, 33 additional cases), including
byte-identical complete one-/ten-lot synthetic replays. Default collection also
finds 130 tests and excludes preserved source snapshots. Client acceptance status
no longer reads unacknowledged venue fill state; a dedicated regression covers
that separation under the supported constant ordered response delays.

Corrected one-lot results: 90 daily/30 aggregate scenarios, 18 ledgers / 32,620
executions. Every original daily fill count/gross/fees/funding/net value is
reproduced exactly (net delta 0 USDT). Submission/cancel/stale-decision counters
change in 15/25/30 fee-repriced rows (maximum delta 2), not independent events.
This observed lack of monetary effect does not invalidate boundary counterexamples.
See results/sprint3/original_vs_corrected.csv and correction_comparison.json.

Separate ten-lot sizing results: 90 daily/30 aggregate scenarios, 18 ledgers /
36,735 executions, including 14,444 execution rows below initial ten-lot size.
Each order-ID cumulative quantity is <= submitted quantity; peak inventory is
80 lots, below the cap of 100. At 10 ms OBI5 net is -174.603099 USDT with maker
2 bp and +200.482023 USDT with maker 0 bp, including declared funding stress.
The sizing experiment is not a tenfold scaling of the one-lot economics.

Independent per-fill source/attribution and full saved-path checks pass on both
runs. Maximum net-PnL residual is <=2.85e-14 USDT; maximum turnover residual is
1.17e-10 USDT; fill/markout-mid and principal-path residuals are zero. All daily
positions end flat; 10 ms duplicate states match fills/equity/cash/counters each
day. Plots rendered and inspected. No C++ source/build/latency change or live
account/order action occurred.

Evidence: [corrected report](results/sprint3/report.md),
[ten-lot report](results/sprint3_size10/report.md),
[corrected verification](results/sprint3/verification.json),
[ten-lot verification](results/sprint3_size10/verification.json),
[execution contract](research/SPRINT3.md),
[current sizing references](research/sprint3_fee_applicability.json).
Existing S3-001..005, S2-004/006/010 and engineering evidence limits are not closed
by these corrections. Fee eligibility remains a blocker for an actual rebate
claim; current sizing references do not establish January 2024 contract terms.
The original findings below retain audit-time observations and are superseded on
correction status by this section.

## Engineering audit verdict

All three P1/HIGH findings A-001..003 are addressed for the supported normalized
feed -> RecoveringBook -> guarded quote path. No P0/CRITICAL was demonstrated.
The UBSan gate A-004/P2 is fixed with an executed failing-process negative control.
Three P2 evidence/performance issues remain open (A-005..007); A-008 remains open
and A-009 is externally mitigated while direct standalone loops remain unbounded.
This is not a live-ready feed or order-submission system: live HTTP/WebSocket, venue
decoding and gateway/cancel integration remain outside the implemented boundary.

Independent Sprint 2 review of `6e1d14c` on 2026-12-09 confirms the recorded
OBI5/1s point estimate and finds no computational future lookup or train/OOS
boundary leak. It quantifies unresolved receipt-time, economic and uncertainty
limits below. Observed serial dependence persists between bootstrap blocks;
reproducing the CI/p arithmetic does not establish its statistical calibration.

Priority: **P0** = demonstrated critical corruption/race in supported use;
**P1** = must close before a live feed can authorize quoting;
**P2** = close before claiming comprehensive allocation/latency validation;
**P3** = evidence or tooling hardening. Initial observations below are retained;
each fixed finding has an explicit resolution/status rather than removing history.

## Historical independent Sprint 3 execution audit — 2026-12-10

Audited commit: `0a08a21`; replay engine still matches frozen `a06100b`.
Scope: `research/backtest.py`, `backtest_report.py`, `backtest_verify.py`, execution
tests, protocol/contract, 18 execution ledgers, equity paths and scenario records.
[Audit evidence](results/sprint3_audit_2026-12-10/README.md) is separate from the
unchanged original run. At that audit, six new OPEN findings: **one P1, three P2, two P3**.
P1 denotes a blocker for applying the claimed economic scenario; P2 denotes
execution-contract correctness or temporal-validity risk; P3 is validation or
configuration hardening. Existing S3-001..005 limitations remain open as recorded
below; no new P0 or cash/fee conservation defect was demonstrated.

### FIFO

The supported one-lot, one-order-per-side contract is internally consistent:
exact-price opposite-aggressor trades deplete `ahead`; consuming exactly all
ahead quantity does not fill the own lot; residual volume fills it once.
Activation-time trades cannot fill, cancellation in flight can lose to a trade,
and old acknowledgements cannot clear a replacement ID. Fixed two-lot headroom
and delayed local inventory are consistent for this restricted model. No
duplicate fill or in-contract FIFO arithmetic defect was found
(`backtest.py:29-37,57-68,91-127`; `test_backtest.py:14-68`).

S3-001/P1 remains a **model calibration limit**: twice displayed depth,
no cancellation advancement, no trade-through fills and no market impact are
explicit counterfactual assumptions. Reduced fill probability is not a PnL
lower bound; it may omit adverse fills too. This is disclosed, not a newly found
implementation error. [Public replay-model guidance](https://hftbacktest.readthedocs.io/en/latest/order_fill.html)
also distinguishes guessed MBP queue position from actual execution evidence.

### Latency, freshness and event ordering

**S3-006 — P2 / RESOLVED in 18b58e6 (original observation): ACK-triggered retries bypass the current freshness check.**
Locations: `research/backtest.py:57-68,70-89,110-115`.
Freshness is checked only by the 200ms timer. Filled/cancelled/rejected ACKs call
`submit()` directly; it does not recheck current age or an explicit closing flag.
Reproducer: publication t=0, fresh decision 400ms, entry/accepted 410/420ms,
fill 501ms, fill ACK 511ms. The ACK creates a new entry arriving at 521ms although
the observation is already 511ms old, exceeding the configured 500ms. The next
timer is 600ms. This is stale-intent reuse, not future-price lookahead.

Required: one send-time eligibility check for every submission/retry, including
freshness, session-closing state and inventory; regressions for all three ACK
paths after expiry. If intent deliberately stays valid until the next timer,
define that weaker contract explicitly instead of a strict 500ms quote gate.
Effect on saved real PnL has not been measured; no corrected PnL is claimed.

**S3-007 — P2 / RESOLVED in 18b58e6 (original observation): terminal liquidation preempts equal-time public events.**
Locations: `research/backtest.py:195-208`.
The terminal branch runs before normal public-trade/book/own-message tie logic.
A complete 6s synthetic replay has a long lot and a snapshot exactly at terminal
5900ms changing best bid from 100 to 200 ticks. `flatten()` uses 100. This differs
from the advertised public-events-before-own-messages convention and changes
the exit price. It also makes inclusive terminal markouts and the liquidation
book follow different boundary conventions in this fixture.

Required: drain the appropriate public events at T before liquidation, or define
and test a separate strict-left terminal contract consistently for price,
markouts and cancellation. The three real days have no exact terminal book or
trade ties, so this counterexample does not demonstrate incorrect saved exit
prices. Add boundary regressions, not only repeated static-book replay.

**S3-008 — P2 / RESOLVED in 18b58e6 (original observation): publication freshness does not bound matching-state age.**
Locations: `research/backtest.py:71,222-224`; `research/sprint3_protocol.json`,
`max_book_age_ms`.
The local payload drops `cts`; the age gate uses publication `ts` only. Jan09
raw line 229408 (cache index 229407) is a genuine delta, not a heartbeat: 37 bid
and 57 ask updates, cts=1704781349434, ts=1704781353373, publication lag 3939ms.
At decision 1704781353400000us, publication age is 27ms but matching-state age is
3966ms. Neighboring real deltas have 95ms and 6ms publication lags.

All 431,990 timer times/day were checked against actual delayed feed arrivals
with the engine's strict receive-before-timer tie rule. Jan09 has two such
publication-fresh/matching-stale decision times at each of 5/10/15ms, hence 12
baseline/skew bot decisions. Jan10/11 have none. The other Jan09 case is
publication age 428ms versus matching age 523ms. Both occur before closing.

This is not future information: the policy permits old matching state as newly
published information. If 500ms intentionally constrains publication only, that
must be the explicit contract; it does not guarantee decision-relevant matching
freshness. Preserve both timestamps and define/test separate publication,
matching-state and transport ages. Direct fills in the inspected long-lag window
were absent; later queue/PnL effects are unmeasured. Source semantics are supported
by [Bybit's ts/cts definitions](https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook).

### Lookahead

No forward price/markout lookup was found in the supported execution path.
Venue state advances by cts; the strategy receives only payloads scheduled at
publication ts plus feed delay. Trades preserve execution microseconds.
Coefficients are selected from earlier training days, without a forecast refit
(`backtest.py:195-240,292-301`). Future marks are loaded after the replay loop
and are used only for attribution (`241-259`). Ties exclude a newly arriving
order from a simultaneous trade. Physical receipt order, 100ms batching and
zero computation time remain disclosed assumptions, not empirically closed
causality claims. S3-006/008 remain temporal-policy findings despite no future
mark access.

The local `accepted` handler checks shared venue `order.active` (`104-106`) before
a delayed fill ACK. This couples status/cancel counters to unacknowledged venue
state. Under the current constant ordered response delays, a resulting cancel
could only arrive after the fill ACK, so no additional execution/PnL defect was
demonstrated. Separate venue and client state before adding variable response
delays; do not treat this fixed-delay review as validation of that extension.

### Fees

Positive maker fees, negative rebates, terminal taker fees and funding-stress
units reconcile for all 90 daily/30 aggregate scenarios. Principal is in
0.0001-USDT units; fee = absolute traded notional * bps / 10000. Terminal taker
uses the explicitly fixed 5.5bp stress, not the maker tariff. Repricing identical
executions is valid because fees do not feed the frozen quote policy. It is not
an evaluation of a fee-adaptive strategy. Historical entitlement/filters/funding
and independent economic validation remain open under S2-010/S3-001..004.

**S3-011 — P1 / SIZING ADDRESSED; ENTITLEMENT UNVERIFIED (original observation): rebate-program sizing conflicts with the one-lot policy.**
Locations: `research/sprint3_protocol.json`, `order_lots`, `btc_per_lot`,
`maker_fees_bps`; `research/backtest.py:289-290`.
The published [Bybit derivatives MM program](https://www.bybit.com/en/help-center/article/Introduction-to-the-Market-Maker-Incentive-Program)
states that orders should be at least 10x the instrument minimum. The
[current BTCUSDT instrument response](https://api.bybit.com/v5/market/instruments-info?category=linear&symbol=BTCUSDT)
gives minOrderQty=0.001 BTC: the published sizing criterion is therefore 0.01 BTC.
The replay uses 0.001 BTC, one tenth of that criterion, while the three negative
fee rows reference Group1 MM rebates -0.2/-0.35/-0.5bp. References checked
2026-12-10; they do not certify January 2024 or private account terms.

These rows remain valid arithmetic what-if repricings, but cannot be treated as
program-compliant executions without documented exceptional terms. The public
text mentions notification of noncompliant sizing, not automatic per-fill rebate
rejection; this audit does not invent an enforcement rule or deny an unknown
account agreement. Close with applicable documented eligibility/size terms or a
new frozen compliant-size experiment. Multiplying order quantity by ten needs
queue, partial-fill and inventory changes: the current engine explicitly supports
only one lot. Zero-maker Pro scenarios are distinct from this MM sizing finding;
their account eligibility also remains unverified.

**S3-009 — P3 / RESOLVED in 18b58e6 (original observation): protocol units and risk-buffer settings are not enforced.**
Locations: `research/backtest.py:62,159-161,257-270,289-290`.
Scales 10/1000, cash divisors 10000/20000 and local headroom 2 are literals.
`price_tick_usdt`, `btc_per_lot` and `local_risk_buffer_lots` can change in JSON
without changing those calculations; only `order_lots` is rejected if unsupported.
The frozen 0.1/0.001/two-lot contract is correct. Derive conversions consistently
or reject incompatible settings before replay; test a mismatched-unit config.
Do not silently reprice an incompatible scenario as if it used new units.

### PnL attribution and accounting verification

The signed-vintage identity is valid:
`q*(m-p) + q*(m_h-m) + q*(m_T-m_h) = q*(m_T-p)`.
Because daily summed q is zero, aggregate gross equals -sum(q*p), or terminal
cash. Distinct fill vintages superpose; no duplicated net charge for overlapping
markouts was found. This is a declared allocation convention, not a unique causal
estimate of adverse selection or a time-local inventory-PnL decomposition.
Adverse and drift terms can legitimately offset.

Independent reconciliation in this audit checked **18 ledgers / 32,620 fills**:
all fill/markout mids and per-fill components match cached cts-asof values;
minute cash/position marks and 08/16 UTC funding paths match exactly. Maximum
fee/net residual is 3.56e-15 USDT; daily/aggregate risk-statistic residual is
4.27e-14. No negative markout indices were observed; selected markout ages are
at most 111.5ms in the current files. These checks do not calibrate hypothetical
fills or independently reconstruct the original book from raw data.

**S3-010 — P3 / RESOLVED in 18b58e6 (original observation): the shipped verifier does not independently validate component semantics.**
Locations: `research/backtest_verify.py:35-67`, particularly component sums 60-63.
It checks cash/fee totals and sums saved attribution columns, but does not
recompute every component's formula/markout lookup or the intermediate equity/
funding path. Gross reconciliation alone cannot detect an incorrect markout:
adverse and drift compensate. This audit's separate recomputation passes on the
current files. Integrate such independent checks and a negative control that
perturbs markouts/components without changing net. Runtime cache provenance is
the existing S3-005 limitation, not a second newly proven corrupted-data finding.

### Executed checks and disposition

97 Python tests passed again. Fourteen recorded source hashes, fourteen post-run
input hashes and 45 original artifact hashes match. The replay engine matches
`a06100b` byte-for-byte. Two synthetic counterexamples and the raw-backed age
diagnostic are archived; the original report/ledgers/PnL were not overwritten.
The full three-day raw replay was not rerun and no corrected-result estimate is
claimed. No C++ change/build or live account/order action was performed.
Heuristic text scanning and manual review of ten execution/state/report files
found no task-redirecting instruction; arbitrary obfuscation, binary content and
all external page layers are outside that text check.

## Original Sprint 3 execution disposition — 2026-12-10

Protocol/engine frozen in `a06100b` before real PnL. Existing Bybit BTCUSDT data
for Jan09..11 were replayed at 5/10/15 ms per feed/entry/cancel/response component,
with inventory-only and OBI5-skew policies and five maker fees. No downloads or
forecast refits. All 90 daily/30 aggregate scenarios are retained, including losses.
97 Python tests passed; the complete synthetic replay repeats byte-for-byte;
independent 10 ms OBI states match fills/equity/cash/counters on all three real days.
PnL identities reconcile and daily positions flatten. C++ source and historical
latency measurements were unchanged, not rebuilt/rebenchmarked in this sprint.

| ID | Priority / disposition | Evidence and remaining gate |
| --- | --- | --- |
| S2-009 / R-001 | P1: modeled economics implemented; deployable edge OPEN | OBI improves versus baseline, but maker 2 bp loses at all delays (-42.481702/-32.743332/-27.623137 USDT). Zero-fee/rebate gains are conditional scenarios; historical entitlement/filters/funding, impact and independent periods remain unverified. |
| S2-004 / R-003 | P1: archival limitation ACCEPTED; empirical closure OPEN | Explicit 5/10/15 ms modeled availability and order lifecycle are implemented. They cannot reconstruct historical receive order or resolve 100 ms batching. Sprint 4 synchronized receive/decision/send/ack capture and clock uncertainty remain the gate; lead-lag is not traded in Sprint 3. |
| R-004 / S3-001 | P1: restrictive FIFO implemented; calibration OPEN | Seed 2x visible arrival depth; no cancellation advancement or trade-through fills; activation-time fills excluded. L2 has no individual FIFO and source batching hides arrival depth. Lower fill probability is not a proven PnL bound. Validate against live execution and alternative queue assumptions. |
| R-005 | Attribution implementation ADDRESSED | Per-fill signed exposure vintages, 1 s markouts and terminal drift telescope to gross cash. Fees and funding stress are separate; all scenarios reconcile. Future markouts are unavailable to strategy execution. Alternative attribution conventions can change components without changing net. |
| R-007 / S3-002 | P1: venue lifecycle partially modeled; production gate OPEN | Passive arrival checks, delayed cancels/fill acks and inventory bounds implemented. Request throttling, historical instrument filters, private-stream recovery and impact are absent. Retry after rejection can create bursts; counters are retained, not evidence of live feasibility. |
| S3-003 | P2: independent strategy evaluation OPEN | Previously inspected three-day prediction sample reused for strategy development; prior-day coefficients alone do not make this a new strategy holdout. Freeze strategy and evaluate new periods without selection. Descriptive minute Sharpe/Sortino are not calibrated population estimates. |
| S3-004 | P2: funding and risk measurement limits OPEN | 1 bp absolute-position funding stress is a scenario, not dated funding or a worst-case bound. Minute marks can miss drawdown; terminal sample is 100 ms before end. Fee-only net and complete fills are retained. |
| S3-005 | P3: cache provenance strengthened; hardening OPEN | Post-run fingerprints bind actual book markout caches, fresh microsecond-trade caches, raw manifest records and imported sources. Runtime book-cache authenticity remains the broader S2 cache-contract limitation; hashes alone do not prove upstream truth. |

Evidence: [Sprint 3 report](results/sprint3_original_0a08a21/report.md),
[verification](results/sprint3_original_0a08a21/verification.json), [execution contract](research/SPRINT3.md).
Historical sections below retain their audit-time scope and statuses; this table
supersedes earlier statements that execution accounting is wholly unimplemented.
S2 HAC calibration limits and engineering A-005..008 are not closed by this work.
No observed test result proves live readiness or a guaranteed conservative PnL.

## Historical Sprint 1 fix verification

New production headers: `feed_channel.hpp`, `snapshot_coverage.hpp` and
`recovering_book.hpp`. Raw L2Book remains a low-level reconstruction primitive;
only RecoveringBook::quotes/current authorize supported quote observations.
No change to the original SPSC memory-order contract or int64 level representation.

Fresh release, ASan/fatal-UBSan and TSan builds passed after final source changes:
61 cases / 1,279,873 assertions. Separate negative control forces recoverable-UBSan
environment settings and still observes a diagnostic plus process exit 1.
Independent read-only review found no additional blocking defect. Added regressions
cover crossed responses, reconnect/reset, final loss, silence, queued stale data,
bad clocks, bootstrap overflow, bounded retries, aged replay and decision depth.
The guarded concurrent pipeline transferred 100k events with owner-only book access.

New measurement record: [fix evidence](results/fixes_2026-12-08/README.md).
Three release runs include an eighth, guarded path workload. Historical audit and
Sprint 1 records remain unchanged. Current-thread C++ allocation interception also
covers 10k guarded event/quote cycles but does not close whole-process A-005.

Scope: every first-party C++ header, test translation unit, benchmark, CMake file,
architecture/state/brief/research document, and archived measurement record.
Vendored Catch2's three recorded checksums were verified; its implementation and
generated build trees were not independently audited in full. There is no network
adapter, matching engine, strategy, replay/fill model, or PnL implementation to
audit for execution bias. Existing R-series research risks remain applicable.

Evidence: [audit record](results/audit_2026-12-08/README.md), source probes, captured
outputs, verification manifest, and a separate release benchmark rerun. Source and
benchmark-binary hashes match the Sprint 1 archive. Historical results are retained.

## Methodological disposition update (2026-12-10)

Verification: 91 Python tests passed, including explicit Bartlett/day-gap covariance, weighted loss ratios, correlated-null coverage and exact two-leg fee thresholds. No C++ source changed.

No market archives downloaded and no forecasts refitted. Original locked losses
are reused by research/hac_review.py. Post-audit primary bandwidth 24 x 300s=2h,
Bartlett Newey-West, sensitivity 6/12/48 lags; actual-time pairs remain within
UTC days. Full/control OOS MSE, paired improvement and joint-delta relative-reduction
CIs/p-values are in results/sprint2/hac_metrics.csv (252 rows). Bonferroni 21 remains.
This amendment was specified after the original audit, not preregistered in 97771e9.

- **S2-006: implementation addressed; calibration evidence remains OPEN.** HAC
  explicitly corrects serial block covariance. OBI5/1s relative reduction 2.13948%,
  95% HAC CI [1.2084%,3.0706%], equal-MSE p 1.1049e-22, Bonferroni p 2.3203e-21.
  Normal asymptotic inference is conditional on fixed fitted forecasts, not three
  independent-day/regime certainty. The fixed 1000-run AR1 rho 0.8 diagnostic gives
  coverage 45.1% IID versus 91.6% HAC (nominal 95%): residual undercoverage is disclosed,
  not declared resolved. Longer independent periods/nonstationary calibration
  remain necessary. Original bootstrap tables preserved, not preferred correction.
- **S2-009: fee-screen/skew scope addressed; net economics DEFERRED to Sprint 3.**
  OBI5 is exclusively for market-making reservation-price/quote skew, never a
  taker-entry trigger. VIP0 approximately 4 bps maker-maker cycle; eligible zero
  maker 0 bps; G1 MM1/2/3 fee-only thresholds about -0.4/-0.7/-1 bps. Rebates offset
  fees, not all adverse selection/inventory/hedging costs. MSE improvement is
  never subtracted from fees. No fill/net-PnL viability claim is closed.
- **S2-004: ACCEPTED archival limitation, empirical closure DEFERRED.** Sprint 3
  prespecifies 5/10/15 ms availability/processing-delay sensitivity for OBI and
  leader information, with entry/cancel/ack/fill scenarios. It tests assumptions
  and cannot reconstruct actual historical receipt. Sprint 4 captures live receive,
  decision/send/ack timestamps and clock uncertainty on independent periods.
  Thus simulation is mitigation, receive-time evidence is the closure gate.
- **S2-010: current scenario comparison addressed; historical terms OPEN.** Dated
  2026-12-10 public sources and rates are frozen in fee_scenarios.json. VIP0 maker
  2 bps; G1 Pro 5/6 zero maker is conditional, not all Pro tiers; G1 MM rebates
  -0.2/-0.35/-0.5bps/fill. January 2024 filters/account entitlement/fee history are
  not retroactively certified. Required before historical execution claims.
- **S2-011: ACCEPTED measurement limitation.** Report retains actual asof source
  separation and quote ages; no future backfill. Exact receive-time markouts
  require Sprint 4. Existing P3 issues are not silently closed.

Fees and exact break-even formula with source links: results/sprint2/report.md.
HAC source, input SHA and simulation: hac_method.json. New unit tests check explicit
Bartlett covariance, day/gap exclusions, weighted means/ratios and correlated-null
coverage diagnostic. Historical report saved as report_before_methodology_2026-12-10.md.

## Sprint 2 research audit

Code and protocol were frozen in `97771e9` before real model outcomes. All 16 raw
archives (2,892,998,014 bytes), four processed Parquet inputs, protocol/quality/
source hashes and acquisition retry history were checked. Python suite: 86 passed.
Independent arithmetic review reconciled all 189 fold / 63 pooled / 21 robustness
rows against block sums, sample counts, MSE ratios and multiplicity flags. Three
real PNG plots were rendered and inspected. No real OOS tuning or refit followed
the single locked run. These checks are not external market/regime validation.

| ID | Finding | Status / evidence |
| --- | --- | --- |
| S2-001 | Generic immutable snapshot bounds made the Bybit native rolling-depth stream unusable after about 15 min in a schema-only prefix diagnostic. | Addressed before model results: separately named source-specific native-window mode, full snapshot/exact-depth/continuity checks, no trim/fill. Generic C++ policy unchanged. Contract assumption and diagnostic limitations recorded in research/coverage_policy_note.md. |
| S2-002 | Current-day-only trade inputs omitted prior-day delayed arrivals and the first one-second flow window. | Fixed before OOS: carry previous-day availability tail into causal flow features. |
| S2-003 | Trailing own-return controls could bridge a long source gap despite fresh endpoints. | Fixed before OOS: same-segment and gap-count checks, regression test. |
| S2-004 | Exchange timestamps cannot establish actual observer availability or synchronized cross-venue clocks. | Open evidence limit: strict event-time asof and declared delays tested; receipt-time capture required for physical causality. |
| S2-005 | Historical L2 cadence about 100 ms cannot resolve genuine 10-50 ms targets. | P2, disclosed and gated: computed diagnostics excluded from primary evidence. Pooled OOS OBI10ms labels are 97.8307% zero; approximately 99.999% applies to Jan09/10, not Jan11. See S2-015. |
| S2-006 | Millions of overlapping labels are not independent; persistent VPIN/dependence can exceed 300s blocks. | Conditional inference only: fixed 300s and 900s block bootstrap, Bonferroni 21, daily results; only 3 OOS days, no regime-robust significance claim. |
| S2-007 | Raw feature/model correlation can be mistaken for incremental contribution or profit. | Report separates raw feature IC, model IC, paired relative MSE reduction and controls. VPIN model IC is not attributed to VPIN; no fills/fees/PnL inferred. |
| S2-008 | Arbitrary old processed files or changed feature sources could contaminate reproduction. | Strict CLI verifies exact frozen dates, all 4 products/day, preparation sources, quality/protocol/Parquet hashes and anchor counts. |

Result: OBI5 improves paired OOS MSE at 100/250/500/1000 ms under both block scales.
At 1s, relative improvement is 2.13948%, raw IC 0.146907, adjusted p 0.010495 (the
bootstrap resolution floor). Primary assumed 50 ms lead-lag and VPIN-like 20 do not
show confirmed incremental value after controls/multiplicity. These statements
apply to this four-day archival experiment, not general profitability. Full
artifacts: [research report](results/sprint2/report.md),
[quality record](results/sprint2/data_quality.md), and `data/manifest.json`.

## Independent Sprint 2 audit — 2026-12-09

Audited commit: `6e1d14c`. All seven research Python modules and five test modules
were reviewed; source/tests are unchanged from pre-result commit `97771e9`.
Report, protocol, state/architecture, processed inputs and statistical artifacts
were checked. [Reproducible evidence](results/sprint2_audit_2026-12-09/README.md)
is separate from the unchanged original locked results.

Research priorities: **P1** blocks an executable-edge or observer-causality claim;
**P2** limits inferential/measurement validity; **P3** is reporting or future
reproduction hardening. At that audit, eight topics remained open: two P1, three P2, three P3. The 2026-12-10 disposition above supersedes workflow status, without declaring future empirical work complete.
S2-015 is a separate P3 documentation correction completed in this audit.
No current in-contract lookahead or split defect was demonstrated.

### 1. One-second target, OBI5 and as-of alignment

Verified: `prepare.py:41-55,173-198,208-227` uses backward lookup. Features query
`t-1ms`, hence publication timestamps strictly precede t; target endpoints query
`<=t` and `<=t+1000ms`. No first-quote-after-horizon backfill occurs. Equal-time
records are excluded from features and included in label endpoints deliberately.
OBI5 uses five best levels, inverse-rank weights, and the complete atomic book
(`orderbook.py:181-194,265-294`). Inclusive `mid` is not a fixed model input
(`evaluate.py:43-61`). Gap/segment/freshness masks prevent carrying labels across
invalid reconstruction periods.

Independent `pandas.merge_asof`, without `build_day()`, checked all 6,839,997
processed anchors: **zero OBI5 and zero y_1000 mismatches**, including NaNs,
at tolerance 1e-12. This validates alignment against cached reconstructed books,
not an independently captured feed.

**S2-004 — P1 / OPEN: observer availability is unproven for OBI5 as well as lead-lag.**
Locations: `research/prepare.py:173-185,204-207`; `research/orderbook.py:290-294`.
Bybit ts is publication time, not local receipt. One millisecond excludes ties
but is not a measured network/decoding delay. A past exchange timestamp can still
describe information unavailable at the decision time. Computational chronology
under the declared model passes; executable no-lookahead remains unproven.
Close with receipt-time capture and predefined processing/decision delays on
independent data, explicitly including target-venue OBI. Do not select a delay
using the already observed OOS outcomes.

**S2-011 — P2 / OPEN measurement limit: nominal 1s is a recorded-asof return.**
Locations: `research/prepare.py:208-227`; `research/README.md`, target definition.
For exactly 5,183,361 control-valid, day-purged OBI OOS rows, the interval between
selected source publications is min 599ms, p01 996ms, median 1000ms, p99 1004ms,
max 1201ms. Starting/ending quote-age medians are 53ms; maxima are 278/478ms.
This agrees with the declared target, not an off-by-one bug or proof of the
matching-engine mid at exact t. Retain the definition and age distributions;
validate actual decision/markout timing with captured feeds. Future backfill is
not an acceptable repair because it changes the estimand.

### 2. Significance, tick size and fees

Verified: control/full MSE is 2.916540524624197/2.854141794888010 bp^2;
relative reduction is 0.021394775491497. All 63 pooled and 189 fold point metrics
reconcile with original block sums to numerical precision. Both original
300s/900s bootstrap outputs reproduce with their original seeds. Same-row
controls, train-only scaling, weighted pooling and factor-21 Bonferroni arithmetic
are correct. The 300s CI [1.72675%,2.68523%] and adjusted p=0.01049475 remain
outputs of the declared conditional procedure; p is at its 2000-draw resolution
floor, not a precisely estimated external significance level.

**S2-006 — P2 / OPEN: empirical block dependence leaves CI/p calibration unresolved.**
Locations: `research/evaluate.py:253-299`, especially independent draws at 278-290;
`tests_python/test_evaluate.py:93-109`; `results/sprint2/loss_blocks.csv`.
Consecutive mean paired-loss improvements for OBI5/1s have these lag-1 correlations:

| OOS UTC day | 300s blocks | 900s blocks |
| --- | ---: | ---: |
| 2024-01-09 | 0.500446 | 0.546678 |
| 2024-01-10 | 0.739286 | 0.829422 |
| 2024-01-11 | 0.669784 | 0.778953 |

The 900s sensitivity does not eliminate observed serial dependence. Independent
block resampling may understate uncertainty or mishandle intraday nonstationarity;
agreement at two scales does not establish nominal coverage. Only three OOS days
exist. Tests cover deterministic positive/zero effects, not type-I error/coverage
under autocorrelated losses. Bonferroni cannot correct miscalibrated input p-values.
Close with coverage/dependence simulations, prespecified HAC or time-preserving
bootstrap diagnostics and longer independent periods. Preserve the locked result
as descriptive evidence: this does not demonstrate that the point estimate or
positive daily signs disappear.

**S2-009 — P1 / OPEN: forecast-error reduction has not established net economic value.**
Locations: `research/evaluate.py:346-370`; `research/orderbook.py:291-294`;
`results/sprint2/summary.json`. No execution/fee model exists in the research code.

| Quantity | Independently checked value |
| --- | ---: |
| Control -> full RMSE | 1.707788 -> 1.689421 bp |
| Absolute / relative RMSE decrease | 0.018368 bp / 1.07552% |
| Median OOS mid | 46,435.95 USDT |
| 0.1 USDT reference tick at that price | 0.021535 bp |
| RMSE decrease converted at median price | 0.085292 USDT = 0.852919 reference ticks |
| Absolute full-model prediction, median / p99 | 0.240293 / 0.374576 bp |
| Maximum absolute full-model prediction | 3.091450 bp |

RMSE decrease is not an expected return and must not be subtracted from fees.
Sub-tick error reduction can still be statistically useful: expected values are
continuous and mid can move on a half-tick lattice. The 2.14% number is not
2.14bp alpha or executable profit.

For scale, [Bybit's published base VIP0 perpetual fees](https://www.bybit.com/en/help-center/article/Trading-Fee-Structure),
checked 2026-12-09, are maker 0.0200%=2bp and taker 0.0550%=5.5bp per fill.
Illustrative two-leg fees are 4/7.5/11bp for maker-maker/maker-taker/taker-taker
before spread/slippage/funding. No full-model prediction in this OOS sample
exceeds even the 4bp reference cycle fee. This is a scale comparison, not PnL or
a rejection of every passive quoting use: spread capture, fill-conditioned adverse
selection, queues, VIP/rebates, inventory and exit policy are absent. Close with
historically applicable costs and conservative quote/fill/latency/turnover
accounting on new OOS periods.

**S2-010 — P2 / OPEN: historical instrument filters and actual fee terms are not frozen.**
Locations: `research/orderbook.py:33-34,43-66`; `research/protocol.json`;
`data/manifest.json`; `results/sprint2/protocol.json`.
Fixed scales 10/1000 validate decimal precision, not a dated exchange tick/lot/
minimum-notional contract. The current public
[BTCUSDT instrument response](https://api.bybit.com/v5/market/instruments-info?category=linear&symbol=BTCUSDT)
reports tickSize=0.10; it does not certify January 2024 filter history. Historical
maker/taker fees and an account/market-maker fee tier are not archived. Current
base fees may differ by region/account/promotions and must not be treated as
historical execution assumptions. Close with dated filters and fee/rebate terms,
then validate tick/lot/order constraints separately from exact decimal parsing.
Current predictive arithmetic is unaffected.

**S2-012 — P3 / OPEN: report/plots call a relative MSE ratio incremental R2.**
Locations: `research/evaluate.py:362,538,553,628`; `results/sprint2/report.md`.
The metric is `1-MSE(full)/MSE(controls)`, not the additive difference between
two total R2 scores with a common target-variance denominator. State/brief already
explain this, but the standalone report/plots lack the formula near the label.
Name it relative MSE reduction vs controls or define it explicitly. Historical
outputs remain immutable here; no arithmetic error was found.

**S2-015 — P3 / CLOSED documentation correction: 10ms zero fraction was misaggregated.**
Original locations: `PROJECT_STATE.md`, `RESEARCH_BRIEF.md` interpretation;
S2-005 summary. Pooled OOS OBI10ms zero fraction is 97.830699%, not approximately
99.999%. Jan11 is 93.493892%; approximately 99.999% applies to Jan09/Jan10.
Corrected the state/brief/audit summaries while preserving original metric files.
The 1s result and exclusion of subcadence cells from actionable evidence are unchanged.

### 3. Walk-forward folds and UTC boundaries

Verified: `evaluate.py:146-154,221-224,373-385,419-475` selects earlier days only,
purges `t >= test_midnight-1000ms`, and also purges each OOS day's final second.
Actual OBI5/1s boundaries are:

| OOS UTC day | Train N | OOS N | Last train label endpoint | First OOS anchor |
| --- | ---: | ---: | --- | --- |
| 2024-01-09 | 1,655,905 | 1,727,710 | Jan08 23:59:59.950 | Jan09 00:00:01.200 |
| 2024-01-10 | 3,383,635 | 1,727,956 | Jan09 23:59:59.950 | Jan10 00:00:01.200 |
| 2024-01-11 | 5,111,611 | 1,727,695 | Jan10 23:59:59.950 | Jan11 00:00:01.200 |

Every last train anchor is 23:59:58.950, leaving its nominal label endpoint 50ms
before the next UTC day. Each retained OOS day's last label also ends at
23:59:59.950. Cached books contain observations just after the next midnight,
but backward asof and these masks prevent crossing the train/OOS split.
An earlier fold's OOS day becoming a later fold's train is valid expanding
walk-forward behavior; it is not a separately untouched final holdout.

All three primary models' 1s train counts, means, scales, coefficients and
intercepts were independently recomputed on real prior-day rows (nine fits)
and matched the archive within 1e-12, with observed differences zero. Excluded
first-hour calibration, completed VPIN buckets and delayed prior-day trade tails
are past information (`prepare.py:250-304`). No boundary/scaler fix is warranted.

### Other Python reproduction findings

**S2-013 — P3 / OPEN: trade/leader caches lack parser-source/output hash binding.**
Locations: `research/prepare.py:70-78,128-134,261-263`.
Signatures contain raw SHA and manually maintained `reader_version=1`. A parser
edit without a version bump can reuse an old NPZ while quality records new source.
Current frozen inputs match their recorded hashes; no current contamination was
demonstrated. Bind caches to reader source/semantic version and cached-output
hash; test invalidation after a reader edit.

**S2-014 — P3 / OPEN: some protocol configuration is effectively a literal.**
Locations: `research/prepare.py:206,253-255`; `research/evaluate.py:180-190`.
Leader lookback uses literal 100 rather than `leader_return_window_ms`; divisor
60 assumes one calibration hour. Frozen values are exactly 100ms/one hour, so
current results are correct. A changed leader-window field is not checked by
`validate_inputs` and could be recorded without changing the feature. Implement
configuration consistently or reject unsupported values. Do not change these
parameters within the already observed OOS study.

Executed: 86 Python tests passed; all seven source hashes, four Parquet hashes
and fourteen original artifact hashes matched; asof, boundary, training-fit and
arithmetic probes passed. No full raw replay/CRC rerun, receipt-time capture,
historical fee reconstruction or execution backtest was performed. Heuristic/
manual inspection of 18 research/test/report/state text files found no redirecting
instruction; this is not proof about arbitrary obfuscation or external content.
C++ source/tests/latency were not changed or rerun for this Python audit.

## Order book recovery

### A-001 — P1: recovery has no coordinator, epoch, or snapshot freshness gate

**Status: CLOSED for normalized guarded integration.** RecoveringBook schedules
unique request tokens with feed stamp, request time and same-domain sequence
floor. Bounded bootstrap/replay, response/bridge deadlines, retry budget and
fail-closed exhaustion are implemented. Obsolete responses are ignored; a lower
same-domain snapshot cannot roll back quotes. Only explicit sequence-domain reset
permits lower IDs. A snapshot never authorizes quotes without a fresh advancing
diff. Real REST I/O must service the request interface; no HTTP client is claimed.

Location: `include/specialbot/l2_book.hpp:71-88,95-107`;
`include/specialbot/types.hpp:31-36`; `ARCHITECTURE.md`, sequencing boundary.

`load_snapshot()` unconditionally installs any structurally valid snapshot and
sets `synchronized_ = true`. The probe advances to sequence 101, then installs
snapshot 90: sequence becomes 90 and old quotes are readable again. This is
permitted by the low-level contract; it demonstrates why a late REST response
must not be treated as completed recovery. Events also carry no session/recovery
generation. Automatic REST fetch/retry and buffered bootstrap are absent.

Required: an owner-driven recovery state machine, bounded bootstrap/replay,
generation-tagged snapshots/events, rejection of obsolete recovery responses,
and a quote gate until coverage and sequence bridging are verified. Preserve
explicit support for genuine session resets rather than simply banning every
lower snapshot ID. Verify crossed REST responses, reconnects, and buffer overflow.
Related: E-002, R-002.

### A-002 — P1: terminal transport loss and feed silence do not invalidate quotes

**Status: CLOSED for normalized guarded integration.** FeedChannel publishes a
coherent generation/session/connection health word independently of ring space.
Full enqueue failure and disconnect invalidate at the next owner gate observation,
including when no later event arrives. Quotes re-pump and recheck health, local
clock monotonicity and advancing-event receive age; stale IDs do not refresh it.
Network code never mutates the book. GuardedQuotes is a stamp/sequence token for
future gateway revalidation, not a way to freeze concurrent transport or cancel
already resting orders. An idle engine must poll/check before making decisions.

Location: `include/specialbot/spsc_ring.hpp:53-62`;
`include/specialbot/l2_book.hpp:41-46,95-107`;
`include/specialbot/types.hpp:34`; `tests/pipeline_tests.cpp:23,29`.

A full ring correctly returns false, but nothing propagates that failure to the
book owner. Probe: enqueue 91, fail to enqueue 92, consume 91, stop the source.
The book remains synchronized with stale data; there is no later packet to reveal
a sequence gap. The integration test retries until success and cannot exercise
this failure. `receive_time_ns` is carried but not validated; a zero timestamp is
accepted. Continuous sequence IDs alone say nothing about feed freshness.

Required: an out-of-band loss/session generation observable even while the ring
is full, consumer-owned invalidation, and a monotonic-clock freshness/watchdog
policy before quotes are allowed. Do not have the network thread mutate the book.
Test a final dropped event, disconnect without another delta, consumer backlog,
and overflow during recovery. This is missing integration, not silent overwrite
inside SPSC. Related: E-002.

### A-003 — P1: snapshot coverage is an unenforced caller obligation

**Status: CLOSED for the selected finite-prefix decision-domain policy.**
SnapshotCoverage derives immutable bid-floor/ask-ceiling bounds from validated
best-first snapshots, with explicit complete/prefix side metadata. RecoveringBook
enforces coverage for configured decision depth before every authorization and
requests recovery upon exhaustion. Later deeper deltas never widen coverage.
Tests include an unchanged unknown level outranking a newly known deeper level.
The normalized adapter must still truthfully certify contiguous venue prefixes;
the core cannot infer hidden exchange data or validate a falsely labeled snapshot.

Location: `include/specialbot/l2_book.hpp:69-75,168-185`;
`ARCHITECTURE.md`, snapshot coverage boundary.

Oversized input is safely rejected. However, the snapshot API carries no known
price-domain boundary or coverage state. An incomplete snapshot plus removal of
known best levels can expose a worse known quote while an unchanged unknown level
exists between them. Structural validity and continuous IDs cannot detect this.
The documented caller guarantee has no implemented adapter to enforce it.

Required: choose a venue-specific bounded-domain/coverage policy; track unknown
depth and stop quoting before it can affect the decision domain. Test exhaustion
of known depth and unchanged levels beyond the snapshot. Do not silently truncate
a large snapshot or split an oversized atomic event. Binance explicitly warns
that unchanged depth outside the initial snapshot is unknown ([official spec](https://raw.githubusercontent.com/binance/binance-spot-api-docs/master/web-socket-streams.md#how-to-manage-a-local-order-book-correctly)).
Related: E-003, R-002.

## Allocation verification

### A-005 — P2: allocation test is not a whole-pipeline heap detector

Location: `tests/allocation_tests.cpp:10-22,76-106`;
`include/specialbot/spsc_ring.hpp:26-31,42,59,72`.

The probe observes C++ allocation operators only in the calling thread. Direct
`malloc/calloc/realloc`, library C allocation, and worker-thread allocations escape
it. The test exercises a small two-level book with two replacements; it does not
measure the concurrent pipeline's allocation behavior. This is already disclosed,
and source review found no allocating supported core operation. It is an evidence
gap, not a discovered heap allocation. A nothrow generic payload constructor also
does not guarantee allocation-free queue construction; `DepthEvent` is safe here.

Required: supplement with a validated platform allocator interposer/profiler in
both engine threads, positive controls for C/C++/aligned/worker allocation, and
normal, insertion/deletion, capacity, gap, and recovery paths. Keep construction
and hot-path claims distinct. Related: E-011.

## SPSC ordering and cache layout

### A-006 — P2: aligned cursor/storage starts do not isolate adjacent payload slots

Location: `include/specialbot/spsc_ring.hpp:37-39,59,72,80-82`;
`tests/spsc_tests.cpp:12-19,64-66`; `benchmarks/latency_bench.cpp:216-269`.

Actual Apple M3 readback: 128-byte cache lines. Probe: cursor offsets 0/128,
slot-array offset 256, `DepthEvent<8>` stride 224. Slots 0/1 span relative cache
lines 2-3/3-5, so producer writes and consumer reads of distinct adjacent slots
can contend on the same line. Three of four successive slot boundaries are
unaligned. Default `DepthEvent<64>` also has a non-cache-line-multiple stride.
This is possible false sharing, not a data race or measured latency regression.

The 128-byte stress payload avoids this layout; the same-thread empty-queue pair
and cross-thread capacity-one handshake do not measure simultaneous adjacent-slot
traffic, burst backlog, or saturation tails. Required: sustained/bursty workloads
at multiple occupancies with the actual 224/1568-byte payloads, queueing delay,
full/retry counts, throughput, and concurrent book processing. Compare padding
or batching with the current layout before choosing a larger memory footprint.
Related: E-007, E-014.

Ordering verdict: producer release at line 61 synchronizes with consumer acquire
at 68; consumer release at 74 synchronizes with producer acquire at 55. The two
directions cover publication and safe reuse. Own-cursor relaxed loads are valid
under single ownership. No need for seq_cst was found. An audit-only seeded test
filled/drained capacity 4 from `UINT64_MAX-1` across counter wrap, preserving FIFO,
full and empty behavior. This supplements E-013 without executing 2^64 events.
The reasoning matches [C++20 release/acquire semantics](https://timsong-cpp.github.io/cppwp/n4861/atomics.order).

## Latency measurement

### A-007 — P2: measured tails cover a narrower workload than the default core

Location: `benchmarks/latency_bench.cpp:23,97-125,197-214`;
`include/specialbot/types.hpp:30`; `include/specialbot/l2_book.hpp:109-125`;
`tests/l2_book_tests.cpp:287-325`.

Measurements use 128 live levels/side and at most eight updates. Defaults support
256 levels/side and 64 updates. Duplicate detection alone grows from 28 pairwise
comparisons at eight unique updates to 2016 at 64; bank copying scales with live
depth. No full-depth/max-batch, multi-level movement, recovery, or malformed-event
timings are present. The randomized oracle uses at most 16 levels/side and six
updates; focused tests cover failures but the oracle does not explore those states.

Required: depth/batch/payload workload matrix, full-capacity and mixed insertion/
deletion cases, separate error/recovery timings, and randomized invalid/recovery
sequences. Use captured input distributions when an adapter exists. Existing
measurements remain valid for their named workloads; they are not default-capacity
or deployment tail guarantees. Related: E-012, E-014.

### A-008 — P3: individual latency samples and time order are not archived

Location: `benchmarks/latency_bench.cpp:65-79`;
`results/sprint1/README.md:3-5`.

Only percentile/min/max/checksum summaries survive; the duration vector is sorted
and discarded. An independent reviewer cannot recompute percentiles, inspect
quantization frequencies, or locate bursts in observation order. Three runs do
not establish repeatability under controlled scheduling or thermal conditions.

Required: save unsorted samples or a justified histogram plus ordered outlier
records after timing, run IDs and hashes; report cross-run variation. Retain the
timer baseline and distinguish sampling uncertainty from clock resolution.
Nearest-rank arithmetic is correct; no fabricated percentile was demonstrated.

### A-009 — P3: standalone round-trip benchmark can wait indefinitely

**Status: MITIGATED / direct binary remains OPEN.** The supported measurement
runner `scripts/run_benchmarks.py` uses a 30-second external per-process timeout,
archives outputs and nonzero/timeout status, and refuses to overwrite old evidence.
Direct invocation of latency_bench still has unbounded sender loops; use the
runner for unattended runs. No untimed in-process watchdog was added.

Location: `benchmarks/latency_bench.cpp:242-258`; `CMakeLists.txt:42-46`.

The sender's push/pop loops have no deadline. The exception join guard cannot
handle lack of progress inside those loops. CTest's 120-second limit applies only
to unit tests, not the standalone benchmark. A regression or stalled worker can
prevent an unattended run from producing a failure report.

Required: an external run timeout or untimed watchdog, preserving timed-path
integrity; archive nonzero/timeout outcomes. This audit used a 30-second external
timeout and observed normal completion. No existing deadlock was demonstrated.

Verified timing properties: supported GCC/Clang memory-clobber escapes materialize
state before the ending clock read; validation/sorting/allocation stay outside
the measured operation; timer overhead is included; quantiles use nearest rank.
The observed 41 ns positive clock step makes a local-pair median of zero
unresolved, not zero work. RTT remains a two-queue handshake, not one-way or
tick-to-trade latency. Unpinned threads and uncontrolled DVFS/background load
remain disclosed limitations. No performance guarantee follows from these checks.

## Build and verification gate

### A-004 — P2: recoverable UBSan diagnostics can leave CTest green

**Status: CLOSED.** Project ASan/UBSan builds use `-fno-sanitize-recover=all`.
A separate intentionally overflowing executable runs only under a CTest wrapper
that requires nonzero exit AND the signed-overflow diagnostic. It passes even
when environment asks UBSan to recover; a recoverable control binary was separately
rejected by the wrapper. No intentional UB is part of the production passing suite.

Location: `CMakeLists.txt:25-27,42-43`.

`-fsanitize=address,undefined` is enabled without `-fno-sanitize-recover` or a
CTest `UBSAN_OPTIONS=halt_on_error=1` environment. A separate negative-control
program using equivalent flags prints signed-integer-overflow diagnostics while
CTest reports 100% passed and exits 0. With `halt_on_error=1`, that same binary
aborts (subprocess return -6 on this host). This reproduces the gate defect, not
UB in Special Bot. [Clang documents recoverable UBSan behavior](https://clang.llvm.org/docs/UndefinedBehaviorSanitizer.html#usage).

Required: make UBSan fatal in compile flags or test environment and verify the
negative control is rejected. The actual project suite passed again with fatal
UBSan enabled via environment, without reports. Archived original complete logs
also contain no report, so prior no-report observations are not invalidated.

## Verification executed during this audit

| Check | Result |
| --- | --- |
| Existing release build and suite, seed 388 | Passed; 26 cases / 1,279,461 assertions |
| Existing ASan/UBSan build, `UBSAN_OPTIONS=halt_on_error=1`, seed 388 | Passed; same cases/assertions; no report |
| Existing TSan build and suite, seed 388 | Passed; same cases/assertions; no report |
| Source / benchmark binary / vendored fingerprints | All nine source hashes, benchmark binary and three vendor hashes matched |
| Layout and seeded counter-rollover probe | Passed; layout/sharing and FIFO across wrap recorded |
| Recovery/loss probe | Reproduced rollback, terminal loss, and unvalidated timestamp boundaries |
| UBSan negative control | Diagnostic with successful default CTest; fatal environment rejected it |
| Separate unsanitized release benchmark, `--samples 200000` | All seven workloads completed; checksums matched Sprint 1 |

The new run recorded L2 one/eight-update p50 84/208 ns, p99.9 250/292 ns;
cross-thread RTT p99.9 709 ns (historical three-run range 292-541 ns). That
variation is not attributed to a source regression: the binary is identical and
host scheduling/background load are uncontrolled. Raw output is retained beside
the probes; historical canonical results are unchanged.

Injection precheck: 16 first-party text files scanned plus manual content review;
no task-redirecting instruction found. This is a heuristic text-layer check, not
a proof about arbitrary obfuscation, binary content or linked external material.

## Historical research risks

| ID | Finding | Status / required evidence |
| --- | --- | --- |
| R-001 | Combined strategy has no demonstrated net edge. | Open: chronological out-of-sample replay with fees and execution sensitivity. |
| R-002 | Live venue integration remains unselected/unimplemented. | Historical research selected Bybit/Binance BTCUSDT Jan08..11 with explicit timestamp/coverage contracts; synchronized live receipt-time and runtime adapter integration remain open. |
| R-003 | Apparent lead-lag can arise from feed delays or clock differences. | Open: causal receive-time evaluation and latency sensitivity. |
| R-004 | L2 depth cannot reveal exact individual FIFO position. | Open: conservative fill model, documented uncertainty, alternative assumptions. |
| R-005 | Adverse selection markouts can overlap inventory drift accounting. | Addressed in Sprint 3: signed fill-vintage convention reconciles to flat cash for every scenario; see current disposition above. |
| R-006 | OBI and lead-lag may carry redundant information or fit noise. | Open: ablations, walk-forward fitting, stability and turnover checks. |
| R-007 | Theoretical quote formulas omit important venue mechanics. | Open: account for tick size, queue, latency, limits, and cancellation races. |

## Sprint 1 engineering review

| ID | Finding / risk | Status / evidence |
| --- | --- | --- |
| E-001 | In-place partial batch updates could expose invalid state. | Addressed: inactive bank, validation after whole event, commit sequence only on success; capacity/crossing tests. |
| E-002 | Sequence gap or overflow must not leave tradable stale quotes. | Core addressed: fail closed; views empty until valid snapshot. Live loss propagation and REST recovery are open next-sprint work. |
| E-003 | Fixed capacity can silently corrupt depth if top-N truncation is treated as complete. | Addressed in core: reject oversize, never truncate. Open adapter obligation: certify coverage and stop before unknown depth matters. |
| E-004 | Applying insertions before deletions could falsely overflow a full book. | Addressed: validate unique keys, process all deletions first; full-capacity transaction test. |
| E-005 | Checking spread after each individual replacement rejects valid atomic events. | Addressed: final-bank spread validation; regression test. |
| E-006 | Relaxed-only queue publication/reuse causes payload races on weak memory. | Addressed: release/acquire in both directions, lock-free static assert; 1M payload stress and TSan suite passed. Source review found no blocking race. |
| E-007 | Cache-line separation must match the measured architecture. | Addressed baseline: cursors and slots aligned 128 bytes; M3 reports 128. Other targets require benchmarking/layout review. |
| E-008 | Timed code may be optimized out or overhead may dominate. | Addressed methodology: compiler memory barriers, checksums, baseline and positive clock-step metadata. Local pair median remains unresolvable (<41 ns), not 0 ns work. |
| E-009 | Chosen Apple libc++ does not implement `std::jthread`/`stop_token`. | Fixed before release: benchmark uses `std::thread`, atomic stop and exception-safe join guard. Strict build passed. |
| E-010 | `initializer_list` was included transitively. | Fixed after independent review: direct include; release, ASan/UBSan and TSan rebuilt and passed. |
| E-011 | Allocation interception is narrower than all possible heap activity. | Documented: all C++ new forms in current thread covered, direct malloc/realloc/other threads not covered. No allocating core operation found by source inspection. |
| E-012 | Sorted-array transactional copies are O(depth), not constant-time. | Accepted baseline tradeoff: included in measurements at 128/side; dense bands, occupancy index or prevalidated in-place transactions require later comparison. |
| E-013 | Mask wrap tests do not exercise 2^64 operations. | Documented: physical slot wraps tested; unsigned rollover supported by invariant/proof, not a full-counter runtime test. |
| E-014 | Synthetic warm-cache measurements can understate deployment tails. | Open external validation: no affinity/DVFS control or live dataset; all repetitions, min/max and environment archived. |

## Executed verification

Release, AddressSanitizer+UndefinedBehaviorSanitizer and ThreadSanitizer suites
passed after the final source change. 26 cases / 1,279,461 assertions in the direct
release run (seed 388). The third-party Catch2 runner is not sanitizer-instrumented;
project test translation units, headers and runtime accesses are instrumented.
No claim of exhaustive formal verification or market viability follows.
