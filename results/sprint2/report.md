# Sprint 2: archival microstructure predictive study

Updated 2026-12-10: see the serial-dependence HAC, maker-economics and timestamp-disposition amendment below. Original tables remain historical conditional-bootstrap outputs; models were not refitted.

## Evidence boundary

Real archive inputs are evaluated chronologically with expanding training windows. Only event-time predictive associations are measured: observer receive timestamps, clock synchronization and actual executable cross-venue latency are unavailable. This report does not establish a profitable strategy or a fill/PnL model.

The Bybit source cadence is 100 ms and anchors are 50 ms. Results at 10/25/50 ms are computed diagnostics below the book's effective cadence; they cannot qualify as primary evidence of actionable subcadence prediction.

## Observed orderbook publication cadence

The following positive inter-observation gaps come from the complete preparation quality record, not from model outcomes. Native feed cadence, missing/gap masks and assumed availability latency remain different quantities.

| UTC day | Minimum ms | Median ms | p99 ms | Maximum ms |
| --- | ---: | ---: | ---: | ---: |
| 2024-01-08 | 1.0 | 100.0 | 104.0 | 600.0 |
| 2024-01-09 | 1.0 | 100.0 | 104.0 | 5705.0 |
| 2024-01-10 | 1.0 | 100.0 | 104.0 | 204.0 |
| 2024-01-11 | 2.0 | 100.0 | 104.0 | 12430.0 |

The exact preparation-quality and frozen-protocol hashes, processed-file hashes and runtime research-source fingerprints are recorded in `protocol.json`.

## Locked evaluation protocol

Initial one-hour calibration plus its 100ms assumed publication delay is excluded. Maximum-horizon purge: 1000 ms. All scales/coefficients use train only; fixed ridge=1e-06. OBI is tested against own past return controls; lead-lag uses fixed leader returns and the same controls. VPIN predicts absolute future return against own volatility and trade-intensity controls. Primary OBI depth is 5, primary leader delay 50 ms, primary VPIN averages 20 completed volume buckets; preprocessing freezes bucket size from initial calibration. No horizon/depth/delay was selected from OOS.

Uncertainty uses 2000 bootstrap draws of entire 300-second UTC blocks, stratified by OOS day. Intervals are conditional, exploratory and do not establish regime robustness from a few days. P-values test paired MSE improvement, not IID correlation significance; Bonferroni includes all 21 planned primary signal/horizon cells. No significance inference is made from IC alone.

## Primary pooled OOS results

| Signal | h ms | OOS N | Raw feature IC | Incremental R² | 95% R² interval | Bonferroni p | Cadence supported |
| --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
| lead_d50 | 10 | 5,179,865 | 0.13471 | 0.00023929 | [0.0002294, 0.0002487] | 0.010495 | no |
| lead_d50 | 25 | 5,179,862 | 0.14881 | 0.017855 | [0.012395, 0.023283] | 0.010495 | no |
| lead_d50 | 50 | 5,179,862 | 0.22643 | 0.034152 | [0.0013683, 0.071169] | 0.48276 | no |
| lead_d50 | 100 | 5,179,859 | 0.20473 | 0.024382 | [-0.0031521, 0.055277] | 0.89205 | yes |
| lead_d50 | 250 | 5,179,850 | 0.12577 | 0.0072175 | [-0.0080082, 0.024556] | 1 | yes |
| lead_d50 | 500 | 5,179,835 | 0.1002 | 0.0043488 | [-0.0043311, 0.014375] | 1 | yes |
| lead_d50 | 1000 | 5,179,805 | 0.078869 | 0.0033956 | [-0.0014494, 0.0085559] | 1 | yes |
| obi5 | 10 | 5,183,421 | 0.069449 | 3.4735e-06 | [3.0965e-06, 3.9501e-06] | 0.010495 | no |
| obi5 | 25 | 5,183,418 | 0.10191 | 0.010228 | [0.0089101, 0.011766] | 0.010495 | no |
| obi5 | 50 | 5,183,418 | 0.091265 | 0.0074909 | [0.005967, 0.009499] | 0.010495 | no |
| obi5 | 100 | 5,183,415 | 0.12904 | 0.014988 | [0.011926, 0.019021] | 0.010495 | yes |
| obi5 | 250 | 5,183,406 | 0.14135 | 0.019738 | [0.015892, 0.024738] | 0.010495 | yes |
| obi5 | 500 | 5,183,391 | 0.14862 | 0.021715 | [0.017405, 0.027393] | 0.010495 | yes |
| obi5 | 1000 | 5,183,361 | 0.14691 | 0.021395 | [0.017267, 0.026852] | 0.010495 | yes |
| vpin | 10 | 5,183,313 | 0.012026 | 3.8256e-07 | [-3.8616e-07, 1.1922e-06] | 1 | no |
| vpin | 25 | 5,183,310 | -0.00095287 | -2.8117e-05 | [-0.00016278, 0.00011142] | 1 | no |
| vpin | 50 | 5,183,310 | 0.0040197 | -4.4625e-05 | [-0.00011632, 2.7956e-05] | 1 | no |
| vpin | 100 | 5,183,307 | 0.0055772 | -9.9012e-05 | [-0.00025857, 6.3256e-05] | 1 | yes |
| vpin | 250 | 5,183,298 | 0.0064954 | -0.00019564 | [-0.00045619, 9.8209e-05] | 1 | yes |
| vpin | 500 | 5,183,283 | 0.00678 | -0.00034939 | [-0.00078167, 0.00012984] | 1 | yes |
| vpin | 1000 | 5,183,253 | 0.0062532 | -0.00064738 | [-0.0013394, 0.00012938] | 1 | yes |

## Interpretation

4 of 12 cadence-supported primary cells have positive incremental OOS R² and a Bonferroni p-value below 0.05. This threshold is an exploratory archival result rather than external validation. Consult every cell, negative result, per-day sign and full sensitivity table; do not promote the best row into a strategy claim.

Only 4 cadence-supported primary cells also retain positive Bonferroni-significant paired improvement under the separately fixed 900-second block sensitivity. Neither block length was selected from results. More stable evidence requires agreement of both scales, not whichever produces the smaller p-value. Even 900 seconds can be shorter than the roughly 20-minute nominal VPIN history (actual volume-bucket durations vary). Long-range dependence and only three OOS days can still understate uncertainty; these remain conditional within-day diagnostics, not regime-robust inference.

VPIN is directionless and can primarily capture activity/volatility. It must not be described as a calibrated probability that a trade is informed. Leader results depend on assumed clock alignment and data availability delay. Basis/common-market movement, transport asymmetry, stale quotes and finite snapshot coverage can affect apparent lead-lag. Delay0/10/100 and OBI1/10/combined models are fixed sensitivities, not additional confirmed discoveries.

## Artifacts

- `fold_metrics.csv`: all chronological folds, targets and fixed models.
- `pooled_metrics.csv`: all OOS metrics, block intervals and multiplicity results.
- `coefficients.csv`: train means/scales/intercepts/coefficients for audit.
- `loss_blocks.csv`: paired error sums for each contiguous 300-second block.
- `robustness_900s.csv`: fixed coarser-block sensitivity from the same stored errors, no refit.
- `protocol.json`: exact models, input hashes, split/purge and inference settings.
- `predictive_power.png`, `oos_incremental_r2.png`, `fold_stability.png`.

## Methodology amendment: serial dependence (2026-12-10)

This is a post-audit inference amendment, not original preregistration. Forecasts, train/test splits and stored OOS losses are unchanged. No market data was downloaded and no model was refitted. Original independent-block intervals above are retained as historical outputs, not the preferred serial-dependence correction.

Newey-West Bartlett HAC uses the 300s loss blocks in their actual time order, 24 lags (2h) as the amendment primary bandwidth; fixed sensitivities 6/12/48 lags (30min/1h/4h) are all published. Lag pairs never cross UTC days or missing time intervals. For weighted mean theta=sum(S_i)/sum(n_i), scores are S_i-theta*n_i; covariance sums lagged score cross-products with weights 1-k/(L+1), multiplied by B/(B-1), then divided by total-count squared. This preserves sample weights. Relative MSE-reduction intervals use the joint covariance and delta method.

95% intervals are asymptotic normal. The two-sided p-value tests equal full/control expected MSE (paired improvement=0), not the trivial null MSE=0 and not trading profit. Bonferroni 21 remains the primary multiplicity correction. Full and control MSE intervals, paired-difference intervals and bandwidth sensitivities are in `hac_metrics.csv`. Units of MSE/difference are bp².

| Signal at 1s | Model MSE [95% HAC CI], bp² | Paired improvement [95% HAC CI], bp² | Relative reduction [95% HAC CI] | Equal-MSE p / Bonferroni 21 |
| --- | --- | --- | --- | --- |
| lead_d50 | 2.908408 [1.371689, 4.445126] | 0.009909 [-0.009186, 0.029005] | 0.3396% [-0.4141%, 1.0932%] | 0.309 / 1 |
| obi5 | 2.854142 [1.334606, 4.373678] | 0.062399 [0.049922, 0.074876] | 2.1395% [1.2084%, 3.0706%] | 1.1e-22 / 2.32e-21 |
| vpin | 2.010616 [0.994157, 3.027075] | -0.001301 [-0.004537, 0.001935] | -0.0647% [-0.2010%, 0.0716%] | 0.431 / 1 |

A fixed-seed 1000-run stationary AR(1) rho 0.8 simulation gives empirical 95% coverage 45.1% for IID standard errors versus 91.6% for this HAC configuration. Thus correction improves the diagnostic but still undercovers nominal 95% (type-I rate 8.4%); it is not proof of calibrated real-data p-values. Three OOS days, fixed fitted forecasts, intraday nonstationarity and longer dependence remain unresolved. The very small asymptotic OBI p-value must not be interpreted as regime-level certainty. No bandwidth was chosen for the smallest observed p-value.

OBI5 paired improvement remains positive at 1s under all four HAC bandwidths; primary lead50 and VPIN do not establish incremental value. The original effect estimate remains 2.13948% relative MSE reduction, not 2.13948 bp expected trading return.

## Maker economics and intended signal role

OBI5 is exclusively a reservation-price/quote-skew input to inventory-aware market making. It is not a taker-entry trigger. Illustrative structure: reservation price = mid + bounded OBI forecast skew - inventory penalty; quote width, post-only enforcement, risk limits and cancellation/hedge costs require Sprint 3 execution simulation. No order placement or calibrated strategy is implemented here.

For equal base quantity, actual fee-only cash is q*[P_sell*(1-f_sell)-P_buy*(1+f_buy)]. Thus gross buy-to-sell break-even is P_sell/P_buy >= (1+f_buy)/(1-f_sell). Fees are decimals, negative for rebates. Add adverse selection, cancellation/hedging, slippage, funding and inventory costs to obtain actual break-even. For a stable reference mid and symmetric maker legs this is approximately full captured spread >=2*maker_fee + other cycle costs. It is a full-cycle spread requirement, not a per-side half-spread.

| Scenario | Maker fee/fill, bps | Fee-only gross break-even, bps/cycle | Move at reference 46435.95 USDT/BTC |
| --- | ---: | ---: | ---: |
| VIP0 maker/maker | 2.00 | 4.000800 | 18.578096 USDT |
| Eligible zero-maker Pro 5/6 scenario | 0.00 | 0.000000 | 0.000000 USDT |
| MM1 Group 1 | -0.20 | -0.399992 | -1.857401 USDT |
| MM2 Group 1 | -0.35 | -0.699976 | -3.250403 USDT |
| MM3 Group 1 | -0.50 | -0.999950 | -4.643363 USDT |

VIP0 maker 0.0200%=2bps and taker 0.0550%=5.5bps are published base perpetual rates ([Bybit fee schedule](https://www.bybit.com/en/help-center/article/Trading-Fee-Structure)). The zero-maker scenario is eligibility-dependent: the published G1 schedule lists Pro 5/6 at 0% maker, not every Pro tier ([Pro program](https://www.bybitglobal.com/en/help-center/article/Benefits-of-the-Pro-Program)). BTCUSDT Group 1 published MM1/2/3 rebates are respectively -0.0020%/-0.0035%/-0.0050%, i.e. -0.20/-0.35/-0.50bps/fill ([MM program](https://www.bybit.com/en/help-center/article/Introduction-to-the-Market-Maker-Incentive-Program)).

These are public scenarios checked 2026-12-10, not authenticated account eligibility or reconstructed January 2024 terms. Region/account terms and MM qualification must be frozen before an executable backtest. A negative fee-only threshold is a rebate allowance for losses, not guaranteed profit. At zero maker fee, adverse selection and inventory costs still require compensation. VIP0 illustrative maker/taker and taker/taker cycle costs are about 7.5/11 bps before other costs; zero-maker plus emergency taker exit still pays its taker fee.

No MSE/RMSE decrease is subtracted from fees. The audited full-model maximum absolute prediction 3.09145 bps is below the VIP0 fee-only maker/maker cycle threshold, but this neither prices fill-conditioned spread capture nor proves/rejects MM viability. Economic P1 is narrowed to the skew hypothesis; net PnL remains unestablished.

## Timestamp limitation acceptance and staged validation

S2-004 is an accepted archival-data limitation, not a discovered computational future join. It applies to OBI as well as lead-lag. Sprint 3 must prespecify 5/10/15 ms availability/processing-delay scenarios for target OBI and leader inputs, plus entry/cancel/ack latency and fill sensitivity, without selecting a delay on these OOS results. Simulation tests assumed latency robustness; it cannot establish true historical receipt order, undo 100 ms source batching or restore missing receive timestamps. Sprint 4 must capture live receive/decision/send/ack timestamps on a monitored monotonic clock, track cross-venue clock uncertainty and validate on independent periods.

Disposition: S2-006 correction implemented, nominal calibration/longer-period evidence remains open; S2-009 fee-only screen and skew restriction implemented, net execution economics deferred to Sprint 3; S2-004 known limitation accepted with Sprint 3 simulation and Sprint 4 empirical closure; S2-010 current fee scenarios documented, historical filters/actual fee eligibility still open. S2-011 recorded-asof measurement limits remain: for the audited 1s OBI sample actual selected-publication separation has median 1000 ms, p01 996 ms, p99 1004 ms, range599–1201ms, with median quote ages 53 ms. None is repaired by future backfill.

Reproduce amendment offline: `.venv/bin/python -m research.hac_review` and `.venv/bin/python -m research.fee_review`. Inference metadata and simulation outcome: `hac_method.json`. Original report snapshot: `report_before_methodology_2026-12-10.md`.
