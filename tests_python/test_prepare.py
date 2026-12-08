import json
from pathlib import Path

import numpy as np

from research.prepare import asof_indices, lookup, build_day


def fixture():
    ts = np.arange(1000, 5001, 100, dtype=np.int64)
    n = len(ts)
    book = {"ts_ms": ts, "mid": 100 + np.arange(n) * .1,
            "valid": np.ones(n, dtype=bool), "segment": np.ones(n, dtype=np.int64),
            "obi1": np.arange(n) / n, "obi5": np.arange(n) / n, "obi10": np.arange(n) / n}
    leader = {"ts_ms": ts, "mid": 100 + np.arange(n) * .11}
    trades = {"availability_ms": np.array([1000, 1050, 1100, 2000, 3000]),
              "volume": np.ones(5), "side": np.ones(5)}
    protocol = json.loads(Path("research/protocol.json").read_text())
    return book, leader, trades, protocol


def test_asof_never_backfills_from_future_and_empty_is_missing():
    np.testing.assert_array_equal(asof_indices(np.array([10, 20]), np.array([9, 10, 19, 20])), [-1, 0, 0, 1])
    assert np.isnan(lookup(np.array([10]), np.array([50]), np.array([9]))[0])
    assert np.isnan(lookup(np.array([]), np.array([]), np.array([9]))[0])


def test_same_timestamp_is_not_available_as_feature():
    book, leader, trades, protocol = fixture()
    frame = build_day(book, leader, trades, np.array([1100]), protocol, [1050], [.2])
    assert frame.obi5.iloc[0] == 0  # Last book at1000, not simultaneous1100.
    assert frame.signed_flow.iloc[0] == 1
    assert frame.trade_intensity_1s.iloc[0] == 2  #1000/1050 only, not1100.


def test_future_mutation_changes_labels_but_not_earlier_features():
    book, leader, trades, protocol = fixture()
    anchors = np.array([1250, 1300])
    before = build_day(book, leader, trades, anchors, protocol, [1100, 1400], [.2, .8])
    mutated = {name: values.copy() for name, values in book.items()}
    for name in ["mid", "obi1", "obi5", "obi10"]:
        mutated[name][mutated["ts_ms"] > 1300] *= 2
    after = build_day(mutated, leader, trades, anchors, protocol, [1100, 1400, 5000], [.2, .8, .9])
    features = [name for name in before if not name.startswith("y_")]
    np.testing.assert_allclose(before[features], after[features], equal_nan=True)
    assert not np.allclose(before.y_1000, after.y_1000)


def test_label_does_not_use_next_quote_after_horizon():
    book, leader, trades, protocol = fixture()
    frame = build_day(book, leader, trades, np.array([1150]), protocol, [], [])
    assert frame.y_10.iloc[0] == 0  # Last observed at1100 for1150 and1160.
    assert frame.y_100.iloc[0] > 0


def test_invalid_state_and_segment_boundary_mask_labels_and_trailing_controls():
    book, leader, trades, protocol = fixture()
    book["valid"][book["ts_ms"] == 1200] = False
    book["segment"][book["ts_ms"] >= 1300] = 2
    frame = build_day(book, leader, trades, np.array([1150, 1250, 1350]), protocol, [], [])
    assert np.isnan(frame.y_250.iloc[0])
    assert np.isnan(frame.y_10.iloc[1])
    assert np.isnan(frame.own_ret_100ms.iloc[2])


def test_label_cannot_bridge_long_silent_source_interval():
    book, leader, trades, protocol = fixture()
    keep = (book["ts_ms"] <= 1300) | (book["ts_ms"] >= 2100)
    book = {name: value[keep] for name, value in book.items()}
    frame = build_day(book, leader, trades, np.array([1350]), protocol, [], [])
    assert np.isnan(frame.y_1000.iloc[0])


def test_trailing_controls_cannot_bridge_long_silent_source_interval():
    book, leader, trades, protocol = fixture()
    keep = (book["ts_ms"] <= 1300) | (book["ts_ms"] >= 2100)
    book = {name: value[keep] for name, value in book.items()}
    frame = build_day(book, leader, trades, np.array([2350]), protocol, [], [])
    assert np.isnan(frame.own_absret_1s.iloc[0])
