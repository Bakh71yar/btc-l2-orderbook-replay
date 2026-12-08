"""Causal signed trade-flow and completed-volume-bucket toxicity features."""

from collections import deque
import math
from numbers import Integral

import numpy as np


class VpinState:
    """Rolling mean absolute aggressor imbalance over completed volume buckets.

    This is a trade-sign, volume-synchronized toxicity proxy, not the original
    bulk-volume-classification estimator. A trade is split across fixed-size
    buckets as it arrives. The unfinished bucket never contributes to ``value``.
    Before ``ready`` is true, value is None: all window buckets are required.
    Keep the object across calendar files rather than resetting it at midnight.
    """

    def __init__(self, bucket_volume, window=20):
        bucket_volume = float(bucket_volume)
        if not math.isfinite(bucket_volume) or bucket_volume <= 0:
            raise ValueError("bucket_volume must be finite and positive")
        if isinstance(window, bool) or not isinstance(window, Integral) or window <= 0:
            raise ValueError("window must be a positive integer")
        self.bucket_volume = bucket_volume
        self.window = int(window)
        self.completed_buckets = 0
        self._history = deque(maxlen=self.window)
        self._imbalance_sum = 0.0
        self._filled = 0.0
        self._signed = 0.0
        self._last_timestamp_ms = None
        self._tolerance = max(8 * math.ulp(bucket_volume), bucket_volume * 1e-12)

    @property
    def value(self):
        """Latest full-window completed-bucket mean, or None during warmup."""
        return self._imbalance_sum / self.window if self.ready else None

    @property
    def ready(self):
        return len(self._history) == self.window

    def _complete(self, imbalance):
        imbalance = min(1.0, max(0.0, imbalance))
        if len(self._history) == self.window:
            self._imbalance_sum -= self._history[0]
        self._history.append(imbalance)
        self._imbalance_sum += imbalance
        self.completed_buckets += 1

    def _pure_buckets(self, count):
        # A large single-side trade can complete many identical buckets. Only
        # the last window need be retained; do not loop millions of times.
        if count >= self.window:
            self._history = deque([1.0] * self.window, maxlen=self.window)
            self._imbalance_sum = float(self.window)
            self.completed_buckets += count
        else:
            for _ in range(count):
                self._complete(1.0)

    def update(self, timestamp_ms, volume, side):
        """Apply one observed trade; return updated value only on completion.

        ``side`` is +1 for an aggressor buy and -1 for an aggressor sell. Equal
        timestamps are allowed in source order; time regression is rejected.
        """
        if (isinstance(timestamp_ms, bool) or not isinstance(timestamp_ms, Integral) or
                timestamp_ms < 0 or (self._last_timestamp_ms is not None and
                                     timestamp_ms < self._last_timestamp_ms)):
            raise ValueError("timestamp_ms must be nonnegative and nondecreasing")
        if isinstance(side, (bool, np.bool_)) or side not in (-1, 1):
            raise ValueError("side must be an aggressor sign, -1 or +1")
        volume = float(volume)
        if not math.isfinite(volume) or volume <= 0 or not math.isfinite(volume / self.bucket_volume):
            raise ValueError("volume and its bucket ratio must be finite and positive")
        self._last_timestamp_ms = int(timestamp_ms)
        previous_count = self.completed_buckets
        remaining = volume

        if self._filled > 0:
            needed = self.bucket_volume - self._filled
            take = min(remaining, needed)
            self._filled += take
            self._signed += side * take
            remaining -= take
            if self.bucket_volume - self._filled <= self._tolerance:
                self._complete(abs(self._signed) / self.bucket_volume)
                self._filled = self._signed = 0.0
            else:
                return None

        if remaining >= self.bucket_volume:
            count = int(remaining // self.bucket_volume)
            self._pure_buckets(count)
            remaining = math.fmod(remaining, self.bucket_volume)
        if remaining > 0:
            if self.bucket_volume - remaining <= self._tolerance:
                self._complete(1.0)
            else:
                self._filled = remaining
                self._signed = side * remaining
        return self.value if self.completed_buckets > previous_count else None


def _millisecond_array(values, name):
    values = np.asarray(values)
    if values.ndim != 1:
        raise ValueError(f"{name} must be a one-dimensional array")
    if values.size:
        if values.dtype.kind not in "iu" or (values.dtype.kind == "u" and
                                            np.max(values) > np.iinfo(np.int64).max):
            raise ValueError(f"{name} must contain int64 millisecond timestamps")
        if np.any(values < 0) or np.any(values[1:] < values[:-1]):
            raise ValueError(f"{name} must be nonnegative and sorted")
    return values.astype(np.int64, copy=False)


def flow_features(trade_ts, volume, signs, anchor_ts, window_ms=1000):
    """Features from strictly earlier available trades in (t-window_ms, t).

    Trade times must already encode any assumed availability delay. Search uses
    no nearest/future interpolation, including for equal timestamps. Intensities
    are trades/second over the configured window. Empty windows have zero flow.
    """
    timestamps = _millisecond_array(trade_ts, "trade_ts")
    anchors = _millisecond_array(anchor_ts, "anchor_ts")
    volumes = np.asarray(volume, dtype=np.float64)
    sides = np.asarray(signs)
    if (volumes.ndim != 1 or sides.ndim != 1 or len(volumes) != len(timestamps) or
            len(sides) != len(timestamps)):
        raise ValueError("trade arrays must be one-dimensional and equally sized")
    if np.any(~np.isfinite(volumes)) or np.any(volumes <= 0):
        raise ValueError("Trade volumes must be finite and positive")
    if sides.dtype.kind == "b" or np.any((sides != -1) & (sides != 1)):
        raise ValueError("Trade sides must be aggressor signs -1 or +1")
    if (isinstance(window_ms, bool) or not isinstance(window_ms, Integral) or
            not 0 < window_ms <= np.iinfo(np.int64).max):
        raise ValueError("window_ms must be a positive int64 duration")
    cumulative_volume = np.concatenate(([0.0], np.cumsum(volumes)))
    cumulative_signed = np.concatenate(([0.0], np.cumsum(volumes * sides)))
    if not np.all(np.isfinite(cumulative_volume)) or not np.all(np.isfinite(cumulative_signed)):
        raise ValueError("Cumulative trade volume overflow")
    end = np.searchsorted(timestamps, anchors, side="left")
    start = np.searchsorted(timestamps, anchors - int(window_ms), side="right")
    totals = cumulative_volume[end] - cumulative_volume[start]
    signed = cumulative_signed[end] - cumulative_signed[start]
    normalized = np.zeros(len(anchors), dtype=np.float64)
    np.divide(signed, totals, out=normalized, where=totals > 0)
    return {"signed_flow": np.clip(normalized, -1.0, 1.0),
            "trade_intensity_1s": (end - start).astype(np.float64) * (1000.0 / window_ms),
            "volume_1s": totals}
