import numpy as np
import pytest

from research.flow import VpinState, flow_features


def test_vpin_uses_only_completed_buckets_and_preserves_partial_volume():
    state = VpinState(10, window=2)
    assert state.update(1, 4, 1) is None
    assert state.value is None
    assert state.update(2, 6, -1) is None
    assert state.value is None
    assert state.completed_buckets == 1
    assert not state.ready
    assert state.update(3, 5, 1) is None
    assert state.value is None
    assert state.update(4, 5, -1) == pytest.approx(0.1)
    assert state.ready


def test_oversized_trade_is_split_and_window_contains_last_completed_buckets():
    state = VpinState(10, window=2)
    assert state.update(1, 4, 1) is None
    assert state.update(2, 21, -1) == pytest.approx(0.6)
    assert state.completed_buckets == 2  # 4B+6S, then10S; remaining5S.
    assert state.update(3, 5, 1) == pytest.approx(0.5)
    assert state.completed_buckets == 3
    assert state.update(4, 100000, 1) == pytest.approx(1.0)
    assert state.completed_buckets == 10003


def test_fractional_bucket_roundoff_does_not_leave_phantom_incomplete_bucket():
    state = VpinState(0.1, window=3)
    assert state.update(1, 0.3, 1) == pytest.approx(1)
    assert state.completed_buckets == 3
    assert state.ready


@pytest.mark.parametrize("bucket,window", [(0, 20), (-1, 20), (np.nan, 20), (np.inf, 20), (1, 0), (1, 1.5)])
def test_vpin_invalid_configuration(bucket, window):
    with pytest.raises(ValueError):
        VpinState(bucket, window)


@pytest.mark.parametrize("timestamp,volume,sign", [(0, 0, 1), (0, -1, 1), (0, np.nan, 1),
                                                   (0, np.inf, 1), (0, 1, 0), (0, 1, True),
                                                   (-1, 1, 1), (0.5, 1, 1)])
def test_vpin_invalid_trade_is_rejected_without_state_change(timestamp, volume, sign):
    state = VpinState(10)
    with pytest.raises(ValueError):
        state.update(timestamp, volume, sign)
    assert state.completed_buckets == 0
    assert state.value is None


def test_vpin_clock_regression_and_prefix_invariance():
    prefix = [(10, 4, 1), (10, 6, -1), (11, 12, 1)]
    left, right = VpinState(10), VpinState(10)
    seen = []
    for row in prefix:
        seen.append(left.update(*row))
    values = [right.update(*row) for row in prefix + [(1000000, 100, -1)]]
    assert seen == values[:len(prefix)]
    with pytest.raises(ValueError):
        left.update(9, 1, 1)


def test_flow_is_strictly_past_at_both_window_endpoints():
    features = flow_features(np.array([0, 500, 999, 1000, 1001]),
                             np.array([100, 2, 1, 1000, 1000]),
                             np.array([-1, 1, -1, -1, -1]), np.array([1000]))
    assert features["signed_flow"] == pytest.approx([1 / 3])
    assert features["volume_1s"] == pytest.approx([3])
    assert features["trade_intensity_1s"] == pytest.approx([2])


def test_flow_future_append_cannot_change_existing_features():
    ts = np.array([1, 5, 8, 8, 12])
    volume = np.array([1.0, 2.0, 3.0, 1.0, 10.0])
    signs = np.array([1, 1, -1, 1, -1])
    anchors = np.array([4, 8, 10, 12])
    full = flow_features(ts, volume, signs, anchors)
    truncated = flow_features(ts[:-1], volume[:-1], signs[:-1], anchors)
    for name in full:
        np.testing.assert_array_equal(full[name], truncated[name])


def test_empty_trades_and_fractional_second_window():
    empty = flow_features([], [], [], np.array([0, 1000]))
    np.testing.assert_array_equal(empty["signed_flow"], [0, 0])
    np.testing.assert_array_equal(empty["trade_intensity_1s"], [0, 0])
    row = flow_features(np.array([100]), np.array([2]), np.array([1]), np.array([200]), 500)
    np.testing.assert_array_equal(row["trade_intensity_1s"], [2])


@pytest.mark.parametrize("timestamps,volume,signs,anchors", [
    ([2, 1], [1, 1], [1, 1], [3]),
    ([1.5], [1], [1], [3]),
    ([1], [0], [1], [3]),
    ([1], [np.nan], [1], [3]),
    ([1], [1], [0], [3]),
    ([1], [1], [1], [3, 2]),
    ([1], [], [1], [3]),
])
def test_flow_rejects_malformed_input(timestamps, volume, signs, anchors):
    with pytest.raises(ValueError):
        flow_features(timestamps, volume, signs, anchors)
