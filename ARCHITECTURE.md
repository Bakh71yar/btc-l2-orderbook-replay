# Architecture

Updated: 2026-12-10. The Sprint 1 core is preserved and now integrated with an
owner-driven recovery and quote-authorization layer. Session/generation handling,
terminal loss, freshness and finite snapshot coverage are enforced by this layer.
Sprint 2 supplies historical prediction research; Sprint 3 adds an offline Python
OBI5 maker execution simulator. Live HTTP/WebSocket I/O, production C++ quoting
and demonstrated deployable profitability remain future work. `AUDIT_LOG.md`
records current finding status and verification evidence.

Alignment isolates cursors, not all adjacent payload slots. Loaded/default-capacity
latency and whole-pipeline allocator coverage remain validation limits. Historical
audit evidence stays in `results/audit_2026-12-08/`; current results are identified
in `PROJECT_STATE.md`.

## Repository

```text
include/specialbot/
  types.hpp          Integer levels and bounded complete depth events
  l2_book.hpp        Transactional, fixed-capacity market-by-price book
  spsc_ring.hpp      Single-producer/single-consumer event transport
  feed_channel.hpp   Stamped events and coherent out-of-band transport health
  snapshot_coverage.hpp Immutable prefix bounds and decision-depth checks
  recovering_book.hpp Consumer-owned recovery, freshness and quote gate
tests/
  l2_book_tests.cpp  Invariants, failure/recovery, differential reference
  spsc_tests.cpp     Capacity, FIFO, publication and reclamation
  pipeline_tests.cpp Two-thread normalized-event -> book integration
  allocation_tests.cpp C++ allocation interception and self-test
  feed_channel_tests.cpp Loss, disconnect, generations and publication tests
  snapshot_coverage_tests.cpp Prefix exhaustion and known-domain tests
  recovering_book_tests.cpp Snapshot epochs, retry, bootstrap and quote-gate tests
  recovery_adversarial_tests.cpp Boundary, clock and recovery regression tests
  ubsan_negative_control.cpp Separate intentionally failing sanitizer control
benchmarks/
  latency_bench.cpp  Seven core workloads plus guarded feed pipeline, CSV
scripts/run_benchmarks.py External timeout, immutable per-run evidence archive
cmake/CheckUbsanGate.cmake Verifies fatal sanitizer behavior in a subprocess
third_party/catch2/  Pinned Catch2 3.8.1 source, license and checksums
docs/RESEARCH.md     Verified sources, alternatives and evidence limits
results/sprint1/     Raw repetitions, environment and validation logs
CMakeLists.txt       Strict C++20 build and separate sanitizer modes
.github/workflows/ci.yml C++ Release/sanitizer and locked Python test jobs
```

Future production modules will separate feed adapters, causal features, quoting, risk,
gateway, deterministic replay, execution assumptions, and accounting. They are
not implemented directories or claimed capabilities in Sprint 1.

Offline research modules added subsequently:

```text
research/backtest.py          Integer event replay, local/venue OMS state, FIFO and cash
research/sprint3_protocol.json Frozen strategy/execution/fee assumptions before PnL
research/backtest_report.py   Aggregate fee repricing, risk metrics, comparison and plots
research/backtest_verify.py   Independent saved-ledger reconciliation and fingerprints
research/SPRINT3.md           Execution, ordering and attribution contract
tests_python/test_backtest.py FIFO/races/post-only/flatten/determinism regressions
results/sprint3/              Fills, minute equity, daily/aggregate attribution and evidence
```

The future strategy produces quoting intent; OMS owns order lifecycle; risk checks
orders before the gateway. Multiple venue/network producers require one SPSC per
producer and deterministic receive-order merging. Logging/journaling stay off
the engine hot path. These public-engine patterns are documented with sources in
`docs/RESEARCH.md`; no external engine code was copied into this implementation.

## Ownership and data flow

```mermaid
flowchart LR
  A[Future venue I/O / producer] --> B[FeedChannel: stamped complete events]
  B --> C[Bounded SPSC]
  B --> H[Atomic health: session / generation / connection]
  C --> D[RecoveringBook: sole consumer and book owner]
  H --> D
  D --> E[L2 sequence and transactional application]
  E --> F[Fresh bridge / coverage / age / backlog gate]
  F --> G[Stamped GuardedQuotes]
  G --> J[Future strategy and gateway: current recheck]
  D --> K[Tokenized snapshot request]
  K --> A
  A --> L[Snapshot response with unchanged token]
  L --> D
```

Tests supply normalized synthetic events through these channels and owners.
No live network adapter, REST client, strategy or gateway exists yet. The future
I/O source services `snapshot_request()` and returns the exact token with its
response; the coordinator never performs HTTP itself. Only the consumer owns
the book. Raw `L2Book` accessors remain useful for reconstruction/tests, but only
`RecoveringBook::quotes()` authorizes a decision. Its private book cannot be
mutated by the producer. Accessors are not thread safe and no reader may retain
a raw-book `span` across mutation. Bank commit is a single-owner logical
transaction, not concurrent atomic publication.

One producer alone calls `try_push`; one consumer alone calls `try_pop`. Queue
construction/destruction require external synchronization. There is no reset,
multi-producer support, blocking, or silent overwrite. A full queue returns false.
`FeedChannel` wraps this ring. Failed `try_publish` increments its out-of-band
generation before returning, so the final lost packet is observable without a
later delta. `disconnect()` changes the coherent health stamp as well. The
consumer observes health before/after pumping and before returning quotes;
old-generation queued events are discarded. The network owner never invalidates
or reads the book directly. No producer should retry indefinitely while wire
buffers overrun. Legacy raw-SPSC tests use backpressure only because their
synthetic source can pause safely.

## Integer representation and event contract

`Price` and `Quantity` are `int64_t`, denominated in instrument ticks and lots.
`Sequence` is `uint64_t`. The book compares prices and replaces quantities; it
does not multiply prices or use floating-point arithmetic. Positive prices and
nonnegative delta quantities are required; snapshot quantities must be positive.
Zero delta quantity deletes, including an absent level without error. Negative
prices are deliberately unsupported; adapt the contract before using an
instrument that permits them. Decimal parsing and scale/overflow validation
belong at a future feed boundary and must not round binary floating-point prices.

`DepthEvent<MaxUpdates>` stores an inclusive sequence range, receive timestamp,
count, and inline `std::array<LevelUpdate, MaxUpdates>`. Default capacity is 64
replacements; the benchmark uses 8 (224 bytes on this host). Counts above capacity
and repeated `(side, price)` keys are invalid. An adapter must reject oversized
events rather than truncate or split a decision boundary. The raw L2 container
does not interpret receive time. `RecoveringBook` validates it using the same
positive local monotonic clock as caller-supplied `now_ns`: receive time cannot be
zero, in the future, decreasing or older than `max_age_ns`. Equal times and age
exactly equal to the maximum are accepted. Exchange timestamps do not satisfy
this local-clock contract.

## L2 layout, transaction, and failure policy

Each side is a sorted `std::array<Level, MaxLevels>` with a live count: bids
descending, asks ascending. Both banks are inline; the book is at least 64-byte
aligned. Default capacity is 256 levels per side, a template parameter rather
than a venue limit. Each level is 16 bytes on the measured host. Two banks hold
four arrays, their counts, and sequence/state metadata.

For every accepted batch:

1. Validate sequence, count, field domains and duplicate keys.
2. Copy occupied levels into the inactive bank.
3. Apply deletions, then positive replacements/inserts. A full book can replace
   levels within one batch regardless of wire order.
4. Check `best_bid < best_ask` when both sides exist, after the entire batch.
5. Switch active bank and set the last sequence only on success.

No partial batch becomes a synchronized book. On a gap, invalid input, capacity
failure, or final crossed/locked book, preserve the committed sequence and disable
accessors. `bids()/asks()` return empty spans; best quotes return `nullopt`.
Raw recovery requires a valid `load_snapshot`. Empty/one-sided synchronized books
are representable. `RecoveringBook` requires both sides and the configured covered
decision depth; raw `synchronized()` is deliberately insufficient authorization.

Lookup is `O(log N)`, insertion/deletion `O(N)`, best access `O(1)`. Transactional
copying costs `O(B+A)` for every applied event, including quantity replacements.
Duplicate detection is `O(M^2)` for bounded batch size M. These correctness-first
costs are included in latency. There is no constant-time-update or production-HFT
performance claim. Measurements use 128 levels per side, not every capacity/mix.

## Sequencing and recovery boundary

The normalized inclusive-range contract is compatible with Binance Spot's
documented missed-event check, not a universal exchange contract. With local
last sequence `s` and event `[U,u]`:

| Condition | Result |
| --- | --- |
| No valid snapshot | `needs_snapshot`; no update accepted |
| `U > u` | `invalid_sequence`; invalidate |
| `u <= s` | `stale`; no book or sequence change |
| `U > s+1` | `sequence_gap`; invalidate |
| `U <= s+1 <= u` | Apply entire batch; commit `s=u` on success |

Sequence arithmetic never wraps: after `UINT64_MAX`, nonreversed ranges are stale
until a new explicit snapshot/session. Exact-next adapters may normalize IDs as
`U=u`. Feeds with previous-ID, per-channel, or reset rules need their own verified
validation rather than assuming this contract fits.

Raw `load_snapshot` accepts unsorted levels, sorts within bounded arrays and
rejects duplicate keys, overflow or invalid spread. It never truncates input.
That permissive low-level operation is not the recovery authorization API.

## Recovery state machine and quote authorization

`RecoveringBook` owns states `disconnected`, `waiting_snapshot`, `awaiting_bridge`,
`live` and `failed`. A coherent 64-bit `FeedStamp` encodes connection, 32-bit
generation and 31-bit session. Generation changes for loss/reconnect without
implicitly allowing sequence rollback. Ordinary `begin_session()` preserves the
sequence domain and committed-sequence floor. Only explicit
`begin_session(true)` establishes a verified new sequence domain and resets that
floor. Counter exhaustion permanently disconnects before stamp reuse.

On a new connected generation, gap, stale feed, invalid timestamp or lost
coverage, the owner invalidates its book and emits a `SnapshotRequest`: stamp,
request ID, request time and minimum sequence. Responses must match the pending
token exactly, be fresh and not predate the request, and meet the sequence floor.
Obsolete or crossed responses cannot roll the owner back. Snapshot failure,
timeout, rejected contents or bootstrap overflow schedules another token until
the configured attempt limit, then fails closed. Timeouts occur at or beyond
their configured deadline; they are checked when the owner is polled, not by a
background timer. A future I/O adapter must actually service these requests.

Events arriving during recovery are held in a fixed bootstrap array. A valid
snapshot is replayed with those events under the same continuity, timestamp and
coverage checks. Snapshot acceptance alone never opens the quote gate: a fresh
advancing diff must bridge past its sequence. Duplicate/stale events do not
refresh applied-feed age. Silence is checked on every `poll()`/`quotes()` call;
age greater than `max_age_ns` forces recovery. `now_ns` must never decrease.

Each pump processes at most `QueueCapacity` envelopes. If that exact bound is
reached, quotes stay unavailable until a later pump observes an empty queue,
even if the previous pump happened to consume its last element. This deliberate
extra observation avoids authorizing decisions under unknown backlog.

`GuardedQuotes` copies the current bid/ask, sequence and health stamp. A future
gateway must call `current(quote, now_ns)` immediately before submission; that
call pumps again and rejects changed sequence/generation, stale data or other
closed-gate conditions. A token records an observation and cannot freeze a
concurrently changing producer or eliminate physical decision-to-send latency.

## Finite snapshot coverage

`SnapshotCoverage` requires a best-to-worst sorted, unique, positive normalized
snapshot and explicit per-side `complete` or `top_prefix` metadata. The metadata
must come from the verified venue/adapter contract, never local array capacity.
An empty side cannot certify a finite prefix. A bare list cannot establish that
it contains every real exchange level; wire parsing/venue truth remain the I/O
boundary's responsibility.

For `top_prefix`, the snapshot's final bid is the immutable known bid floor and
its final ask the known ask ceiling. Later deltas may reveal deeper keys but
cannot widen those certified bounds. `covers(book, decision_levels)` requires
both sides to retain all requested levels inside their certified domains.
If safe depth is removed, an unchanged unknown level might be better than a
newly observed out-of-domain quote. The coordinator therefore closes the quote
gate and requests recovery rather than selecting that worse known quote.

Actual REST fetching/retries, WebSocket receipt and response parsing are not
implemented. The implemented automatic retry mechanism produces bounded request
tokens; the external I/O source must honor the clock, completeness, session and
whole-event contracts before any live deployment.

## SPSC memory ordering and layout

Both `uint64_t` cursors are individually aligned to 128 bytes, as is inline slot
storage. The measured Apple M3 reports 128-byte cache lines; this conservative
compile-time layout is not a portable runtime discovery mechanism.
`static_assert(is_always_lock_free)` refuses targets with locking 64-bit atomics.

| Operation | Own cursor | Opposite cursor | Publication |
| --- | --- | --- | --- |
| Producer | relaxed load | consumer acquire load | release store after payload copy |
| Consumer | relaxed load | producer acquire load | release store after copying out |

Producer release -> consumer acquire makes a payload visible before reading it.
Consumer release -> producer acquire prevents overwriting a slot before its old
payload is read. An outdated remote cursor can temporarily return false full/empty;
it cannot authorize unpublished or unreclaimed storage. Each call does bounded
work with no CAS retry loop. Payload assignment must be trivial; fixed `DepthEvent`
is the supported market-data payload. The generic nothrow default-constructor
constraint alone cannot guarantee an arbitrary payload constructor never allocates.

All Capacity slots are usable. Capacity is a nonzero power of two below half the
unsigned counter range. Slot index is `cursor & (Capacity-1)`; distance is unsigned
subtraction. Modulo arithmetic is defined across `2^64` rollover. Tests wrap
physical slots repeatedly; actual `2^64` counter rollover was not run.

## Verification and measurement boundaries

Project targets retain C++20/O3/native/Wall/Wextra/Wpedantic/Werror. ASan/UBSan adds
`-fno-sanitize-recover=all`; a separate negative control proves signed overflow
terminates the subprocess even if `UBSAN_OPTIONS=halt_on_error=0`. The wrapper
also requires the expected diagnostic so an unrelated launch failure cannot pass.
Build both the main suite and control before full ASan CTest execution.

The seven original core microbenchmarks remain comparable by named workload.
The eighth, `guarded_feed_publish_apply_quote_8`, times same-thread publication,
owner pumping/application and guarded quote retrieval at 128 levels per side
and eight decision levels. Snapshot installation and bridge setup are outside
measurement; timestamp/health/coverage checks are inside. This adds integration
cost evidence, not a loaded-queue/default-capacity or live-latency guarantee.
Use `scripts/run_benchmarks.py` for three externally time-bounded release runs
and immutable summary/hash archives. No individual ordered samples are retained.

## Offline archive research (Sprint 2; executed)

The Python research path is separate from the C++ quote-authorizing runtime.
It downloads public historical files; it does not place orders or pretend an
archive contains measured client receive timestamps.

```mermaid
flowchart LR
  A[Bybit L2/trades and Binance BBO/trades archives] --> B[Resumable download, SHA and stream CRC]
  B --> C[Immutable raw files and provenance manifest]
  C --> D[Integer Bybit native-depth reconstruction]
  C --> E[Publication/execution-time normalization]
  D --> F[Strict past-asof features on 50ms grid]
  E --> F
  F --> G[Expanding earlier-day train, 1s purge]
  G --> H[Next-day OOS predictions and controls]
  H --> I[300s/900s block inference, multiplicity, plots]
```

Modules: `research/download.py`, `orderbook.py`, `flow.py`, `prepare.py`, and
`evaluate.py`; `cache_archives.py` can decode verified files while later downloads
continue. The locked protocol is `research/protocol.json`, committed in `97771e9` before real OOS outcomes. Raw data, caches and
daily Parquet are ignored by Git; manifests, quality records and reports are
versioned. Reproduction commands and source contracts: `research/README.md`.

The selected source products are Bybit linear BTCUSDT native orderbook500 deltas
and individual trades, plus Binance USD-M BTCUSDT best-quote updates and trades.
The Binance feed is BBO, not full depth; percent-band `bookDepth` is not substituted
for L2. The declared sample is four consecutive UTC days, 2024-01-08..11, chosen
for compatible public archive availability rather than predictive outcomes.

Python reconstruction uses exact integer ticks/lots. Its named
`bybit_native_window` policy follows the venue-maintained subscribed-depth view:
full initial snapshot, complete atomic deltas, contiguous update IDs, monotone
cross-sequence/time, positive fields, spread and exact advertised-depth counts.
It never trims/fills missing levels. Count alone is not proof of prefix truth;
this is an explicitly venue-specific contract supported by official documentation
and an independent schema-only diagnostic. Generic initial-prefix mode and the
C++ immutable snapshot bounds are unchanged. See `research/coverage_policy_note.md`.

OBI uses K=1/5/10 and inverse-level weights. The unsigned VPIN-like feature averages
20 completed equal-volume buckets from direct aggressor sides, with bucket volume
calibrated only in the excluded first hour and frozen afterward. Its primary
target is absolute future return. Leader returns use declared delays 0/10/50/100ms
and own-return controls; primary delay is 50 ms. All feature inputs precede the
anchor by at least the archive clock quantum. Trade publication delay is an
assumed 100 ms, not a measured latency. Metadata records source timestamp types.

Targets use last observed valid mids at/before t and t+h; no next-quote backfill.
Invalid/stale states, recovery segments and long source gaps mask labels and past
controls. Prior-day trade tails cover delayed arrivals and one-second flow
windows at midnight. Calibration rows and training labels reaching OOS are
excluded. Standardization/intercepts/ridge coefficients fit prior data only.
The test suite includes future-input and future-label mutation checks.

Models and horizons are fixed before results: expanding D1->D2, D1-2->D3,
D1-3->D4; horizons 10/25/50/100/250/500/1000 ms. Paired loss block inference uses
300-second UTC blocks with a fixed 900-second sensitivity, conditional on observed
OOS days. Bonferroni covers all 21 primary signal/horizon cells. Few-day and long
toxicity-dependence limits remain explicit; none of these statistics is PnL.

This source's approximately 100 ms L2 cadence does not resolve genuine 10-50 ms
underlying-book targets. Those cells are computed as held-feed diagnostics and
cannot qualify as actionable subcadence evidence. Without synchronized collector
receive times, computational no-lookahead under declared event-time assumptions
does not establish physical cross-exchange causality. A future captured feed must
validate actual availability, delays, clocks and execution costs.

Independent 2026-12-09 audit: all persisted OBI5/y_1000 alignments matched a
separate pandas backward-asof implementation; train/OOS day boundaries and primary
1s training fits also matched. For the actual OBI OOS subset, the two selected
publication times differ by median 1000ms (p01/p99 996/1004ms; min/max 599/1201ms).
This remains a recorded-asof target, not a fully observed matching-engine return.
The target-venue OBI path also lacks measured observer receipt delay.

## Observed research result and engineering boundary

The single locked run produced 189 fold rows, 63 pooled rows and 21 fixed coarser-
block sensitivity rows. OBI5's relative OOS MSE reduction at 1s is 2.13948%, with
positive daily improvement in all three test days and survival of both block
scales. Primary lead-lag and VPIN-like features did not demonstrate incremental
value after controls/multiplicity. All horizon/depth/delay results, including
negative and resolution-limited cells, remain in results/sprint2. No alpha model
has been ported into live C++ quoting. This is a prediction result, not PnL.

The audit reproduced the 2.13948% point estimate but measured 0.55-0.83 lag-1
correlation between consecutive 900s paired-loss blocks. Independent resampling
of those blocks does not establish calibrated coverage/p-values. Stronger
dependence validation and independent periods remain required. Relative MSE
reduction is not expected markout or fees paid; dated instrument/fee terms and
execution accounting are not part of this pipeline. Prioritized findings and
separate evidence are in `AUDIT_LOG.md` and `results/sprint2_audit_2026-12-09/`.

## Strategy and accounting roadmap

Future research, not executable Sprint 1 behavior:

- Weighted imbalance: `I = sum(w_k (Q_bid,k - Q_ask,k)) /
  sum(w_k (Q_bid,k + Q_ask,k))`, guarding a zero denominator.
- Avellaneda-Stoikov baseline in consistent price units:
  `r = m - q gamma sigma^2 tau`,
  `delta_bid + delta_ask = gamma sigma^2 tau + (2/gamma) log(1 + gamma/k)`.
  This continuous model needs calibrated arrival assumptions, risk units,
  discrete ticks, limits and latency before it can guide quotes.
- OBI, receive-time causal lead-lag and flow-toxicity features are hypotheses.
  VPIN bucket size, classification error and predictive value need validation;
  displayed depth is not future executed flow. Cross-instrument prices need a
  basis model, and a more liquid market is not assumed to lead without evidence.
- Fit earlier data, freeze parameters and evaluate chronologically later periods.
  Compare passive, inventory-only and signal ablation baselines.
- L2 cannot reveal individual FIFO position. Model partial fills, cancellation
  races, latency, fees and sensitivity to conservative queue assumptions.
- Reconcile marked wealth to cash and position before attributing spread capture,
  adverse selection, inventory drift and fees. Use disjoint benchmark/time
  conventions to avoid counting the same markout and inventory move twice.

Sprint 2 adds historical data and prediction research, while fees, execution
simulation, PnL and profitability remain untested. `PROJECT_STATE.md` records
current execution and statistics; `research/README.md` documents the offline
protocol and `docs/RESEARCH.md` retains the earlier engineering source review.

## 2026-12-10 methodology disposition

See results/sprint2/report.md for post-audit Newey-West serial-dependence inference
and dated fee-only break-even scenarios. Frozen forecasts are unchanged. OBI5 is
reserved exclusively for market-making quote skew, not taker-entry signals.
Sprint 3 prespecifies 5/10/15ms availability/processing simulations and conservative
fill/cancel/fee scenarios. Missing historical observer timestamps remain an
accepted limit; simulation does not establish true receipt order. Sprint 4 live
receive/decision/send/ack capture and clock uncertainty provide the empirical
closure gate. Fee-screen implementation is not proof of net economic value;
HAC correction is not proof of nominal calibration with only three OOS days.

## Sprint 3 implemented offline execution architecture

Independent audit of `0a08a21` (2026-12-10) found unresolved differences from the
intended execution contract: ACK auto-retry does not recheck current freshness,
and terminal liquidation executes before equal-time public events. The local
payload carries publication time only, so matching-state age is not bounded by
the 500ms publication-age gate. A real 3939ms publication-lag delta demonstrates
that distinction. See S3-006..008 in `AUDIT_LOG.md`; engine/results stay frozen.
Independent ledger/cache recomputation confirms the current accounting, not
empirical queue calibration or physical receipt order. The negative maker-fee
scenarios also need order-size/eligibility compatibility (S3-011): current public
MM sizing implies 0.01 BTC while the supported replay uses one 0.001-BTC lot.

This section supersedes earlier forward-looking statements about unimplemented
execution/PnL. It is an offline Python research engine, separate from the C++20
hot path. No production C++ matching engine or complete calibrated
Avellaneda-Stoikov arrival/volatility model is claimed.

```mermaid
flowchart LR
  A[Existing Bybit L2 with cts and ts] --> C[Deterministic event merge]
  B[Existing trades with execution microseconds] --> C
  C --> D[Venue book and exact-price FIFO]
  C --> E[Delayed local observation and fill acknowledgements]
  F[Prior-day OBI5 coefficients] --> G[200 ms inventory-aware quote intent]
  E --> G
  G --> H[Entry and cancel in-flight events]
  H --> D
  D --> I[Integer cash, position and execution ledger]
  I --> J[Post-replay markout attribution and fee repricing]
  J --> K[Daily and aggregate PnL, minute equity, risk and reports]
```

Venue book events use matching-engine `cts`; observations arrive at publication
`ts` plus assumed feed delay. Trades preserve exact decimal microseconds. Ties
process trades, book messages, decisions, then own messages. Own orders never
fill from activation-time trades, while delayed cancels remain exposed. Accepted,
rejected, cancelled and filled acknowledgements update local state after response
delay; stale acknowledgements cannot remove replacement order IDs. Parameters
5/10/15 ms apply separately to feed, entry, cancellation and response. Strategy
computation time is zero, with decisions every 200 ms; these are neither measured
latencies nor a total roundtrip budget. No cross-exchange signal is traded in this
sprint because Sprint 2 did not confirm its incremental value.

Prices use 0.1 USDT ticks, quantities 0.001 BTC lots, principal 0.0001 USDT units.
Only forecast conversion, fees and reporting use floating point. Each side has
one one-lot order. With prior-day OBI slope beta and training mean mu:
`alpha_bp = beta * (OBI5 - mu)`,
`skew_ticks = clip(mid_ticks * alpha_bp / 10000, -5, 5)`,
`reservation_ticks = mid_ticks + skew_ticks - local_position_lots`.
Quotes use a five-tick half-width, integer floor/ceil and passive observed-BBO
clamps. The baseline uses zero alpha and identical inventory control. No taker
entry is allowed. Ten-lot risk cap, two-lot local headroom and an actual-inventory
assertion bound delayed-state exposure. Observations older than 500 ms gate
new decisions and request cancellation. Invalid venue book sequences abort a
whole run; stale terminal books abort rather than inventing liquidation prices.

At entry the FIFO proxy seeds 2x visible quantity ahead; only exact-price
opposite-aggressor trades reduce it. Cancellations/deletions never advance the
queue, and trade-through fills are excluded. The one-lot own order fills only
when residual trade volume remains after queue depletion. Historical market
state is not altered by the simulated order. The 100 ms book cadence prevents
knowing actual depth at arrival: restrictive fill probability is not a guaranteed
PnL lower bound. Rate limits, impact and private-stream recovery are unmodeled.

Stop quoting one second before UTC end; after delayed cancels, flatten 100 ms
before end by walking reconstructed depth. Daily positions start/end flat.
Maker tariffs 2/0/-0.2/-0.35/-0.5 bp reprice identical fills; terminal taker fee is
fixed 5.5 bp for every scenario. Funding is a separate 1 bp charge on absolute
inventory notional at 08/16 UTC, not verified historical funding or a worst-case
bound. Historical filters and account-specific entitlements remain open.

Attribution uses signed fill vintages q, price p, recorded fill mid m and 1 s
markout mid m_h (clipped at terminal):
`spread = q*(m-p)`, `adverse_cost = -q*(m_h-m)`,
`inventory_drift = q*(terminal_mid-m_h)`.
Thus `gross = spread - adverse_cost + inventory_drift`, and
`net = gross - trading_fees - funding_stress`. Distinct-fill vintages superpose
linearly; overlapping markouts are not separately charged twice to inventory.
Markouts are read after simulation and never influence quoting or fills. Daily
flat cash is the independent accounting target. Save fee-only net separately.

The frozen `a06100b` engine replays three previously inspected OOS days with
prior-day coefficients, without refitting. This is strategy development rather
than an independent strategy holdout. A duplicate 10 ms OBI state must reproduce
actual fills/equity/cash/counters each real day; a complete synthetic replay checks
byte-identical repeated outputs. Every scenario checks attribution against cash.
Minute equity paths support descriptive drawdown/turnover/annualized ratios;
three days, irregular terminal sampling and intraminute moves limit inference.
Independent periods and Sprint 4 receive/decision/send/ack capture remain required.

## Post-audit Sprint 3 amendments (S3-006..011)

Corrected engine and protocols are frozen at `18b58e6`, after inspecting the
original results and before corrected replay. Original output/source bytes and
hashes are retained under `results/sprint3_original_0a08a21`; that snapshot is
historical, not the current implementation. The earlier one-lot descriptions
above are superseded where specified below.

`FeedObservation` now preserves publication ts, matching cts and modeled receive
time. Every submission/retry, including all ACK paths, independently bounds
publication age, matching-state age and receive age, plus publication-to-receive
transport delay (500 ms each). Negative/future ages fail. An absolute stop time
and a latched closing state gate sends even between 200 ms timer decisions.
Old intent cannot bypass freshness by entering through the OMS acknowledgement
path. Existing resting orders remain exposed during delayed cancellation.

The terminal boundary is inclusive: trades, book messages and queued own messages
at T drain using normal priority before liquidation. Maker trade-time reference
mids are strict-left of equal-time book events; terminal liquidation and markouts
use the inclusive terminal book. This convention is independently verified.

`Order` stores submitted quantity, venue remaining and client remaining. Exact-price
FIFO consumption first reduces ahead, then fills up to venue remaining. Each
partial-fill response adjusts local inventory by actual executed lots. Remaining
orders are not replaced until filled/cancelled acknowledgement. Acceptance status
does not consult unacknowledged venue fill state. Client/venue state remains a
constant-response-delay model, not variable-latency/live OMS validation.

Tick 0.1 USDT and lot 0.001 BTC units are explicitly enforced before source I/O;
unsupported changes fail. Configured risk buffer is used rather than a literal.
One-lot baseline: cap 10, buffer 2, inventory penalty 1 tick/lot. Separate sizing
experiment: submitted quantity 10 lots, cap 100, buffer 20, penalty 0.1 tick/lot,
reference capital 100,000 USDT. This preserves order-unit risk settings and was
specified before new PnL, not selected from outcomes. Partial fills are modeled.

Current published MM initial-order sizing implies 10 lots for BTCUSDT. One-lot
negative-fee rows are hypothetical and do not meet that criterion. Ten-lot orders
meet sizing only; account approval, 30-day share, actual rebates and January 2024
instrument/fee terms remain unverified. Machine-readable applicability is in
research/sprint3_fee_applicability.json and the aggregate scenario outputs.

Independent `backtest_checks.py` does not import the replay/attribution functions.
It recomputes cached source-asof fill/markout mids and every per-fill component,
then reconstructs each saved cash, position mark, traded-notional and funding
path from signed executions. Daily/aggregate risk is recomputed as well. Negative
controls alter markouts with offsetting adverse/drift, and intermediate path
values without changing terminal totals; all must fail verification. Runtime
cache authentication remains the separate S3-005 evidence limitation.

Reproduction and exact experiment contracts: research/SPRINT3.md. Replay refuses
to overwrite an existing daily/metadata output; report and verifier accept
explicit output directories. No C++ source, build settings or latency benchmark
changes are involved in this Python execution amendment.
