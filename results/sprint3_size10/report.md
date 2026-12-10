# Sprint 3: deterministic maker replay

## Scope and locked assumptions

Corrected engine frozen at 18b58e6a4f0ec15308976cee869095fd92a69d41; protocol: research/sprint3_size10_protocol.json. Fixes S3-006..011 were specified after the original results and before this rerun. Three previously studied OOS days 2024-01-09..11, six independent strategy/latency counterfactuals, five fee repricings: 90 daily / 30 aggregate scenarios. No data downloads or forecast refit. This is strategy development on an inspected sample, not a new independent strategy holdout.

OBI5 exclusively skews passive reservation prices; baseline has the same inventory control but zero OBI contribution. Feed, entry, cancellation and response each use 5/10/15 ms separately. Fees do not change quote placement. Order size 10 lots (0.01 BTC)/side, inventory cap 0.1 BTC; half-width 5 ticks and cap 5 tick OBI skew, refreshed every 200 ms. Full policy and tie-order/queue/terminal conventions: research/SPRINT3.md.

## Net PnL by fee and latency

| Per-component latency ms | Maker fee bp | Baseline USDT | OBI5-skew USDT | Difference USDT |
| ---: | ---: | ---: | ---: | ---: |
| 5 | -0.5 | -48.870476 | 301.111444 | 349.981920 |
| 5 | -0.35 | -82.283153 | 270.945745 | 353.228898 |
| 5 | -0.2 | -115.695830 | 240.780046 | 356.475876 |
| 5 | 0 | -160.246066 | 200.559115 | 360.805180 |
| 5 | 2 | -605.748426 | -201.650204 | 404.098222 |
| 10 | -0.5 | -129.171922 | 294.253303 | 423.425225 |
| 10 | -0.35 | -161.015815 | 266.121919 | 427.137734 |
| 10 | -0.2 | -192.859708 | 237.990535 | 430.850243 |
| 10 | 0 | -235.318232 | 200.482023 | 435.800255 |
| 10 | 2 | -659.903473 | -174.603099 | 485.300374 |
| 15 | -0.5 | -192.360250 | 269.102779 | 461.463029 |
| 15 | -0.35 | -223.044379 | 242.872330 | 465.916709 |
| 15 | -0.2 | -253.728508 | 216.641880 | 470.370388 |
| 15 | 0 | -294.640680 | 181.667948 | 476.308628 |
| 15 | 2 | -703.762404 | -168.071379 | 535.691024 |

Meets only current published order sizing criterion (10 lots=0.01 BTC); 30-day share, approval, historical filters/terms and actual account rebates unverified

Negative fee rows are hypothetical repricings. Meeting the current MM sizing criterion alone does not establish approval, 30-day share, January 2024 terms or account fee entitlement. A one-lot quote is below the current 10-lot sizing criterion. The separate 10-lot experiment supports partial fills, a 100-lot inventory limit and 20-lot headroom; it is not a tenfold scaling of one-lot PnL.

Net above includes maker fees/rebates, fixed 5.5 bp terminal taker fee and 1 bp absolute-inventory funding stress at 08/16 UTC. Funding and account/fee eligibility are scenarios, not dated historical reconstructions. Fee-only net is separately stored. Negative fees are rebates. No fee tier was chosen because of this table.

![PnL sensitivity](fee_latency_pnl.png)

## Attribution: representative fixed 10 ms / VIP0 scenario

| Strategy | Spread | Adverse cost | Inventory drift | Gross | Trading fees | Funding stress | Net USDT |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 52.843600 | 221.534450 | -64.513450 | -233.204300 | 425.937557 | 0.761616 | -659.903473 |
| obi5_skew | 51.485000 | 182.699700 | 335.615700 | 204.401000 | 378.162362 | 0.841737 | -174.603099 |

Identity verified for every scenario: Net=Spread-Adverse+Drift-TradingFees-FundingStress. Attribution uses per-fill signed-quantity vintages with 1 s recorded-mid markouts, clipped at terminal; overlapping distinct-fill vintages reconcile by linear inventory superposition. Markout and drift can offset. Full fills, prices, timestamps, order IDs and attribution are saved in fills_*.csv.gz. No future markout affects quoting/fills.

## Risk, determinism and remaining uncertainty

aggregate_metrics.csv includes marked-minute maximum drawdown, turnover and descriptive annualized 24/7 minute-change Sharpe/Sortino. Daily positions start/end flat and terminal close walks the reconstructed book. These ratios from three days are not reliable risk-adjusted performance estimates. Capital reference is fixed by the selected protocol, not optimized leverage.

Independent 10 ms OBI shadow states match actual fills/equity/counters/cash exactly each day; a complete synthetic replay run twice produces byte-identical files. FIFO tests cover activation ties, partial queue depletion, cancellation races, stale acknowledgements, post-only rejects and attribution/cash identities.

L2 queue position is unobserved: 2x displayed queue ahead, no cancellation advancement, exact-price trades only and no trade-through fills are a restrictive proxy, not a proven PnL lower bound. Published 100 ms books do not reveal true depth at microsecond order arrival. Existing resting orders can fill during delayed cancellation; stale feed gates new decisions. Hypothetical small orders do not change historical trades/book. Account entitlement, historical instrument filters, historical funding, market impact and live receipt clocks are unverified. Sprint 4 receipt-time capture and new independent strategy periods remain required. Do not equate any positive scenario or rebate with deployable edge.

Exchange request-rate limits, throttling and disconnect/recovery of private order state are not modeled. Rejections retry the latest desired quote after the response delay; request/cancel/reject counts are saved so this assumption can be audited. Strategy computation time is zero in this baseline; the 200 ms decision cadence and four explicit latency components define availability. Minute marks can miss intraminute drawdowns; the final sample is 100 ms before UTC end.

## Artifacts

- daily_metrics.csv: 90 daily scenarios; aggregate_metrics.csv: 30 three-day scenarios.
- comparison.csv: all baseline-versus-skew paired scenarios.
- fills_*.csv.gz: every modeled execution and reconciled attribution.
- equity_base_*.csv: fee-independent principal, notional and funding paths.
- run_metadata.json: frozen engine/protocol/input fingerprints.
- verification.json: post-run reconciliation, complete input/source/artifact fingerprints and test evidence.

Freshness is rechecked on every submission/retry using separate publication, matching-state, receive and transport clocks (500 ms bounds). The absolute closing deadline gates ACK retries too. At terminal T, public trades, book messages and queued own messages at T drain before liquidation; terminal markouts use the same inclusive book convention.

Original results are preserved in results/sprint3_original_0a08a21 with original source and SHA256 preservation manifest. Corrected one-lot runs are in results/sprint3; the separately frozen 10-lot sizing experiment is in results/sprint3_size10. No new data or forecasts were selected.
