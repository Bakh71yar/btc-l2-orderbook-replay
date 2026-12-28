# Special Bot

**Offline market-microstructure research and simulation. This is not a live
trading bot:** there is no WebSocket/REST client, exchange account integration or
order gateway, and no claim of a deployable or profitable strategy.

The repository contains two separate parts:

- **C++20 core** - a fixed-point (`int64_t`) L2 order book, a lock-free SPSC ring
  and a recovery layer that withholds quotes after sequence gaps, stale data or
  insufficient snapshot coverage. Exercised by tests and microbenchmarks.
- **Python research** - a purged walk-forward study of order-book imbalance on four
  days of public BTCUSDT data, and a deterministic maker replay with modeled
  latency, queue position, fees and reconciled PnL attribution.

The Python replay does not run on the C++ core; they are independent implementations.

## Verification status

Checked on 2026-12-28 from clean clones: macOS 15.0 arm64 (Apple M3), Apple clang
15.0.0, CMake 4.5.0, Python 3.12.14.

| Re-verified | Result |
| --- | --- |
| C++ Release | 61 test cases / 1,279,873 assertions passed |
| C++ ASan + UBSan | Same suite passed, plus the sanitizer negative control |
| C++ TSan | Same suite passed |
| Python, fresh environment from `research/requirements.lock` | 130 tests passed |

[CI](.github/workflows/ci.yml) on Ubuntu 24.04 passed all four jobs: C++ Release,
ASan+UBSan and TSan with GCC 13.3.0, and the locked Python 3.12 suite. The first green
run was on commit [`ee4c706`](https://github.com/Bakh71yar/btc-l2-orderbook-replay/commit/ee4c706492c97c16344c48603c86cc0831b1a644).

**Not re-run on that date:**

- Latency benchmarks: figures in `PROJECT_STATE.md` are archived measurements.
- PnL replay: figures in `results/` and the brief are archived outputs.

## Research result

At the fixed 1 s horizon, five-level imbalance reduced out-of-sample MSE by about
2.1% relative to an own-return control. In the replay at 10 ms per latency component
and a 2 bp maker fee, the imbalance-skewed strategy still **lost** 32.74 USDT, versus
83.41 USDT for the inventory-only baseline (one-lot orders, three days). Positive
results appear only under zero-fee or rebate assumptions.

## Limitations

- **Data resolution:** the archived L2 feed updates about every 100 ms, while the
  replay models 5/10/15 ms delays. Book changes and true queue position between
  updates are unobserved, so differences between those delays are model sensitivity,
  not evidence about real latency.
- **Queue proxy:** FIFO position is estimated from displayed depth (2x at arrival,
  advanced only by exact-price opposite trades). It is not calibrated to live fills
  and is not a lower bound on PnL. Market impact is not modeled.
- **Fees and funding:** maker fees from 2 bp to a -0.5 bp rebate are scenarios.
  Account eligibility and January 2024 terms are unverified, and one-lot rebate
  results are hypothetical. Funding is a stress charge, not historical funding.
- **Sample:** three out-of-sample days, already inspected during development. There
  is no independent strategy holdout, and Sharpe-type ratios are descriptive only.
- **Timing:** archives have no observed receive timestamps; cross-exchange lead-lag
  is not established.

## Data and reproduction

Raw exchange archives (Bybit, Binance) are **not included or redistributed**. The
manifest records their sizes and hashes; [research/README.md](research/README.md)
gives download and study steps. Derived results such as simulated fills are included.
The test suites need no market data.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r research/requirements.lock
.venv/bin/python -m pytest tests_python -q
```

With the archives and prepared caches in place, run a replay into a new directory
(existing outputs are never overwritten):

```sh
.venv/bin/python -m research.backtest --output results/my_replay
```

Reporting and verification steps are in the
[execution contract](research/SPRINT3.md). Recorded outputs:
[prediction study](results/sprint2/report.md), [one-lot replay](results/sprint3/report.md),
[ten-lot replay](results/sprint3_size10/report.md) and the
[pre-correction archive](results/sprint3_original_0a08a21/report.md).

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
[research brief](RESEARCH_BRIEF.md). Historical Sprint 1 results are preserved in
`results/sprint1/`; the state document identifies the current measurement archive.

## Provenance and license

Implementation was carried out with an AI coding agent under the author's
specification, architectural constraints, code review and verification.

Three `text_precheck.json` files in `results/` keep the brief's former filename so
that their recorded SHA-256 checksums remain valid.

Commit IDs cited in the documents and in `results/` refer to the original development
history. The published history was rewritten to clean up metadata, preserving commit
order, dates and messages, so those IDs do not resolve there.

Original code is under the [MIT License](LICENSE). Vendored Catch2 3.8.1 remains under
its own [Boost Software License 1.0](third_party/catch2/LICENSE.txt).
