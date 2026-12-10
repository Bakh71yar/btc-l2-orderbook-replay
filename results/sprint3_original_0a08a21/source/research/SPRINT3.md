# Sprint 3 deterministic execution baseline

This Python offline replay adds modeled maker execution, not a production C++
matching engine. All venue prices/quantities and cash principal are integers;
floating point is confined to forecast-to-tick conversion, fees and reporting.
No market data download or forecast refit is performed.

`sprint3_protocol.json` is fixed before the first PnL run. Three previously studied
OOS days use their earlier-day OBI5 slopes. This is strategy development on an
already inspected prediction sample, not new independent strategy validation.
Fees do not alter the quoting policy: identical fills are repriced across five
maker tariffs, with a fixed 5.5 bp emergency terminal-taker scenario.

## Event and order model

One raw Bybit native-depth book is streamed in matching-engine `cts` order;
individual trades preserve exact decimal execution microseconds. Delayed local
book observation occurs at publication `ts` plus assumed feed delay. Exchange
trades precede own entry/cancel messages at timestamp ties. An entry cannot fill
on its activation timestamp; cancellations in flight remain exposed to fills.
Order acceptance, fills and cancels affect local state only after acknowledgement.
Replacements wait for acknowledgement; old acknowledgements cannot clear new IDs.

Each 5/10/15 ms value applies separately to feed observation, order entry, cancel
arrival and response. These are assumed constant latencies, not observed live
times and not an end-to-end roundtrip. Signal, decisions and pending messages never
read future markouts. Future prices are used only for attribution after replay.

One 0.001 BTC order per side; inventory limit 0.010 BTC and conservative local headroom.
Every 200 ms, reservation price = observed mid + bounded OBI component - inventory
penalty. Half-width 5 ticks; OBI skew capped 5 ticks; inventory penalty 1 tick/lot.
Orders are clamped passive against the observed BBO and post-only checked again
at venue arrival. Baseline uses the same inventory logic with zero OBI component.
No taker entry is allowed. Emergency terminal liquidation is separately priced.

## Conservative FIFO proxy and limits

At activation, place twice observed visible quantity ahead at the limit price.
Only opposite-aggressor trade volume at that exact price advances the queue.
Cancellations never improve position; no fills are inferred merely from a book
deletion or a trade through another price. One-lot partial queue consumption is
tracked across trades. Scenarios are independent counterfactuals, not multiple
strategies competing for the same historical liquidity.

This deliberately restrictive rule can miss real fills. It is not a proven PnL
lower bound: 100ms L2 batching hides actual queue at microsecond arrival, and lower
fill probability does not guarantee more conservative economics. No market impact
is modeled. Fill-conditioned live calibration remains required. Public model
context: [risk-averse queues](https://hftbacktest.readthedocs.io/en/latest/order_fill.html),
[distinct latency types](https://hftbacktest.readthedocs.io/en/latest/latency_models.html).

Stale observations close the quote gate and send delayed cancels; existing orders
can still fill during cancellation latency. Invalid sequences abort a run, not
silently select a profitable subperiod. A stale terminal book aborts liquidation.
Stop quoting 1 s before UTC end; cancel and flatten 100 ms before end by walking actual
reconstructed depth. Small-order hypothetical fills do not alter historical data.

## Reconciled attribution

For signed fill quantity dq, fill price p, recorded mid m at fill, and m_h at
min(fill+1s, terminal): spread=dq*(m-p), adverse cost=-dq*(m_h-m),
inventory drift=dq*(m_terminal-m_h). The sum spread-adverse+drift equals marked
wealth per fill. Daily positions start/end flat, so aggregate gross equals cash.
Markout intervals are per-fill vintages; overlap across distinct fills is exposure
superposition, not subtracting the same move twice. Terms can offset and depend
on this convention; a positive spread term alone is not net profit.

Report trading fees/rebates and a separate 1 bp/8h absolute-inventory funding stress
at 08/16 UTC. Funding is not reconstructed historically or asserted a worst-case
bound. Both fee-only net and net after this stress are saved. Exact cash identity
is checked for every day/strategy/delay/fee scenario.

Equity is sampled each minute plus terminal close; fee scenarios reprice the same
principal path. Drawdown/turnover and annualized 24/7 minute-change Sharpe/Sortino
are descriptive; three days cannot establish stable risk-adjusted performance.
An independent duplicate 10 ms OBI state must reproduce actual fills/equity/counters;
toy complete replay also verifies byte-identical output on repeated execution.

Run offline: `.venv/bin/python -m research.backtest`.
Results go to `results/sprint3/`; raw archives/cache remain ignored by Git.

Summarize with `MPLCONFIGDIR=data/cache/matplotlib .venv/bin/python -m research.backtest_report`.
Independently reconcile saved integer fills, inventory, cash, fees, turnover and
attribution with `.venv/bin/python -m research.backtest_verify`. This also records
post-run fingerprints and the existing archived tests.log; it does not rerun tests.
Generated outputs are replaced on an explicit rerun, so preserve prior evidence first.

Request-rate limits, throttling, impact and private-stream disconnect/recovery are
not simulated. Rejected orders retry the latest intent after response delay;
submission/rejection/cancellation counters expose that assumption. Computation
time is zero apart from the declared feed/order latencies and decision cadence.
Minute marks can miss intraminute drawdowns and end 100 ms before UTC midnight.
