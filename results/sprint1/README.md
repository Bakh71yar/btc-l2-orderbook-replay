# Sprint 1 measurement record

Recorded 2026-12-08. `run_01.csv` is the canonical first repetition; runs 02/03
are retained without choosing the best. These are per-run percentile summaries,
not individual duration dumps. Each CSV also records min/max and result checksum.
All three runs have matching workload checksums.

Command: `./build/latency_bench --samples 200000`. Release only; no task build/test
process overlapped the recorded runs. Metadata records 20k warmups per case,
timer period, observed positive step, payload, depth and absence of affinity.
`environment.json` archives hardware, exact compile commands and source/binary
SHA-256 fingerprints. The binary itself is not versioned; `-march=native` rebuilds
for the host. A fingerprint is not a cross-host performance guarantee.

Percentiles use nearest rank `ceil(p*N)-1` in the sorted sample vector. Each L2
sample times a complete batch (staging copy, validation and commit included).
SPSC local case times a push/pop pair in one thread. Cross-thread case times a
request and acknowledgement through two capacity-1 queues with a 224-byte event
each way; it is round trip, not one-way transport latency.

Clock baseline includes the measurement barrier. The observed positive clock
step is 41 ns; recorded zeros mean operation duration fell in one clock quantum,
not that the code did no work. No timer subtraction or tail trimming was applied.
Thread scheduling, DVFS, thermals and background work remain uncontrolled.

CTest logs record the executed release, ASan/UBSan and TSan runs after the final
source change. The direct compact release invocation with RNG seed 388 reported
26 cases / 1,279,461 passed assertions. The map differential generator has its own
fixed seed, independent of Catch2 test-order seed. The Catch2 runner is a separate
uninstrumented dependency; project test code and headers are instrumented.
