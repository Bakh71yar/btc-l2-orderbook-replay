# Sprint 3 deterministic execution baseline

The offline Python replay is separate from the C++20 hot path. Prices use 0.1
USDT ticks, quantities 0.001 BTC lots and cash principal 0.0001 USDT units.
Forecast conversion, fees and reports use floating point. No data downloads,
forecast refits, live gateway or calibrated Avellaneda-Stoikov model are added.

## Versioned experiments and evidence

Original protocol/engine `a06100b`, outputs reported in `0a08a21`, were audited
in `a95c9a0`. Before changing any generated result, all original files were moved
byte-for-byte to `results/sprint3_original_0a08a21`, with a source snapshot and a
SHA256 preservation manifest. They remain historical evidence, not corrected PnL.

The S3-006..011 amendments and both experiments are frozen in `18b58e6` before
the corrected PnL. These are post-audit strategy-development amendments on three
already inspected prediction OOS days, not a new independent strategy holdout.
Earlier-day OBI5 slopes/means remain frozen; no intercept or own-return alpha is
traded. Fees do not affect decisions or fills.

- `sprint3_protocol.json`: corrected one-lot (0.001 BTC) experiment, inventory cap
  10 lots, local buffer 2 lots, capital reference 10,000 USDT.
- `sprint3_size10_protocol.json`: separate ten-lot (0.010 BTC) sizing experiment,
  inventory cap 100 lots, buffer 20 lots, capital reference 100,000 USDT. Inventory
  penalty is 0.1 tick/lot versus 1 tick/lot in the one-lot experiment, preserving
  risk in units of order size. This is specified structurally, not fitted to PnL.

The engine rejects unsupported tick/lot units before reading market data. Risk
buffer and order size are enforced. Buffers must cover at least two full orders;
unsupported cadence or an incompatible MM-sizing protocol is rejected as well.

## Local and venue event clocks

Books advance by matching-engine `cts`; delayed local observations arrive at
publication `ts` plus assumed feed delay. Trades preserve exact decimal execution
microseconds. Feed, entry, cancellation and response each use 5/10/15 ms
separately, not a total roundtrip budget. Strategy computation time is zero;
decisions occur every 200 ms. These are assumed, not measured, delays.

A local observation retains publication, matching and modeled receive clocks.
Every send, including filled/cancelled/rejected ACK retries, independently checks:

- publication age: now minus ts, between 0 and 500 ms;
- matching-state age: now minus cts, between 0 and 500 ms;
- receive age: now minus modeled receive time, between 0 and 500 ms;
- transport delay: modeled receive time minus ts, between 0 and 500 ms;
- absolute closing deadline/latch and inventory headroom.

ACKs cannot reuse expired intent until the next timer. A newly published but old
matching state fails the separate matching-age gate. Stale timer observations
request delayed cancellations; existing orders can fill in flight. All sequence
or source-integrity failures abort a whole day, not select profitable intervals.
No future markout is available to strategy or execution.

Ties process public trades, book messages, decisions, then queued own messages.
An order cannot fill on its activation timestamp; a simultaneous trade can beat a
cancel. At terminal T, all public events and queued own messages at T drain in the
same order before liquidation. Terminal book/markout selection is inclusive at T;
maker fills use the pre-book mid for an equal-time public-trade/book tie.

## Quotes, queue and partial execution

Reservation price = observed mid + capped OBI component - local-inventory penalty.
OBI shift = clip(mid_ticks * prior_day_slope * (OBI5-train_mean)/10000, -5, 5).
Half-width five ticks; floor/ceil and observed-BBO clamping produce passive intent.
The baseline uses zero OBI contribution with identical inventory control. A
post-only check runs again against the reconstructed venue book on arrival.

There is one outstanding order per side. Initial FIFO ahead is twice displayed
arrival depth. Only opposite-aggressor trades at exactly the limit price consume
queue ahead, then own remaining quantity. Cancellations/deletions never advance
queue; trade-through fills and activation-time fills are excluded. Remaining
quantity persists across partial fills, while each fill ACK updates local
inventory by its actual lots. A partially filled order is not replaced until
completion/cancel acknowledgement. Old ACKs cannot clear a newer order ID.
Client acceptance status does not inspect unacknowledged venue fill state.

Daily positions start flat. Stop quoting one second before UTC end; delayed
cancels precede liquidation 100 ms before end. Liquidation walks reconstructed
depth and charges fixed 5.5 bp taker fees. An active terminal order, missing depth
or matching-stale terminal book aborts the run.

This restrictive MBP FIFO is not actual individual queue position or a proven PnL
lower bound. Approximately 100 ms L2 batching hides depth at microsecond arrival.
The hypothetical orders do not alter historical trades/book. No market impact,
exchange request throttling or private-stream disconnect/recovery is modeled;
rejections can retry after response delay. Counters expose that assumption.

## Fees and sizing applicability

Five per-fill maker fees (2, 0, -0.2, -0.35, -0.5 bp) reprice identical execution
ledgers. Current published MM criteria require initial orders ten times the
instrument minimum. Current BTCUSDT minimum is 0.001 BTC, giving 0.010 BTC for
that criterion. One-lot negative-fee results are explicitly hypothetical and
fail this sizing criterion. The separate ten-lot experiment satisfies sizing
only: program approval, 30-day share and account terms remain unverified. A
partial execution can be smaller than the initial order without redefining its
submitted size. No automatic per-fill rebate rejection rule is invented.

`research/sprint3_fee_applicability.json` records sources checked 2026-12-10.
These references do not certify January 2024 filters or fees. Zero-maker Pro
entitlement is a separate, unverified account assumption. Funding stress charges
1 bp on absolute inventory notional at 08/16 UTC; it is not historical funding
or a proven worst-case bound. Both fee-only net and net after stress are retained.

## Independent accounting verification

For signed fill q, price p, recorded fill mid m and 1 s markout m_h (clipped to
terminal): spread=q*(m-p), adverse cost=-q*(m_h-m), drift=q*(terminal_mid-m_h).
Then gross=spread-adverse+drift; net=gross-trading_fees-funding_stress. Per-fill
exposure vintages superpose linearly. This is a declared allocation convention,
not a unique causal estimate of adverse selection or local inventory drift.

`backtest_checks.py` never imports execution/attribution functions. It independently
looks up fill and markout mids, recomputes every component, reconstructs the full
saved cash/position/notional/funding paths from signed fills and checks risk metrics.
Negative controls corrupt markouts with offsetting adverse/drift, and intermediate
paths while leaving terminal totals unchanged; the verifier must reject them.
Duplicate real 10 ms OBI states and repeated complete synthetic runs test
same-input determinism, including partial fills and gzip output bytes.

Minute equity supports descriptive drawdown and annualized minute-change
Sharpe/Sortino only. Three inspected days, irregular final sampling and omitted
intraminute moves prevent stable risk-adjusted/independent profitability claims.
Source-cache fingerprints do not independently authenticate upstream data; the
existing broader S3-005 cache-contract limit remains documented.

## Reproduction

```sh
.venv/bin/python -m pytest tests_python -q
.venv/bin/python -m research.backtest
.venv/bin/python -m research.backtest --protocol research/sprint3_size10_protocol.json --output results/sprint3_size10
MPLCONFIGDIR=data/cache/matplotlib .venv/bin/python -m research.backtest_report
MPLCONFIGDIR=data/cache/matplotlib .venv/bin/python -m research.backtest_report --output results/sprint3_size10
.venv/bin/python -m research.backtest_verify --tests-log /path/to/actual-tests.log --replay-log /path/to/actual-replay.log
.venv/bin/python -m research.backtest_verify --output results/sprint3_size10 --tests-log /path/to/actual-tests.log --replay-log /path/to/actual-size10-replay.log
```

Replay refuses an existing daily/metadata output; choose new output directories
for new executions. Report/verification refresh their summaries on explicit runs.
Raw archives and caches remain ignored by Git. Public model context:
[queue/replay limits](https://hftbacktest.readthedocs.io/en/latest/order_fill.html),
[latency types](https://hftbacktest.readthedocs.io/en/latest/latency_models.html),
[ts/cts semantics](https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook).
