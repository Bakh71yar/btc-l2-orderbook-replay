# Sprint 2: archival microstructure predictive study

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
