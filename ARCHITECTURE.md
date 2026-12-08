# Architecture

Updated: 2026-12-08. Sprint 1 is implemented and measured; strategy, networking,
execution simulation, and profitability remain future research.

Current audit (`AUDIT_LOG.md`, A-001..009): the bounded core's ownership and
release/acquire design survived review and executed sanitizer checks. Live
integration still requires a generation-aware recovery coordinator, an out-of-band
loss/freshness signal and enforced snapshot coverage. These are release blockers
for live quoting. Alignment isolates the cursors, not all adjacent payload slots;
loaded/default-capacity latency and whole-pipeline allocator coverage remain open.
See `results/audit_2026-12-08/` for the reproduced boundaries and verification gate.

## Repository

```text
include/specialbot/
  types.hpp          Integer levels and bounded complete depth events
  l2_book.hpp        Transactional, fixed-capacity market-by-price book
  spsc_ring.hpp      Single-producer/single-consumer event transport
tests/
  l2_book_tests.cpp  Invariants, failure/recovery, differential reference
  spsc_tests.cpp     Capacity, FIFO, publication and reclamation
  pipeline_tests.cpp Two-thread normalized-event -> book integration
  allocation_tests.cpp C++ allocation interception and self-test
benchmarks/
  latency_bench.cpp  Seven latency workloads, CSV output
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
  A[Future venue adapter / network owner] --> B[Normalize a complete event]
  B --> C[Bounded SPSC]
  C --> D[Book owner: sequence gate]
  D --> E[Inactive bank: absolute replacements]
  E --> F[Validate final book and commit]
  D --> G[Invalid: refuse reads]
  F --> H[Future features, risk, quotes]
  G --> I[Future REST recovery coordinator]
  I --> C
```

The compiled pipeline test supplies normalized synthetic events to this queue
and book. There is no live network adapter, REST client, strategy, or gateway yet.
Only the consumer owns the book. Accessors are not thread safe. No reader may
retain a `span` across any mutating call. The staging-bank commit is a logical
transaction under single ownership, not concurrent atomic publication.

One producer alone calls `try_push`; one consumer alone calls `try_pop`. Queue
construction/destruction require external synchronization. There is no reset,
multi-producer support, blocking, or silent overwrite. A full queue returns false.
A future live feed must invalidate the session on data loss and communicate that
loss even if no later sequence exposes the last dropped packet. It must not retry
indefinitely while wire buffers overrun. Synthetic tests use backpressure because
their source can pause safely.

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
events rather than truncate or split a decision boundary. Receive timestamps
are carried but are not used by the book for causal-time validation.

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
Recovery requires a valid `load_snapshot`. Empty/one-sided synchronized books
are representable; future quoting must require both sides rather than interpret
`synchronized()` as tradable.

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

`load_snapshot` accepts unsorted complete-domain levels, sorts within bounded
arrays, and rejects duplicate keys, overflow, or invalid spread. It never keeps
only top N while pretending the rest is known. The caller must certify coverage:
a finite exchange snapshot cannot establish unobserved, unchanged deeper levels.
The core cannot infer coverage from a bare level list. A future adapter must track
it and stop/resync before unknown levels can affect best prices.

Automatic REST resynchronization is not implemented in Sprint 1. The core exposes
invalid state and snapshot recovery. Bootstrap buffering, REST retry limits,
session epochs and loss signaling are the next feed sprint.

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

No alpha, fees, trading simulator, historical dataset or PnL result is produced
by this sprint. `PROJECT_STATE.md` records measured engineering evidence;
`docs/RESEARCH.md` records sources and research limits.
