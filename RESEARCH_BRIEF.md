# Research Brief

Updated: 2026-12-09. Sprint 2: engineering core plus real-data prediction study.
No live trading, execution PnL or profitability result.

## Question and implemented evidence

Can local depth and cross-venue information improve inventory-aware passive
quoting after realistic execution costs? Sprint 1 supplies a C++20 int64,
fixed-capacity, transactional L2/SPSC/recovery core. Sprint 2 tests whether the
proposed signals predict recorded future mid changes before building execution.
No private Quadrature architecture or strategy is attributed.

Engineering baseline: 61 cases / 1,279,873 assertions previously passed in release,
ASan/fatal-UBSan and TSan. P1 recovery/loss/coverage guards are addressed. The C++
code and prior latency were unchanged in Sprint 2; allocation/loaded-queue evidence
gaps remain documented. Python research has 86 passed tests and independent
arithmetic/provenance checks, not formal verification or external market validation.

## Real dataset and locked design

Four daily BTCUSDT perpetual archives, 2024-01-08..11: Bybit native orderbook500
snapshots/deltas plus trades; Binance USD-M BBO plus trades. All 16 files verified
(2,892,998,014 bytes): 3.456M Bybit L2 messages, 11.197M Bybit trades, 102.775M
Binance BBO updates and 27.607M Binance trades. Binance official hashes and all
stream CRC checks passed. Historical L2 publication cadence is median 100 ms / p99 104 ms.
Long gaps and source-day boundary offsets are masked, not interpolated.

The native subscribed-depth research contract is explicit and distinct from
unchanged generic C++ finite-snapshot coverage. Exact 500-level continuity checks
corroborate the venue contract; they alone do not prove upstream prefix truth.
Protocol and source were committed as `97771e9` before the first real OOS fit.

Expanding train -> test: Jan08 -> Jan09; Jan08-09 -> Jan10; Jan08-10 -> Jan11.
Grid 50 ms, horizons 10/25/50/100/250/500/1000 ms, maximum 1s purge. Features use strict
past-asof data; train-only standardization/intercepts/ridge. No OOS selection of
sign, model, depth, delay or horizon. OBI primary K5 uses weights 1/k. VPIN-like 20
uses only completed buckets, true aggressor signs and first-hour-frozen volume
78.498283333333 BTC; calibration is excluded. Its target is absolute return.
Lead-lag uses leader trailing 100 ms return, assumed 50 ms delay and own-return
controls, with fixed 0/10/100 ms delay sensitivities. Trades assume 100 ms availability.

## Results: fixed 1-second horizon

Improvement means relative MSE reduction against the same-row control model,
`1 - MSE(signal+controls)/MSE(controls)`, not additive total R2 or profit.
Directional control: own past 100 ms return. VPIN controls: own past absolute 1s
return plus trade intensity. IC below is the raw signal/target correlation.

| Signal | OOS N | Raw IC | MSE reduction | 95% 300s-block CI | Bonferroni p | Positive test days |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| OBI5, signed target | 5,183,361 | 0.146907 | 2.13948% | [1.72675%,2.6852%] | 0.010495 | 3/3 |
| Leader, assumed 50 ms delay | 5,179,805 | 0.078869 | 0.33956% | [-0.14494%,0.85560%] | 1 | 2/3 |
| VPIN-like 20, absolute target | 5,183,253 | 0.006253 | -0.06474% | [-0.13394%,0.01290%] | 1 | 0/3 |

OBI5 passes the fixed criterion at 100/250/500/1000 ms: 4/12 cadence-supported primary
cells, surviving both 300s and 900s block sensitivities. Its 1s 900s-block CI is
[1.63096%,2.8608%]. Leader association does not establish incremental predictive
value after controls/multiplicity. VPIN adds no confirmed value in this sample;
its model's larger prediction IC is largely attributable to controls, not VPIN.
The adjusted OBI p-value hits the 2000-draw bootstrap resolution floor.

Independent audit (2026-12-09): all 6,839,997 OBI5/1s alignments matched a separate
pandas backward-asof check; UTC purge and nine primary 1s train-only fits passed.
Point metrics reproduce. However, consecutive mean paired-loss correlations are
0.50-0.74 at 300s and 0.55-0.83 at 900s, leaving nominal uncertainty calibration
unresolved. Agreement at both block scales is not independent regime validation.

Economic scale: full/control RMSE is 1.689421/1.707788bp. The decrease is
0.018368bp (1.07552%), approximately 0.85 reference ticks at median price
46,435.95 USDT and 0.1-USDT tick. It is an error reduction, not profit. Full-model
absolute predictions have median/p99 0.240293/0.374576bp. Current published Bybit
base VIP0 fees are maker/taker 2/5.5bp per fill; illustrative cycle fees are
4/7.5/11bp. Historical/account-specific fees, instrument filters, spread capture
and conservative fill/latency accounting are not frozen or tested. References
and reproduction: `results/sprint2_audit_2026-12-09/`; findings: `AUDIT_LOG.md`.

![OOS relative MSE improvement and block intervals](results/sprint2/oos_incremental_r2.png)

Full evidence: [report](results/sprint2/report.md),
[data quality](results/sprint2/data_quality.md), [folds](results/sprint2/fold_metrics.csv),
[900s sensitivity](results/sprint2/robustness_900s.csv), and hashed protocol/coefficients/
block errors in results/sprint2. All 189 fold / 63 pooled / 21 robustness rows were
independently reconciled. This is arithmetic review, not external replication.

## Interpretation and next experiment

Only three OOS days: the millions of overlapping anchors are not independent.
Inference is conditional on these observed day paths; longer dependence/regime
uncertainty remains. Pooled OOS OBI10ms labels are 97.830699% zero (Jan11:
93.493892%; Jan09/10: about 99.999%), so
10/25/50ms cells are held-feed diagnostics and cannot demonstrate actionable
subcadence alpha. Exchange publication/execution timestamps and declared delays
exclude computational future features under that model; absent observer receipt
timestamps/clock synchronization, physical cross-venue causality is not proven.

Next: freeze this OBI baseline for new independent periods and collect synchronized
receipt-time feeds. Then add conservative queue/fill/latency/fee/funding simulation
and inventory-aware quoting. Net PnL, Sharpe, Sortino, drawdown, turnover and
spread/adverse-selection/inventory/fee attribution remain unmeasured. Attribution
must reconcile cash-plus-marked-position wealth without double-counting markouts.

## Questions for expert feedback

1. What falsification tests and independent regimes should precede treating this
   OBI association as useful for queue-aware quote placement?
2. How should synchronized receipt-time capture distinguish true cross-venue
   information leadership from publication batching, clock error and transport lag?
3. What dependence blocks or day-level validation would you require for persistent
   flow-toxicity features when the available sample contains only three test days?
4. Which conservative L2 queue/fill assumptions would make an execution improvement
   credible after fees, funding, cancellation races and market impact?
5. How should forecast horizon and inventory-risk controls interact while preserving
   a nonoverlapping, fully reconciled PnL attribution?

## Source contracts

[Bybit feed](https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook),
[official reconstruction](https://github.com/bybit-exchange/pybit/blob/master/pybit/_websocket_stream.py),
[Binance archive](https://github.com/binance/binance-public-data/blob/master/README.md).
Earlier research references and model assumptions remain in docs/RESEARCH.md and
research/README.md. Public source descriptions are not private-firm evidence.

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
