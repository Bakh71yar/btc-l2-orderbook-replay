# Special Bot

A C++20 research core for a future microstructure market-making and lead-lag
experiment. Sprint 1 implements fixed-point L2 reconstruction and bounded SPSC,
with deterministic correctness tests and measured microbenchmarks. No live
trading, execution simulator, or demonstrated alpha exists yet.

## Build and test

Requirements: CMake >= 3.20, GCC/Clang with C++20, standard library and threads.
Catch2 3.8.1 is vendored with its license; building needs no network.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j 4
ctest --test-dir build --output-on-failure
./build/specialbot_tests --reporter compact --rng-seed 388
./build/latency_bench --samples 200000
```

Project targets use `-std=c++20 -O3 -march=native -Wall -Wextra -Wpedantic -Werror`.
Use `-DSPECIALBOT_NATIVE=OFF` for binaries that must run on other host CPUs.
Benchmark stdout is CSV; stderr records metadata. The separate third-party
Catch2 runner does not inherit strict project warnings.

```sh
cmake -S . -B build-asan -DCMAKE_BUILD_TYPE=Release -DSPECIALBOT_ASAN_UBSAN=ON
cmake --build build-asan --target specialbot_tests -j 4
ctest --test-dir build-asan --output-on-failure
cmake -S . -B build-tsan -DCMAKE_BUILD_TYPE=Release -DSPECIALBOT_TSAN=ON
cmake --build build-tsan --target specialbot_tests -j 4
ctest --test-dir build-tsan --output-on-failure
```

ASan/UBSan and TSan require separate builds. Performance comes exclusively from
unsanitized release builds after compilation/tests finish.

## Contracts

- `L2Book<N>` has two fixed sorted banks, stores price/size in `int64_t`, validates
  whole events and fails closed on gaps, invalid data or capacity exhaustion.
- `DepthEvent<M>` is a complete normalized event with inline replacement levels;
  its capacity is not permission to truncate a larger venue event.
- `SpscRing<T,N>` has N usable slots, one producer/consumer, acquire/release
  synchronization and a target lock-free requirement. It never silently overwrites.
- Snapshot loading restores the core after a gap. Automatic REST recovery,
  snapshot coverage tracking and transport-loss propagation need a future adapter.

See [architecture](ARCHITECTURE.md), [research](docs/RESEARCH.md),
[verified results](PROJECT_STATE.md), [audit](AUDIT_LOG.md), and
[review brief](RESEARCH_BRIEF.md). Raw results are in `results/sprint1/`.
