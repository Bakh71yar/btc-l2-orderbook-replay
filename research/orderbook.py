"""Stream Bybit public L2 archives into causal, integer-reconstructed features.

This is a research decoder, not a live feed adapter.  The historical ``u``
continuity rule is deliberately conservative: a nonconsecutive update invalidates
the state until a new snapshot.  ``seq`` must increase but need not be consecutive.
Neither ``ts`` nor ``cts`` is a local receive timestamp. Coverage policy is
explicit: the generic initial-prefix contract never widens from observed keys;
the separately selected Bybit native-depth contract maintains the subscribed
top-N view using the exchange's complete snapshot/delta semantics.
"""

from __future__ import annotations

import argparse
from array import array
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Any, Iterator
import zipfile

import numpy as np

try:
    import orjson
except ImportError:  # Correct, slower fallback for small fixtures.
    orjson = None


PRICE_SCALE = 10
QUANTITY_SCALE = 1000
INT64_MAX = (1 << 63) - 1
NAN = float("nan")


class ArchiveFormatError(ValueError):
    """The archive cannot be positioned safely on its advertised time axis."""


def parse_fixed(value: str, scale: int) -> int:
    """Parse an exact base-ten fixed-point string; never round a binary float."""
    if not isinstance(value, str) or not value or len(value) > 80:
        raise ValueError("Fixed-point fields must be short decimal strings")
    negative = value.startswith("-")
    unsigned = value[1:] if negative else value
    whole, dot, fractional = unsigned.partition(".")
    if not whole.isascii() or not whole.isdigit() or (dot and not fractional):
        raise ValueError("Invalid fixed-point decimal")
    if fractional and (not fractional.isascii() or not fractional.isdigit()):
        raise ValueError("Invalid fixed-point fractional digits")
    digits = 0
    remaining = scale
    while remaining > 1 and remaining % 10 == 0:
        remaining //= 10
        digits += 1
    if remaining != 1:
        raise ValueError("Scale must be a positive power of ten")
    if any(char != "0" for char in fractional[digits:]):
        raise ValueError("Nonzero precision exceeds the declared instrument scale")
    units = int(whole) * scale + int((fractional[:digits]).ljust(digits, "0") or "0")
    if units > INT64_MAX:
        raise ValueError("Fixed-point value exceeds signed int64")
    return -units if negative else units


def _integer(value: Any, name: str, *, positive: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < (1 if positive else 0) or value > INT64_MAX:
        raise ValueError(f"{name} outside supported int64 range")
    return value


@dataclass(frozen=True)
class Observation:
    ts_ms: int
    source_ts_ms: int
    cts_ms: int
    mid: float
    obi1: float
    obi5: float
    obi10: float
    valid: bool
    segment: int
    u: int


class IntegerL2Book:
    """Integer price/quantity state, atomic event boundaries, immutable coverage.

    The dynamic dict/list storage is intentional in this offline Python research
    decoder. It never silently truncates the reconstructed book to a local N.
    Generic coverage follows an immutable snapshot prefix. The Bybit-specific
    native-window mode additionally relies on the venue maintaining its advertised
    depth view, as described by its API/FAQ and official SDK. Exact side counts
    are a fail-closed sanity check, not independent proof of unobserved content.
    """

    def __init__(self, decision_depth: int = 10, symbol: str = "BTCUSDT",
                 coverage_policy: str = "initial_prefix") -> None:
        if decision_depth < 1:
            raise ValueError("decision_depth must be positive")
        if coverage_policy not in ("initial_prefix", "bybit_native_window"):
            raise ValueError("Unknown coverage policy")
        self.decision_depth = decision_depth
        self.symbol = symbol
        self.coverage_policy = coverage_policy
        self.topic_depth: int | None = None
        self.bids: dict[int, int] = {}
        self.asks: dict[int, int] = {}
        self.bid_prices: list[int] = []  # Ascending; best bid is the final key.
        self.ask_prices: list[int] = []
        self.bid_floor = 0
        self.ask_ceiling = 0
        self.last_u = -1
        self.last_seq = -1
        self.watermark = -1
        self.healthy = False
        self.segment = 0
        self.counts: Counter[str] = Counter()
        self.counterexamples: list[dict[str, Any]] = []

    @staticmethod
    def _levels(raw: Any, snapshot: bool) -> list[tuple[int, int]]:
        if not isinstance(raw, list):
            raise ValueError("Level collection must be an array")
        result = []
        seen = set()
        for pair in raw:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("Each level must be a price/quantity pair")
            price = parse_fixed(pair[0], PRICE_SCALE)
            quantity = parse_fixed(pair[1], QUANTITY_SCALE)
            if price <= 0 or quantity < 0 or (snapshot and quantity == 0):
                raise ValueError("Invalid price or quantity domain")
            if price in seen:
                raise ValueError("Duplicate same-side level in one complete event")
            seen.add(price)
            result.append((price, quantity))
        return result

    def _invalidate(self, reason: str, source_ts: int, u: int) -> None:
        self.healthy = False
        self.counts[reason] += 1
        if len(self.counterexamples) < 20:
            self.counterexamples.append({"reason": reason, "ts_ms": source_ts, "u": u})

    def _invalid_observation(self, source_ts: int, cts: int, u: int) -> Observation:
        if isinstance(cts, bool) or not isinstance(cts, int) or not 0 <= cts <= INT64_MAX:
            cts = -1
        return Observation(self.watermark, source_ts, cts, NAN, NAN, NAN, NAN,
                           False, -1, u)

    @staticmethod
    def _replace(prices: list[int], quantities: dict[int, int],
                 changes: list[tuple[int, int]]) -> None:
        for price, quantity in changes:
            found = price in quantities
            if quantity == 0:
                if found:
                    del quantities[price]
                    prices.pop(bisect_left(prices, price))
            else:
                if not found:
                    prices.insert(bisect_left(prices, price), price)
                quantities[price] = quantity

    def _covered(self) -> bool:
        depth = self.decision_depth
        if self.coverage_policy == "bybit_native_window":
            return (self.topic_depth is not None and depth <= self.topic_depth and
                    len(self.bid_prices) == self.topic_depth and
                    len(self.ask_prices) == self.topic_depth)
        return (len(self.bid_prices) >= depth and len(self.ask_prices) >= depth and
                self.bid_prices[-depth] >= self.bid_floor and
                self.ask_prices[depth - 1] <= self.ask_ceiling)

    def _obi(self, depth: int) -> float:
        if len(self.bid_prices) < depth or len(self.ask_prices) < depth:
            return NAN
        if self.bid_prices[-depth] < self.bid_floor or self.ask_prices[depth - 1] > self.ask_ceiling:
            return NAN
        numerator = 0.0
        denominator = 0.0
        for index in range(depth):
            bid = self.bids[self.bid_prices[-1 - index]]
            ask = self.asks[self.ask_prices[index]]
            weight = 1.0 / (index + 1)
            numerator += weight * (bid - ask)
            denominator += weight * (bid + ask)
        return numerator / denominator if denominator else NAN

    def apply(self, message: Any) -> Observation | None:
        """Apply one complete record; skip stale deltas without renewing its age."""
        self.counts["source_records"] += 1
        if not isinstance(message, dict):
            raise ArchiveFormatError("JSON record must be an object")
        try:
            source_ts = _integer(message["ts"], "ts", positive=True)
        except (KeyError, ValueError) as error:
            raise ArchiveFormatError("Record has no trustworthy publication timestamp") from error
        regressing = source_ts < self.watermark
        self.watermark = max(self.watermark, source_ts)
        cts = message.get("cts", -1)
        u = -1
        try:
            cts = _integer(cts, "cts", positive=True)
            if cts > source_ts:
                raise ValueError("Matching-engine time exceeds publication time")
            data = message["data"]
            if not isinstance(data, dict) or data.get("s") != self.symbol:
                raise ValueError("Unexpected symbol/data shape")
            u = _integer(data["u"], "u", positive=True)
            seq = _integer(data["seq"], "seq", positive=True)
            kind = message["type"]
            topic = message["topic"]
            parts = topic.split(".") if isinstance(topic, str) else []
            if len(parts) != 3 or parts[0] != "orderbook" or parts[2] != self.symbol:
                raise ValueError("Unexpected orderbook topic")
            depth = int(parts[1])
            if depth <= 0 or kind not in ("snapshot", "delta"):
                raise ValueError("Unknown event type/depth")
            if kind == "delta" and self.topic_depth is not None and depth != self.topic_depth:
                self._invalidate("topic_depth_mismatches", source_ts, u)
                return self._invalid_observation(source_ts, cts, u)
            if regressing:
                self._invalidate("timestamp_regressions", source_ts, u)
                return self._invalid_observation(source_ts, cts, u)
            if kind == "delta" and self.healthy and u <= self.last_u:
                self.counts["stale_deltas_skipped"] += 1
                return None
            bids = self._levels(data["b"], kind == "snapshot")
            asks = self._levels(data["a"], kind == "snapshot")
            if kind == "snapshot":
                self.counts["snapshots"] += 1
                if not bids or not asks or len(bids) > depth or len(asks) > depth:
                    raise ValueError("Snapshot is empty or exceeds advertised depth")
                if any(bids[index - 1][0] <= bids[index][0] for index in range(1, len(bids))):
                    raise ValueError("Snapshot bids are not strictly best-first")
                if any(asks[index - 1][0] >= asks[index][0] for index in range(1, len(asks))):
                    raise ValueError("Snapshot asks are not strictly best-first")
                self.bids = dict(bids)
                self.asks = dict(asks)
                self.bid_prices = sorted(self.bids)
                self.ask_prices = sorted(self.asks)
                self.bid_floor = bids[-1][0]
                self.ask_ceiling = asks[-1][0]
                self.topic_depth = depth
                self.healthy = True
                self.segment += 1
            else:
                self.counts["deltas"] += 1
                if not self.healthy:
                    self.counts["awaiting_snapshot"] += 1
                    return self._invalid_observation(source_ts, cts, u)
                if u != self.last_u + 1:
                    self._invalidate("update_id_gaps", source_ts, u)
                    return self._invalid_observation(source_ts, cts, u)
                if seq <= self.last_seq:
                    self._invalidate("cross_sequence_regressions", source_ts, u)
                    return self._invalid_observation(source_ts, cts, u)
                # All fields are validated first, then both sides update before
                # checking spread. A transient crossing inside a batch is valid.
                self._replace(self.bid_prices, self.bids, bids)
                self._replace(self.ask_prices, self.asks, asks)
            self.last_u = u
            self.last_seq = seq
            if (not self.bid_prices or not self.ask_prices or
                    self.bid_prices[-1] >= self.ask_prices[0]):
                self._invalidate("crossed_or_empty_book", source_ts, u)
                return self._invalid_observation(source_ts, cts, u)
            if self.coverage_policy == "bybit_native_window" and (
                    len(self.bid_prices) != self.topic_depth or
                    len(self.ask_prices) != self.topic_depth):
                self._invalidate("native_window_depth_violations", source_ts, u)
                return self._invalid_observation(source_ts, cts, u)
            if not self._covered():
                self._invalidate("coverage_exhaustions", source_ts, u)
                return self._invalid_observation(source_ts, cts, u)
            if self.coverage_policy == "bybit_native_window":
                # Only a complete, validated venue-native atomic depth update
                # certifies a new edge. No trimming, synthetic filling or
                # individual-key inference repairs a failed side-count check.
                self.bid_floor = self.bid_prices[0]
                self.ask_ceiling = self.ask_prices[-1]
            self.counts["valid_records"] += 1
            # Floating point begins only after reconstruction, for features.
            mid = (self.bid_prices[-1] + self.ask_prices[0]) / (2 * PRICE_SCALE)
            return Observation(source_ts, source_ts, cts, mid,
                               self._obi(1), self._obi(5), self._obi(10),
                               True, self.segment, u)
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            self._invalidate("invalid_records", source_ts, u)
            if self.counterexamples:
                self.counterexamples[-1].setdefault("detail", str(error))
            return self._invalid_observation(source_ts, cts if isinstance(cts, int) else -1, u)


def _records(path: Path) -> Iterator[tuple[int, Any]]:
    with zipfile.ZipFile(path) as archive:
        members = [member for member in archive.infolist() if not member.is_dir()]
        if len(members) != 1 or not members[0].filename.endswith(".data"):
            raise ArchiveFormatError("Expected one JSONL .data member per ZIP")
        with archive.open(members[0]) as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    decoded = orjson.loads(line) if orjson else json.loads(line)
                except (ValueError, UnicodeDecodeError) as error:
                    raise ArchiveFormatError(f"Malformed JSON at archive line {line_number}") from error
                yield line_number, decoded


def parse_orderbook(path: Path, output: Path,
                    coverage_policy: str = "initial_prefix") -> dict[str, Any]:
    """Decode an entire ZIP, verify its streaming CRC, and atomically save NPZ.

    Invalid timestamped events remain as NaN state observations so asof alignment
    cannot carry a last valid state across an invalid period. No feature uses a
    later record. A regressing source timestamp quarantines the state at the
    publication watermark; ``source_ts_ms`` preserves the unmodified raw value.
    """
    path = Path(path)
    output = Path(output)
    if output.suffix != ".npz":
        raise ValueError("Orderbook output must have .npz suffix")
    started = time.monotonic()
    book = IntegerL2Book(coverage_policy=coverage_policy)
    integers = {name: array("q") for name in ("ts_ms", "source_ts_ms", "cts_ms", "segment", "u")}
    floats = {name: array("d") for name in ("mid", "obi1", "obi5", "obi10")}
    valid = array("B")
    depths_bid = array("q")
    depths_ask = array("q")
    last_line = 0
    for last_line, message in _records(path):
        observation = book.apply(message)
        if observation is None:
            continue
        for name, values in integers.items():
            values.append(getattr(observation, name))
        for name, values in floats.items():
            values.append(getattr(observation, name))
        valid.append(observation.valid)
        depths_bid.append(len(book.bids))
        depths_ask.append(len(book.asks))
    if not valid:
        raise ArchiveFormatError("Archive contains no emitted orderbook observations")
    arrays = {name: np.frombuffer(values, dtype=np.int64) for name, values in integers.items()}
    arrays.update({name: np.frombuffer(values, dtype=np.float64) for name, values in floats.items()})
    arrays["valid"] = np.frombuffer(valid, dtype=np.uint8).astype(bool)
    deltas = np.diff(arrays["ts_ms"])
    positive = deltas[deltas > 0]
    quantiles = [0, 0.5, 0.9, 0.99, 1]
    def distribution(values: Any) -> dict[str, float]:
        vector = np.asarray(values)
        if not len(vector):
            return {}
        return {name: float(number) for name, number in zip(
            ("min", "p50", "p90", "p99", "max"), np.quantile(vector, quantiles))}
    quality: dict[str, Any] = {
        "source": str(path), "symbol": "BTCUSDT", "format": "Bybit v5 snapshot/delta JSONL ZIP",
        "elapsed_seconds": time.monotonic() - started,
        "counts": dict(book.counts), "emitted_records": len(valid), "last_source_line": last_line,
        "valid_fraction": float(np.mean(arrays["valid"])),
        "first_ts_ms": int(arrays["ts_ms"][0]), "last_ts_ms": int(arrays["ts_ms"][-1]),
        "positive_cadence_ms": distribution(positive),
        "zero_time_differences": int(np.count_nonzero(deltas == 0)),
        "gaps_over_1000ms": int(np.count_nonzero(deltas > 1000)),
        "gaps_over_5000ms": int(np.count_nonzero(deltas > 5000)),
        "bid_levels": distribution(depths_bid), "ask_levels": distribution(depths_ask),
        "counterexamples": book.counterexamples,
        "price_scale": PRICE_SCALE, "quantity_scale": QUANTITY_SCALE,
        "decision_depth": book.decision_depth,
        "coverage_policy": coverage_policy,
        "coverage_contract": (
            "Bybit subscribed native depth view: full snapshot and exactly advertised-depth sides after every atomic delta; verified venue semantics required; no truncation/filling"
            if coverage_policy == "bybit_native_window" else
            "Immutable best-prefix snapshot bid floor / ask ceiling; no silent truncation"),
        "coverage_contract_sources": [
            "https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook",
            "https://bybit-exchange.github.io/docs/faq#how-can-i-process-websocket-snapshot-and-delta-messages",
            "https://raw.githubusercontent.com/bybit-exchange/pybit/master/pybit/_websocket_stream.py",
        ] if coverage_policy == "bybit_native_window" else [],
        "coverage_contract_limitation": "Exact row counts corroborate the declared native-depth contract; they alone cannot prove that a malformed upstream feed contains the true top N levels",
        "sequence_policy": "Conservative u==previous_u+1 for deltas, seq strictly increasing but not contiguous; snapshot resets",
        "sequence_limitation": "Bybit describes u as update ID, not a universal gapless guarantee; this archive-specific conservative assumption may discard valid intervals",
        "timestamp_policy": "Archive order preserved; invalid source-time regression quarantined at existing watermark; original timestamp saved separately",
        "timestamp_limitations": "ts is exchange publication time, cts is matching-engine time; neither is local receive time. Below measured cadence, price targets are resolution-limited",
        "zip_integrity": "ZIP CRC checked by reading the sole member to EOF",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")
    with temporary.open("wb") as stream:
        np.savez_compressed(stream, **arrays)
    temporary.replace(output)
    output.with_suffix(".quality.json").write_text(json.dumps(quality, indent=2) + "\n")
    return quality


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--coverage-policy", choices=("initial_prefix", "bybit_native_window"),
                        default="initial_prefix")
    args = parser.parse_args()
    print(json.dumps(parse_orderbook(args.archive, args.output, args.coverage_policy), indent=2))


if __name__ == "__main__":
    main()
