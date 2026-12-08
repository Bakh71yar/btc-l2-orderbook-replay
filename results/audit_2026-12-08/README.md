# Skeptical engineering audit evidence

Recorded 2026-12-08 (Europe/Berlin), production source at commit `473592f`.
Documentation/evidence changed during the audit; production code did not.
Finding priorities and acceptance criteria are in [AUDIT_LOG.md](../../AUDIT_LOG.md).

## Verification

`verification.json` records observed suite outcomes, source/binary identity,
hardware readback and probe commands. Release, ASan/UBSan and TSan builds were
checked with `cmake --build`; Ninja reported no work. Each suite then passed
26 cases / 1,279,461 assertions with seed 388. ASan/UBSan ran with
`UBSAN_OPTIONS=halt_on_error=1`. These are current executions of existing matching
builds, not claims that a clean rebuild was performed during this audit.

```sh
cmake --build build --parallel 4
./build/specialbot_tests --reporter compact --rng-seed 388
cmake --build build-asan --target specialbot_tests --parallel 4
UBSAN_OPTIONS=halt_on_error=1 ./build-asan/specialbot_tests --reporter compact --rng-seed 388
cmake --build build-tsan --target specialbot_tests --parallel 4
./build-tsan/specialbot_tests --reporter compact --rng-seed 388
```

The three vendored Catch2 checksums and all nine archived first-party source
hashes matched. The release benchmark binary also matched its archived SHA-256.
Read-only hardware query returned 128-byte cache lines, Mac15,12, Apple M3.

## Boundary and layout probes

`book_probe.cpp` reproduces permissive snapshot rollback, terminal queue loss and
the absence of timestamp validation. These are currently deferred adapter
obligations, not violations of the low-level book contract. Output: `book_probe.log`.

`spsc_probe.cpp` checks actual layout and seeds both cursors at `UINT64_MAX-1` to
exercise fill/full/FIFO/empty across unsigned rollover. Output: `spsc_probe.log`.
Its `private` access macro is an audit-only inspection mechanism in a standalone
translation unit, never linked into the project. Its compile flags follow the
required C++20/O3/native/Wall/Wextra/Werror set; `-Wpedantic` is deliberately absent
because Clang diagnoses the keyword macro under that additional flag. Production
targets keep `-Wpedantic -Werror` unchanged. The seeded single-thread check does
not replace the concurrent stress test or provide a formal concurrency proof.

From the repository root:

```sh
c++ -std=c++20 -O3 -march=native -Wall -Wextra -Werror -Iinclude results/audit_2026-12-08/book_probe.cpp -o /tmp/specialbot-book-audit
/tmp/specialbot-book-audit
c++ -std=c++20 -O3 -march=native -Wall -Wextra -Werror -Iinclude results/audit_2026-12-08/spsc_probe.cpp -o /tmp/specialbot-spsc-audit
/tmp/specialbot-spsc-audit
```

## UBSan gate negative control

`ubsan_control.cpp` deliberately executes signed overflow. It is not a project
test and must not be added to the production test suite as a passing case.
`ubsan_default_ctest.log` captures its diagnostic and a successful default CTest
exit. `ubsan_halt_on_error.log` records rejection of that same binary with fatal
UBSan (subprocess return -6 on this host). `ubsan_control.cmake.txt` is the exact
temporary configuration used; `ubsan_control/CMakeLists.txt` is a portable copy
with the same compiler/linker flags and relative source location.

```sh
audit_control_build="$(mktemp -d /tmp/specialbot-ubsan-control.XXXXXX)"
cmake -S results/audit_2026-12-08/ubsan_control -B "$audit_control_build"
cmake --build "$audit_control_build"
env -u UBSAN_OPTIONS ctest --test-dir "$audit_control_build" --verbose
UBSAN_OPTIONS=halt_on_error=1 "$audit_control_build/ubsan_control"
```

The first test run intentionally passes despite reporting overflow. The last
command is expected to abort with a nonzero exit; that is the successful negative
control. No UB report was observed in the actual Special Bot suites.

## Separate latency rerun

`latency.csv` and `latency.metadata.txt` record one unsanitized release invocation
of `./build/latency_bench --samples 200000`, after builds, tests and probe
compilation completed, under a 30-second external timeout. All seven workload
checksums match Sprint 1. No historical canonical file was replaced. Threads
were unpinned; background host load, frequency and thermals were uncontrolled.
This rerun still retains aggregates rather than individual durations (A-008).
The 41 ns positive clock step leaves the local-pair median unresolved. The RTT
p99.9 of 709 ns illustrates variation, not a proven source performance change.

Injection precheck covered 16 original first-party text files via the supplied
heuristic scanner and manual review. No task-redirecting instruction was found;
text inspection cannot prove absence of all obfuscated or binary instructions.
