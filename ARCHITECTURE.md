# Architecture

Updated: 2026-12-09. The Sprint 1 core is preserved and now integrated with an
owner-driven recovery and quote-authorization layer. Session/generation handling,
terminal loss, freshness and finite snapshot coverage are enforced by this layer.
Live HTTP/WebSocket I/O, strategy, execution simulation and profitability remain future
work. `AUDIT_LOG.md` records current finding status and verification evidence.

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
```

Future modules will separate feed adapters, causal features, quoting, risk,
gateway, deterministic replay, execution assumptions, and accounting. They are
not implemented directories or claimed capabilities in Sprint 1.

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
