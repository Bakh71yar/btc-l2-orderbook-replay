# Special Bot

A C++20 research core for a future microstructure market-making and lead-lag
experiment. The fixed-point L2/SPSC core now has a guarded feed integration:
generation-aware loss handling, bounded snapshot recovery, freshness checks and
enforced decision-depth coverage. Deterministic tests and release microbenchmarks
exercise these contracts. No live HTTP/WebSocket client, trading gateway,
or demonstrated deployable alpha exists yet.

Sprint 2 adds real BTCUSDT archive research on Bybit/Binance for four consecutive
days, with past-only features, purged expanding-window OOS evaluation and locked
model choices. See [research reproduction](research/README.md),
[actual results](results/sprint2/report.md) and [data quality](results/sprint2/data_quality.md).
The recorded L2 feed is about 100 ms cadence; subcadence labels and unavailable
observer receive times limit interpretation. Prediction evidence is not PnL.

Sprint 3 adds deterministic offline Python maker replay with integer principal,
OBI5 quote skew, delayed order lifecycle, a restrictive L2 FIFO proxy and five
maker-fee scenarios. Post-audit fixes enforce send-time freshness on all ACK paths,
separate publication/matching/receive clocks and consistent terminal event ordering.
130 Python tests passed, including repeated replay, partial execution and verifier
negative controls. Existing three-day samples are strategy development, not new
independent strategy validation.

One-lot negative-fee results are hypothetical: 0.001 BTC is below the current
published MM order-size criterion. A separately frozen 0.010 BTC experiment models
partial fills and meets sizing only; account/historical fee entitlement is not
verified. See [execution contract](research/SPRINT3.md),
[corrected report](results/sprint3/report.md), [size experiment](results/sprint3_size10/report.md)
and [preserved original results](results/sprint3_original_0a08a21/report.md).

```sh
.venv/bin/python -m pytest tests_python -q
.venv/bin/python -m research.backtest
.venv/bin/python -m research.backtest --protocol research/sprint3_size10_protocol.json --output results/sprint3_size10
MPLCONFIGDIR=data/cache/matplotlib .venv/bin/python -m research.backtest_report
MPLCONFIGDIR=data/cache/matplotlib .venv/bin/python -m research.backtest_report --output results/sprint3_size10
.venv/bin/python -m research.backtest_verify
.venv/bin/python -m research.backtest_verify --output results/sprint3_size10
```

Replay uses existing local archives/caches and frozen Sprint 2 coefficients; it
never downloads market data. It refuses to overwrite an existing daily/metadata
output: choose a new output directory for another run. Report/verification refresh
their derived summaries and fingerprints. Verification independently checks source
mid lookups, attribution and equity/funding paths; archived tests.log supplies its
test evidence. For a fresh directory, provide actual --tests-log/--replay-log paths
as documented in research/SPRINT3.md.

## Build and test

Requirements: CMake >= 3.20, GCC/Clang with C++20, standard library and threads.
Catch2 3.8.1 is vendored with its license; building needs no network.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 4
ctest --test-dir build --output-on-failure
./build/specialbot_tests --reporter compact --rng-seed 388
```

Project targets use `-std=c++20 -O3 -march=native -Wall -Wextra -Wpedantic -Werror`.
Use `-DSPECIALBOT_NATIVE=OFF` for binaries that must run on other host CPUs.
Benchmark stdout is CSV; stderr records metadata. The separate third-party
Catch2 runner does not inherit strict project warnings.

```sh
cmake -S . -B build-asan -DCMAKE_BUILD_TYPE=Release -DSPECIALBOT_ASAN_UBSAN=ON
cmake --build build-asan -j 4
ctest --test-dir build-asan --output-on-failure
cmake -S . -B build-tsan -DCMAKE_BUILD_TYPE=Release -DSPECIALBOT_TSAN=ON
cmake --build build-tsan --target specialbot_tests -j 4
ctest --test-dir build-tsan --output-on-failure
```

ASan/UBSan and TSan require separate builds. Performance comes exclusively from
unsanitized release builds after compilation/tests finish. ASan/UBSan compilation
uses `-fno-sanitize-recover=all`. Its separate negative-control executable must
emit the expected signed-overflow diagnostic and fail, even with a recovering
UBSan environment; the CTest wrapper fails if either condition is missing.
Building all ASan targets above includes this control before CTest runs.

## Record benchmarks

```sh
cmake -S . -B build-fixes -DCMAKE_BUILD_TYPE=Release
cmake --build build-fixes -j 4
python3 scripts/run_benchmarks.py --build build-fixes --output results/measurement_example --runs 3 --samples 200000 --timeout 30
```

Choose an unused output directory before running the command. The recorder refuses to
overwrite existing evidence, applies an external timeout to each process and
archives nonzero/timeout outcomes. It stores eight CSV workload summaries plus
metadata and source/binary fingerprints. The original seven L2/SPSC scenarios
remain; the eighth times same-thread channel publication, owner application and
guarded quote retrieval. It includes health, sequence, timestamp and coverage
checks, but does not measure inter-thread queueing or live tick-to-trade latency.
Individual ordered duration samples are not archived. The observed timer step,
timer overhead and uncontrolled scheduling remain material limits.

## Contracts

- `L2Book<N>` has two fixed sorted banks, stores price/size in `int64_t`, validates
  whole events and fails closed on gaps, invalid data or capacity exhaustion.
- `DepthEvent<M>` is a complete normalized event with inline replacement levels;
  its capacity is not permission to truncate a larger venue event.
- `SpscRing<T,N>` has N usable slots, one producer/consumer, acquire/release
  synchronization and a target lock-free requirement. It never silently overwrites.
- `FeedChannel<M,N>` adds one coherent atomic session/generation/connection stamp.
  Failed publication and disconnect are observable out of band even with a full
  ring. Only the producer changes transport health; only the consumer owns a book.
- `RecoveringBook` is the quote authority. Use it with `FeedChannel` rather than
  treating raw `L2Book::synchronized()` or best-price access as authorization.
  `snapshot_request()` yields a generation-tagged request for external I/O; the
  owner accepts only its current response, bounds retries/bootstrap storage and
  requires a fresh advancing diff before quotes become available.
- `SnapshotCoverage` derives immutable finite-prefix price boundaries. Both sides
  must retain the configured decision depth inside those boundaries; deeper
  updates cannot expand certified coverage. Coverage exhaustion triggers recovery.
- Supply positive `now_ns` and receive timestamps from the same local monotonic
  clock. Quote retrieval pumps the owner and enforces maximum age, including
  silence/backlog. A snapshot alone cannot open the quote gate. Recheck stamped
  `GuardedQuotes` with `current()` immediately before a future gateway submits it.

Ordinary reconnect preserves the sequence domain and its rollback floor. Explicit
`begin_session(true)` is reserved for a verified sequence-domain reset. HTTP and
WebSocket transport, snapshot parsing and actual I/O servicing of requests are
not implemented; the recovery coordinator does not itself fetch REST responses.

See [architecture](ARCHITECTURE.md), [research](docs/RESEARCH.md),
[verified results](PROJECT_STATE.md), [audit](AUDIT_LOG.md), and
[review brief](RESEARCH_BRIEF.md). Historical Sprint 1 results are preserved in
`results/sprint1/`; the state document identifies the current measurement archive.
