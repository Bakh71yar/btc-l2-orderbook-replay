# P1 fix verification and new latency record

Recorded 2026-12-08. Base audit commit: `66d0baa`. Actual source hashes in
`environment.json` identify the fixed code independently of the pre-fix base hash.

## Implemented acceptance criteria

- A-001: generation/session/request-stamped snapshots, same-domain rollback floor,
  genuine explicit sequence reset, bounded bootstrap/replay, automatic retry
  requests/deadlines, and fresh advancing diff required before quote authorization.
- A-002: full-ring loss and disconnect health outside the ring; consumer-only
  invalidation; local-clock/freshness checks including terminal loss, feed silence,
  stale backlog and nonadvancing deltas. A future gateway must revalidate tokens.
- A-003: immutable finite-prefix coverage boundaries and multi-level decision
  depth gate; new deeper keys cannot certify unchanged unknown depth.
- A-004: fatal UBSan compile policy and a wrapper that requires intentional
  negative-control failure even with recoverable runtime settings.

No HTTP/WebSocket client or order gateway was added. Snapshot I/O is an explicit
off-thread request/response contract, driven by the owner recovery state machine.
The low-level L2 primitive is not a quoting authorization interface.

## Build/test evidence

Fresh `build-fixes`, `build-fixes-asan` and `build-fixes-tsan` directories were
configured and compiled with C++20/O3/native/Wall/Wextra/Wpedantic/Werror.
`release_ctest.log`, `asan_ubsan_ctest.log`, and `tsan_ctest.log` archive executed
test outputs after final production/test source changes. 61 cases / 1,279,873
assertions passed in each project suite; direct release invocation used seed 388.
ASan CTest also ran the separate UBSan negative-control wrapper (exit 1 expected).
The third-party Catch2 runner is uninstrumented; project code is instrumented.

## Benchmark evidence

```sh
python3 scripts/run_benchmarks.py --build build-fixes --output results/fixes_2026-12-08 --runs 3 --samples 200000 --timeout 30
```

The command was executed only after all task compilation/tests completed. To
repeat, choose a new output directory; overwriting evidence is refused.
All three processes exited 0. `run_01.csv` is canonical by run order, not best
latency. CSVs are percentile/min/max/checksum summaries, not individual samples.
Matching checksums and ordered quantiles were verified by the runner. Original
seven workloads are preserved; the eighth measures same-thread publication,
guarded owner processing and quote retrieval, including epoch/sequence/time/depth
checks. The guarded case does not measure concurrent backlog or network latency.

Each workload uses 20k warmup; N=200k except RTT N=100k. Observed positive clock
step 41 ns, overhead included. Zero local-pair median is below resolution. No CPU
pinning, DVFS/thermal control or background-load guarantee. First L2 single-update
p99.9 is 1208 ns; later runs 250/417 ns. This variance is preserved without attributing
it to a source regression or selecting a cleaner run. Guarded p99.9 is 541-542 ns.

Remaining evidence gaps A-005..008 are not closed by this measurement. External
timeout mitigates A-009 for the runner; direct standalone loops remain unbounded.
