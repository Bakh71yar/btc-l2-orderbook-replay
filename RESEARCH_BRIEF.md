# Research Brief

Updated: 2026-12-10. Offline C++20 engineering core, archival prediction research
and a deterministic Python maker replay. No live trading or demonstrated
independent, deployable edge. No private-firm architecture/strategy is attributed.

## Question and implemented evidence

Does local depth information improve inventory-aware passive quoting after
modeled queue, latency and fee costs? Sprint 1 implements fixed-capacity integer
L2/SPSC and guarded recovery/coverage. Sprint 2 evaluates OBI, VPIN-like toxicity
and cross-venue information. Sprint 3 compares inventory-only quotes with OBI5
reservation-price skew on the same inspected historical periods.

Historical C++ release/ASan/fatal-UBSan/TSan: 61 cases / 1,279,873 assertions passed.
C++ source and archived latency were unchanged in Sprints 2/3. Current Python
suite: 97 tests passed. No benchmark or test proves exhaustive correctness.

Independent execution audit (2026-12-10): all 18 ledgers / 32,620 fills and current
accounting reconcile, but six findings remain open. ACK retries can bypass
freshness, terminal ties violate the general event-order convention, and
publication age can hide matching state almost four seconds old. Current MM
program sizing implies 0.01 BTC versus simulated 0.001 BTC: negative-fee results
are arithmetic scenarios, not validated program eligibility. Original engine/PnL
remain unchanged; real-result effects of temporal-policy repairs are unmeasured.
Details and priorities: `AUDIT_LOG.md`; probes: `results/sprint3_audit_2026-12-10/`.

## Data, prediction and causality

Four BTCUSDT perpetual days, 2024-01-08..11: Bybit native orderbook500/trades and
Binance USD-M BBO/trades, 16 verified archives (2,892,998,014 compressed bytes).
Binance BBO is not full L2. Bybit L2 publication median is 100 ms / p99 104 ms;
long gaps and source-day offsets constrain availability. Native top-500 research
coverage differs explicitly from generic C++ finite-snapshot coverage.

Prediction protocol/code `97771e9` preceded the first OOS fit: Jan08 -> Jan09;
Jan08-09 -> Jan10; Jan08-10 -> Jan11. Past-asof features, prior-day scaling/ridge,
maximum-1s label purge; 50 ms grid, seven horizons and 21 primary comparisons.
OBI5 weights depth by 1/k. VPIN-like uses completed volume buckets only. Leader
uses declared availability delays and own-return controls. No observed receive
clock exists; computational chronology does not establish physical causality.

At the fixed 1 s horizon, OBI5 relative MSE reduction is 2.13948% against the
same-row own-return control; raw IC 0.146907. Post-audit Bartlett Newey-West on
300 s loss blocks, bandwidth 24, gives a relative-reduction CI [1.2084%,3.0706%]
and Bonferroni-adjusted equal-MSE normal p=2.3203e-21. These conditional asymptotic
numbers do not establish three-day/regime certainty: a correlated-null diagnostic
has 91.6% coverage at nominal 95%. Lead-lag and VPIN incremental value remain
unconfirmed. MSE improvement is not an executable return or fee budget.

## Frozen execution baseline

Protocol/engine `a06100b` was committed before the first real PnL. Three inspected
OOS days use frozen earlier-day OBI coefficients without refitting. This is strategy
development, not a new independent strategy holdout. Only the centered OBI
component skews quotes; neither intercept nor own-return alpha is traded.

Prices/quantities/cash principal are integer ticks/lots/0.0001 USDT. One 0.001 BTC
order per side; inventory cap 0.010 BTC with two-lot local headroom. Reservation
price shifts by bounded +/-5-tick OBI alpha and -1 tick per inventory lot; fixed
half-width five ticks, decision cadence 200 ms. No taker entry. Stale observations
close the quote gate; invalid source sequences abort the complete run.

5/10/15 ms apply separately to feed observation, entry, cancellation and response.
Post-only orders are checked at venue arrival. FIFO seeds 2x visible arrival depth;
only exact-price opposite trades reduce queue ahead. No cancellation advancement,
trade-through or activation-tie fills. In-flight cancels can lose races to trades;
local inventory learns executions only through delayed acknowledgements. Daily
positions flatten by walking depth before UTC end with a fixed 5.5 bp taker fee.

Five maker fees reprice identical executions. Funding stress charges 1 bp on
absolute position notional at 08/16 UTC; it is not historical funding or a proven
bound. Historical account entitlement/filters, impact, request throttling and
private-stream recovery remain unverified. A 100 ms L2 archive cannot establish
true arrival queue position at 5-15 ms; restrictive fills are not a PnL lower bound.

## Three-day modeled results

Net OBI5 USDT after trading fees and the declared funding stress:

| Latency per component | Maker 2 bp | Maker 0 bp | Rebate -0.5 bp |
| ---: | ---: | ---: | ---: |
| 5 ms | -42.481702 | 6.346130 | 18.553088 |
| 10 ms | -32.743332 | 13.285542 | 24.792761 |
| 15 ms | -27.623137 | 15.924299 | 26.811158 |

All 90 daily/30 aggregate scenarios are retained; intermediate rebates -0.2/-0.35 bp
are in the report. At fixed 10 ms/2 bp, baseline loses 83.414070 USDT versus OBI5
32.743332 USDT. OBI5 has 4,964 maker fills, peak inventory 0.008 BTC, turnover
230,791.7698 USDT and minute-marked maximum drawdown 40.118841 USDT on reference
capital 10,000 USDT. Jan10 OBI5 loses even at zero maker fees. The larger modeled
PnL at 15 ms is not evidence that added live latency helps.

Per-fill vintage attribution reconciles to cash for every scenario:
`Net = Spread - AdverseCost + InventoryDrift - TradingFees - FundingStress`.
At fixed 10 ms/2 bp for OBI5 (USDT):
`6.280100 - 19.981050 + 27.411950 - 46.384944 - 0.069388 = -32.743332`.
Signed per-fill 1 s markouts and terminal drift telescope by linear exposure
superposition; future markouts never influence quoting. Daily positions start/end
flat. All fills and minute-equity paths are retained. Duplicate 10 ms real replay
states match fills/equity/cash/counters each day; repeated synthetic replay is
byte-identical. Three-day annualized minute ratios are descriptive only.

![Fee and latency sensitivity](results/sprint3/fee_latency_pnl.png)

[Execution report](results/sprint3/report.md), [metrics](results/sprint3/aggregate_metrics.csv),
[verification](results/sprint3/verification.json), [protocol](research/sprint3_protocol.json),
[prediction report](results/sprint2/report.md), [audit](AUDIT_LOG.md).

## Next evidence gate and expert questions

Freeze this strategy for new independent periods and capture synchronized
receive/decision/send/ack timestamps with clock uncertainty in Sprint 4. Calibrate
queue/fill/request mechanics and historical funding/fees before any executable-edge
claim. Do not select a fee tier, delay or quote parameter from this three-day table.

1. Which independent regimes and falsification tests should precede treating this
   OBI improvement as a queue-aware quoting edge?
2. How should receive-time instrumentation distinguish physical information lead
   from source batching, clock error and transport latency?
3. What live fill-conditioned evidence would validate the restrictive L2 FIFO
   assumption, including missed favorable fills and cancellation races?
4. Which attribution convention best separates adverse selection from inventory
   drift while preserving exact cash/marked-wealth reconciliation?
5. How should a calibrated arrival/volatility inventory model, exchange throttles
   and fee/funding entitlements change the next frozen experiment?

## Public model references

[Bybit book contract](https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook),
[replay/queue limitations](https://hftbacktest.readthedocs.io/en/latest/order_fill.html),
[latency components](https://hftbacktest.readthedocs.io/en/latest/latency_models.html).
Fee references and their 2026-12-10 scenario date are preserved in
results/sprint2/fee_scenarios.json; they do not certify January 2024 terms.
