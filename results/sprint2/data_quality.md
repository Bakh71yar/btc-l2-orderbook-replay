# Dataset quality and time-resolution record

Raw archive acquisition: 16 verified files, 2,892,998,014 bytes. Binance official SHA checksums matched; all files passed streaming ZIP/gzip CRC during acquisition. Per-file provenance is in data/manifest.json. Four transient HEAD/DNS errors were retried without changing the planned dates/products.

| UTC archive date | Bybit L2 messages | Bybit trades | Binance BBO updates | Binance trades | Grid anchors | OBI missing % | 1s label missing % | Max L2 gap ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2024-01-08 | 863,979 | 2,391,688 | 19,245,805 | 5,552,927 | 1,655,997 | 0.00036 | 0.00399 | 600 |
| 2024-01-09 | 863,872 | 2,710,998 | 22,767,271 | 5,975,796 | 1,728,000 | 0.01296 | 0.01528 | 5705 |
| 2024-01-10 | 863,994 | 3,254,721 | 27,295,396 | 7,930,762 | 1,728,000 | 0.00127 | 0.00127 | 204 |
| 2024-01-11 | 863,857 | 2,839,224 | 33,466,411 | 8,147,634 | 1,728,000 | 0.01510 | 0.01626 | 12430 |

All observed L2 records passed the declared native-window structural checks. This is not a claim of uninterrupted wall-clock coverage: timestamp gaps, initial prefixes, recovery segments, stale observations and unavailable future labels are masked separately.

Each source day starts near 00:00:01.073 UTC and includes the following boundary snapshot near the next day's same offset. These overlapping boundary records do not become random train/test samples; grids are split by UTC day and the maximum one-second training-label horizon is purged before OOS.

The observed positive publication-gap median is 100 ms and p99 is 104 ms on every day. Native-window coverage follows the explicitly declared Bybit feed contract, not arbitrary widening of a generic finite REST snapshot. See research/coverage_policy_note.md.

## Held-feed zero-return fractions

| Date | 10ms zero % | 25ms zero % | 50ms zero % | 100ms zero % | 1000ms zero % |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2024-01-08 | 99.99855 | 95.68215 | 94.26089 | 88.52272 | 54.28988 |
| 2024-01-09 | 99.99907 | 95.10596 | 93.64581 | 87.29254 | 53.50111 |
| 2024-01-10 | 99.99878 | 92.74840 | 90.64438 | 81.29016 | 43.77272 |
| 2024-01-11 | 93.49392 | 92.49244 | 92.16559 | 84.33130 | 48.55940 |

The near-total zeros at 10ms are a measurement-resolution/phase artifact of this published book, not evidence that the underlying matching engine never moves within 10ms. Below-cadence cells are diagnostics only. No interpolation or first-quote-after-horizon backfill was used.

## Calibration and availability

Fixed VPIN bucket volume: 78.498283333333 BTC, from the first UTC hour of the first day divided by 60. Calibration and assumed publication delay are excluded; 20 completed buckets are required before a VPIN value is available.

Bybit ts and Binance event_time are exchange publication times, trades use execution time plus a declared 100 ms assumption, and all feature lookups are strictly past. No local observer receive times or independently verified cross-venue clock synchronization exist. Consequently the run establishes computational chronology under declared assumptions, not fully proven physical causality or tradability.
