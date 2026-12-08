# Sprint 1 research and design decisions

Reviewed: 2026-12-08. Public sources describe contracts and open implementations,
not any firm's private architecture.

## Retrieval and tool evidence

Context7 and sequential-thinking are not exposed in this session's tool inventory.
Neither was used. C++20 semantics were checked against N4861 and Boost instead.
The shared Playwright MCP browser reported an occupied profile. A separate
headless Chrome instance launched with the installed Playwright Node package
successfully navigated and read Binance's raw official depth specification,
Boost's raw SPSC source, and N4861 `atomics.order`. The rendered Binance site
timed out; its official raw source worked. Remaining sources were inspected
through web browsing. No trading account or live feed was accessed. Inspected
excerpts contained no task-redirecting instructions; hidden DOM layers of every
page were not exhaustively audited.

## Source-backed findings

| Source | Finding and consequence |
| --- | --- |
| [Binance Spot depth specification](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md?plain=1) | Absolute quantities, zero deletion, sequence ranges and restart on missed events. Process a full event before exposing state. Finite snapshots do not establish unchanged depth outside coverage. |
| [Boost SPSC source](https://github.com/boostorg/lockfree/blob/master/include/boost/lockfree/spsc_queue.hpp) | Acquire the opposite index and release the owned index; publication and reclamation both require synchronization. Reference for both happens-before directions. |
| [C++20 N4861 ordering](https://timsong-cpp.github.io/cppwp/n4861/atomics.order), [lock-free properties](https://timsong-cpp.github.io/cppwp/n4861/atomics.lockfree) | Target-dependent lock-free support justifies a static assertion. No assumption that all integer atomics are lock free. |
| [rigtorp/SPSCQueue](https://github.com/rigtorp/SPSCQueue) | Cache-line separation and cached opposite indices reduce coherence traffic. We use a simpler noncached cursor baseline with inline storage. |
| [Public C++20 LOB experiment](https://github.com/Seb-L-P/low-latency-order-book) | Dense price-indexed arrays and pools are an alternative. Next-populated-level scans can worsen tails. An author's experiment, not evidence of an industry-wide standard. |
| [HftBacktest fill models](https://hftbacktest.readthedocs.io/en/latest/order_fill.html) | Market-by-price data do not establish individual FIFO position. Separate displayed book reconstruction from simulated execution assumptions. |
| [HftBacktest latency models](https://hftbacktest.readthedocs.io/en/latest/latency_models.html) | Feed, order entry and response latency are distinct. Our book/SPSC timings cannot substitute for them. |
| [FastMM architecture](https://ziy.bio/FastMM/explanation/architecture/), [build source](https://raw.githubusercontent.com/ziyangliu-666/FastMM/main/CMakeLists.txt) | Author's open C++20 engine (CMake v0.14.0 at review) uses one owner for book/strategy/risk/OMS and one network-to-engine SPSC per venue. Clock/feed/transport substitutions support engine reuse across live/replay/backtest. Source and documentation checked; not built or performance-validated here. |
| [Packt C++ low-latency ecosystem](https://github.com/PacktPublishing/Building-Low-Latency-Applications-with-CPP/tree/main/Chapter10/trading), [order manager source](https://raw.githubusercontent.com/PacktPublishing/Building-Low-Latency-Applications-with-CPP/main/Chapter10/trading/strategy/order_manager.h) | Educational C++20 example separates market data, gateway, features, market maker, order manager, position keeper and risk. New-order intent goes through pretrade risk; order lifecycle has explicit pending/live/dead states. Not evidence of production maturity or profitability. |
| [Avellaneda and Stoikov paper](https://math.nyu.edu/inmemoriam/avellaneda/HighFrequencyTrading.pdf) | Retained project reference for future inventory-aware quoting; the continuous formula in the architecture was not implemented or calibrated here. The paper was not re-read in this sprint. |

## Alternatives assessed

| L2 storage | Benefits | Costs / decision |
| --- | --- | --- |
| Sorted fixed arrays | Contiguous, arbitrary positive integer range, no allocator, direct best quote | O(N) moves and transaction copying; selected bounded baseline |
| Dense tick-indexed array | Direct quantity lookup | Memory depends on tick range; requires band policy and occupancy indexing; possible next-best scan tails |
| Node-based balanced tree | Sparse range, logarithmic updates | Typical allocation and pointer chasing violate chosen constraints; pool-backed tree remains an alternative |
| Hash table + ordered index | Fast key lookup | Does not alone give next-best priority; more structures and capacity/rehash controls |

L2 reconstruction uses aggregate price/quantity replacements, not individual
order IDs or exchange matching priority. A one-owner book avoids shared-book
locks. Inactive-bank transactions cost occupied-depth copying but prevent partial
commit. Optimize only against measured throughput, tails and this baseline's
correctness contract.

For future MM modules, a strategy produces quoting intent; OMS manages order
lifecycle and risk authorizes an order before transport. Multiple venue producers
need separate SPSC queues and an explicit deterministic merge policy, not multiple
writers into the Sprint 1 ring. Logging/persistence should avoid the engine hot
path. FastMM's [economics notes](https://ziy.bio/FastMM/explanation/economics/)
also label its shipped strategies as API examples and discuss synthetic-data and
L2 execution limitations. No public repository's production reliability or net
edge was independently established by this research.

## Benchmark comparability

Other repositories' latency claims were not reproduced. Hardware, clock, affinity,
payload, depth, cache state and workload differ. Report our raw repetitions and
clock baseline instead of comparing headline nanoseconds across platforms. Our
synthetic events, warm caches, 128 levels per side, unpinned threads and host OS
scheduler do not establish live tick-to-trade performance.
