# Independent Sprint 3 execution audit

Recorded 2026-12-10 (Europe/Berlin), audited study commit `0a08a21`.
The engine still matches pre-PnL freeze `a06100b`; no original execution, result
or forecast file was changed. [AUDIT_LOG.md](../../AUDIT_LOG.md), independent
Sprint 3 audit, records S3-006..011: one P1, three P2 and two P3 findings.

## Reproduce from repository root

The existing project environment and ignored local caches/raw data are needed.
These commands do not call the full three-day replay or write results/sprint3.

```sh
.venv/bin/python -m pytest -q tests_python
.venv/bin/python results/sprint3_audit_2026-12-10/reconcile.py
PYTHONPATH=. .venv/bin/python results/sprint3_audit_2026-12-10/ack_freshness_probe.py
PYTHONPATH=. .venv/bin/python results/sprint3_audit_2026-12-10/terminal_tie_probe.py
PYTHONPATH=. .venv/bin/python results/sprint3_audit_2026-12-10/timestamp_age_probe.py
PYTHONPATH=. .venv/bin/python results/sprint3_audit_2026-12-10/raw_publication_lag_probe.py
```

The project suite passed **97 tests** in this audit. `reconcile.py` writes
`reconciliation.json`; other programs print the captured corresponding JSON
files. The raw publication-lag probe prints JSONL; its captured lines are stored
as the array `raw_publication_lag.json`.

## Counterexamples and timestamp evidence

- `ack_freshness_probe.py/json` drives the actual Bot methods. With a 500ms age
  limit, fill ACK at 511ms creates a replacement arriving at 521ms using publication
  t=0. The last fresh timer decision was 400ms; the next is 600ms. This reproduces
  S3-006 without modifying the engine.
- `terminal_tie_probe.py/json` runs the complete engine on a six-second synthetic
  stream using mocked input providers. A snapshot at terminal 5900ms changes best
  bid 100 -> 200 ticks; liquidation sees 100. Input-validation mocks isolate event
  ordering, not real archive integrity. Its temporary output is deleted; the
  persisted JSON captures which book each bot used. This reproduces S3-007.
- `timestamp_age_probe.py/json` checks every actual 200ms timer time against the
  original cached ts/cts arrays and the strict feed-arrival-before-timer rule.
  Jan09 has two publication-fresh/matching-stale decision times for each delay,
  Jan10/11 none. Both strategy policies share the observation gate: twelve bot
  decisions total, excluding the determinism shadow. This is a gate diagnostic,
  not a reconstruction of order submissions or their numerical PnL impact.
- `raw_publication_lag_probe.py` streams only through raw line 229411 to inspect
  the outlier's neighbors. Line 229408 is a real delta with 37 bid / 57 ask updates,
  cts 1704781349434 and ts 1704781353373: 3939ms publication lag. This is not a
  quiet heartbeat. At timer 1704781353400000us the two ages are 27ms/3966ms.

All three original days have zero public book/trade ties exactly at terminal,
so the terminal fixture does not establish a saved-result pricing error. No full
replay with repaired guards was performed; original PnL remains conditional and
no corrected-result estimate is reported.

## Independent accounting reconciliation

`reconcile.py/json` checks 14 source fingerprints, 14 recorded input/cache
fingerprints and 45 original artifact fingerprints; all match. It independently
reconstructs the following for 18 ledgers / 32,620 fills:

- Position and cash from signed lots and integer execution prices.
- Fill-time and clipped one-second markout mids by cached cts-asof lookup.
- Every spread/adverse/drift component, not only their telescoping sum.
- Minute cash and inventory marks, and absolute-position funding stress at 08/16 UTC.
- Positive fees/negative rebates and net PnL for 90 daily/30 aggregate scenarios.
- Daily and aggregate marked-minute drawdown, descriptive Sharpe and Sortino.

Fill/markout/component, cash/mark and funding residuals are zero. Maximum fee/net
residual is 3.56e-15 USDT; risk-statistic residual is 4.27e-14. Markout indices are
nonnegative and the largest selected markout age is 111.5ms. This validates the
saved accounting under the declared convention, not actual FIFO or market impact.
Raw books were not independently rebuilt to obtain these cache-based comparisons.

## Fee applicability

`fee_reference_check.json` records the public references accessed on the audit
date: [base rates](https://www.bybit.com/en/help-center/article/Trading-Fee-Structure),
[MM program](https://www.bybit.com/en/help-center/article/Introduction-to-the-Market-Maker-Incentive-Program),
and [current BTCUSDT instrument](https://api.bybit.com/v5/market/instruments-info?category=linear&symbol=BTCUSDT).
The published MM order-size criterion is at least 10x the instrument minimum:
current 0.001 BTC minimum implies 0.01 BTC; replay size is 0.001 BTC. The MM page
describes a noncompliance notification; automatic denial of a rebate per fill
was not established. No account agreement/exception was inspected. Negative-fee
repricing is arithmetic, not proof of program compliance. The zero-maker Pro
source could not be refreshed and remains a configured hypothetical scenario.
None of these current references certifies January 2024 fee/filter history.

## Scope limits

The existing restrictive queue proxy, constant component delays, zero computation
time, three inspected days, funding scenario, minute-risk sampling, missing
historical terms and private-stream/request mechanics remain disclosed limits.
No C++ build/benchmark, live account action, download or parameter selection was
performed. Heuristic/manual text inspection of ten execution/report/state files
found no task-redirecting instruction; arbitrary obfuscation, binary content and
all external page layers were not exhaustively examined.

`SHA256SUMS` fingerprints this audit's own evidence; original frozen artifacts
remain separately fingerprinted in results/sprint3/verification.json.
