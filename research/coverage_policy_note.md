# Bybit native-depth policy amendment

Decision date: 2026-12-08. This data-contract amendment was made before fitting
models or inspecting predictive outcomes. It does not change the generic C++
snapshot coverage gate or make its initial-prefix bounds mutable.

## Two different source contracts

An initial finite prefix plus arbitrary global depth changes cannot establish
unchanged depth beyond its original edge. The generic `initial_prefix` policy
therefore remains the default in `IntegerL2Book` and `parse_orderbook`.

Bybit's native subscribed-depth topic is a maintained top-N view. Its official
[orderbook documentation](https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook)
describes per-topic depth, snapshot initialization/reset and absolute insert,
replace and zero-delete updates. The
[official FAQ](https://bybit-exchange.github.io/docs/faq#how-can-i-process-websocket-snapshot-and-delta-messages)
explains that its SDK reconstructs a complete orderbook. The referenced
[official pybit implementation](https://raw.githubusercontent.com/bybit-exchange/pybit/master/pybit/_websocket_stream.py),
`_process_delta_orderbook`, applies these updates after the initial snapshot
without an immutable initial-price boundary or synthetic trimming/filling.

This supports a separately declared `bybit_native_window` decoder contract.
It assumes the exchange supplies all changes required to maintain that subscribed
depth view, including entering/leaving price levels. Equal side counts alone
cannot prove the truth of upstream data; they are an additional necessary sanity
check under the venue contract, not an inference that any N arbitrary keys must
be the real top N. No observer receive-time or full-market-depth claim follows.

## Pre-model partial-archive diagnostic

A read-only diagnostic replayed the first 100,000 complete JSON records from the
partially downloaded `2024-01-08_BTCUSDT_ob500.data.zip` member. The prefix spans
2.777722 hours from its initial snapshot. It was not a complete archive, its final
ZIP CRC could not yet be checked, and no scientific model or feature artifact
was produced from it.

- One initial snapshot; every one of the 100,000 atomic states retained exactly
  500 positive bid keys and 500 positive ask keys.
- No nonconsecutive update IDs, nonincreasing cross-sequence IDs, or crossed/empty
  states occurred in this diagnostic.
- Initial best bid/ask: 43936.1 / 43936.2 USDT. Initial worst bid/ask:
  43850.3 / 44001.4 USDT.
- At the end of the diagnostic, best bid/ask: 43431.6 / 43431.7 USDT; worst
  bid/ask: 43357.5 / 43517.1 USDT. Entering levels were explicitly supplied while
  leaving levels were removed; the native depth stayed constant.
- The generic fixed-prefix decoder was valid for 8,978 records, then gated the
  state at 1704672898780 ms because the original prefix was exhausted. Applying
  that generic policy to the maintained native view would discard its later
  supplied depth, leaving no observed valid training rows after a one-hour
  calibration period in this prefix.

These observations corroborate the documented source contract and reveal a
decoder-contract mismatch. They are data-integrity diagnostics, not predictive
results, a complete-day quality certification, or proof of exchange correctness.

## Implemented native-window gate

Selection must be explicit in preprocessing/protocol. Native mode requires:

1. A full initial snapshot with exactly the topic's advertised depth on each side.
2. One unchanged depth topic between snapshots, validated integer fields, complete
   atomic event processing, nondecreasing publication time, and valid spread.
3. Conservative contiguous update IDs and strictly increasing cross-sequence IDs.
4. Exactly the advertised number of positive entries on both sides after every
   full delta. No trimming, fabricated levels or synthetic fill repairs violations.
5. At least the requested decision depth. Only after all checks pass may the
   current venue-maintained worst prices certify the new native window edge.

A violated gate quarantines the state until a new snapshot. Final archive parsing
must still run to EOF, validate ZIP CRC and publish complete quality counts. Native
mode is not generalized to other venues or ordinary finite REST snapshots.
