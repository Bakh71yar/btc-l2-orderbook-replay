# Audit Log

Updated: 2026-12-08. Sprint 1 engineering audit and continuing research gaps.

| ID | Finding | Status / required evidence |
| --- | --- | --- |
| R-001 | Combined strategy has no demonstrated net edge. | Open: chronological out-of-sample replay with fees and execution sensitivity. |
| R-002 | No live venue/instrument, timestamp source or data adapter selected. | Partially addressed: inclusive range contract verified against Binance Spot and tested; live bootstrap/coverage remains open. |
| R-003 | Apparent lead-lag can arise from feed delays or clock differences. | Open: causal receive-time evaluation and latency sensitivity. |
| R-004 | L2 depth cannot reveal exact individual FIFO position. | Open: conservative fill model, documented uncertainty, alternative assumptions. |
| R-005 | Adverse selection markouts can overlap inventory drift accounting. | Open: define attribution convention and reconcile to total marked wealth. |
| R-006 | OBI and lead-lag may carry redundant information or fit noise. | Open: ablations, walk-forward fitting, stability and turnover checks. |
| R-007 | Theoretical quote formulas omit important venue mechanics. | Open: account for tick size, queue, latency, limits, and cancellation races. |

## Sprint 1 engineering review

| ID | Finding / risk | Status / evidence |
| --- | --- | --- |
| E-001 | In-place partial batch updates could expose invalid state. | Addressed: inactive bank, validation after whole event, commit sequence only on success; capacity/crossing tests. |
| E-002 | Sequence gap or overflow must not leave tradable stale quotes. | Core addressed: fail closed; views empty until valid snapshot. Live loss propagation and REST recovery are open next-sprint work. |
| E-003 | Fixed capacity can silently corrupt depth if top-N truncation is treated as complete. | Addressed in core: reject oversize, never truncate. Open adapter obligation: certify coverage and stop before unknown depth matters. |
| E-004 | Applying insertions before deletions could falsely overflow a full book. | Addressed: validate unique keys, process all deletions first; full-capacity transaction test. |
| E-005 | Checking spread after each individual replacement rejects valid atomic events. | Addressed: final-bank spread validation; regression test. |
| E-006 | Relaxed-only queue publication/reuse causes payload races on weak memory. | Addressed: release/acquire in both directions, lock-free static assert; 1M payload stress and TSan suite passed. Source review found no blocking race. |
| E-007 | Cache-line separation must match the measured architecture. | Addressed baseline: cursors and slots aligned 128 bytes; M3 reports 128. Other targets require benchmarking/layout review. |
| E-008 | Timed code may be optimized out or overhead may dominate. | Addressed methodology: compiler memory barriers, checksums, baseline and positive clock-step metadata. Local pair median remains unresolvable (<41 ns), not 0 ns work. |
| E-009 | Chosen Apple libc++ does not implement `std::jthread`/`stop_token`. | Fixed before release: benchmark uses `std::thread`, atomic stop and exception-safe join guard. Strict build passed. |
| E-010 | `initializer_list` was included transitively. | Fixed after independent review: direct include; release, ASan/UBSan and TSan rebuilt and passed. |
| E-011 | Allocation interception is narrower than all possible heap activity. | Documented: all C++ new forms in current thread covered, direct malloc/realloc/other threads not covered. No allocating core operation found by source inspection. |
| E-012 | Sorted-array transactional copies are O(depth), not constant-time. | Accepted baseline tradeoff: included in measurements at 128/side; dense bands, occupancy index or prevalidated in-place transactions require later comparison. |
| E-013 | Mask wrap tests do not exercise 2^64 operations. | Documented: physical slot wraps tested; unsigned rollover supported by invariant/proof, not a full-counter runtime test. |
| E-014 | Synthetic warm-cache measurements can understate deployment tails. | Open external validation: no affinity/DVFS control or live dataset; all repetitions, min/max and environment archived. |

## Executed verification

Release, AddressSanitizer+UndefinedBehaviorSanitizer and ThreadSanitizer suites
passed after the final source change. 26 cases / 1,279,461 assertions in the direct
release run (seed 388). The third-party Catch2 runner is not sanitizer-instrumented;
project test translation units, headers and runtime accesses are instrumented.
No claim of exhaustive formal verification or market viability follows.
