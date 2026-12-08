import json
from pathlib import Path
import zipfile

import numpy as np
import pytest

from research.orderbook import ArchiveFormatError, IntegerL2Book, parse_fixed, parse_orderbook


def message(ts=1000, u=1, seq=100, kind="snapshot", bids=None, asks=None):
    return {"topic": "orderbook.500.BTCUSDT", "type": kind, "ts": ts,
            "cts": ts - 1,
            "data": {"s": "BTCUSDT", "u": u, "seq": seq,
                     "b": bids if bids is not None else [[str(100 - k), "1.000"] for k in range(10)],
                     "a": asks if asks is not None else [[str(102 + k), "2.000"] for k in range(10)]}}


def delta(ts, u, seq, bids=None, asks=None):
    return message(ts, u, seq, "delta", bids or [], asks or [])


def archive(path: Path, messages):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr("test.data", "".join(json.dumps(item) + "\n" for item in messages))


def test_fixed_point_is_exact_and_never_rounds():
    assert parse_fixed("42000.1000", 10) == 420001
    assert parse_fixed("0.001000", 1000) == 1
    assert parse_fixed("100", 1000) == 100000
    assert parse_fixed("-1.000", 1000) == -1000
    for invalid in ["1.01", "1e3", "+1", ".1", "1.", "１２", "nan", "922337203685477581"]:
        with pytest.raises(ValueError):
            parse_fixed(invalid, 10)


def test_snapshot_preserves_integer_state_and_weighted_imbalance():
    book = IntegerL2Book()
    result = book.apply(message())
    assert result.valid
    assert result.mid == 101
    assert result.obi1 == pytest.approx(-1 / 3)
    assert result.obi5 == pytest.approx(-1 / 3)
    assert result.obi10 == pytest.approx(-1 / 3)
    assert isinstance(book.bid_prices[0], int)
    assert all(isinstance(value, int) for value in book.bids.values())


def test_batch_crossing_is_checked_only_after_both_sides():
    book = IntegerL2Book(decision_depth=1)
    assert book.apply(message(bids=[["100", "1"]], asks=[["102", "1"], ["103", "1"]])).valid
    result = book.apply(delta(1100, 2, 200, [["102", "1"]], [["102", "0"]]))
    assert result.valid
    assert result.mid == 102.5


def test_zero_deletes_and_missing_deletion_is_idempotent():
    book = IntegerL2Book(decision_depth=1)
    assert book.apply(message()).valid
    assert book.apply(delta(1100, 2, 101, [["100", "0"], ["80", "0"]])).valid
    assert 1000 not in book.bids
    assert book.bid_prices[-1] == 990


def test_gap_invalidates_until_snapshot_and_cross_sequence_is_not_gapless():
    book = IntegerL2Book()
    assert book.apply(message()).valid
    assert book.apply(delta(1100, 2, 100000, [["100", "3"]])).valid
    assert not book.apply(delta(1200, 4, 100001, [["100", "4"]])).valid
    assert not book.apply(delta(1300, 5, 100002, [["100", "5"]])).valid
    recovered = book.apply(message(1400, 1, 1))
    assert recovered.valid
    assert recovered.segment == 2
    assert book.counts["update_id_gaps"] == 1


def test_unknown_deeper_key_cannot_expand_certified_prefix():
    book = IntegerL2Book(decision_depth=1)
    assert book.apply(message(bids=[["100", "1"], ["99", "1"]], asks=[["102", "1"]])).valid
    assert book.apply(delta(1100, 2, 101, [["97", "1"]])).valid
    # Unknown unchanged 98 could be better than newly seen 97. Never expose 97.
    result = book.apply(delta(1200, 3, 102, [["100", "0"], ["99", "0"]]))
    assert not result.valid
    assert np.isnan(result.mid)
    assert book.counts["coverage_exhaustions"] == 1


def test_duplicate_invalid_fields_and_crossed_book_fail_closed():
    for changes in [[ ["100", "1"], ["100", "2"] ], [["100", "-1"]], [["100.01", "1"]], [["103", "1"]]]:
        book = IntegerL2Book()
        assert book.apply(message()).valid
        assert not book.apply(delta(1100, 2, 101, changes)).valid
        assert not book.apply(delta(1200, 3, 102, [["100", "1"]])).valid


def test_stale_delta_does_not_refresh_observation_timestamp():
    book = IntegerL2Book()
    assert book.apply(message()).valid
    assert book.apply(delta(1100, 1, 100, [["100", "8"]])) is None
    assert book.last_u == 1
    assert book.counts["stale_deltas_skipped"] == 1


def test_timestamp_regression_is_explicitly_quarantined_without_sorting():
    book = IntegerL2Book()
    assert book.apply(message()).valid
    invalid = book.apply(delta(900, 2, 101, [["100", "2"]]))
    assert not invalid.valid
    assert invalid.ts_ms == 1000
    assert invalid.source_ts_ms == 900
    assert not book.apply(delta(1100, 3, 102)).valid
    assert book.apply(message(1200, 50, 900)).valid


def test_archive_schema_and_prefix_invariance(tmp_path):
    prefix = [message(), delta(1100, 2, 101, [["100", "2"]])]
    source = tmp_path / "prefix.zip"
    archive(source, prefix)
    output = tmp_path / "prefix.npz"
    quality = parse_orderbook(source, output)
    assert quality["emitted_records"] == 2
    assert quality["positive_cadence_ms"]["p50"] == 100
    assert quality["valid_fraction"] == 1
    full_source = tmp_path / "full.zip"
    archive(full_source, prefix + [delta(1200, 3, 102, [["100", "20"]])])
    full_output = tmp_path / "full.npz"
    parse_orderbook(full_source, full_output)
    with np.load(output) as old, np.load(full_output) as full:
        for name in old.files:
            np.testing.assert_array_equal(old[name], full[name][:len(old[name])])
        assert old["ts_ms"].dtype == np.int64
        assert old["valid"].dtype == np.bool_
    assert output.with_suffix(".quality.json").exists()


def test_invalid_observations_block_asof_carry_and_recovery_changes_segment(tmp_path):
    source = tmp_path / "bad.zip"
    archive(source, [message(), delta(1100, 3, 102), delta(1200, 4, 103), message(1300, 50, 500)])
    output = tmp_path / "book.npz"
    quality = parse_orderbook(source, output)
    with np.load(output) as data:
        assert data["valid"].tolist() == [True, False, False, True]
        assert data["segment"].tolist() == [1, -1, -1, 2]
        assert np.isnan(data["mid"][1:3]).all()
    assert quality["counts"]["update_id_gaps"] == 1


def test_unpositionable_json_or_missing_timestamp_aborts_without_output(tmp_path):
    source = tmp_path / "malformed.zip"
    with zipfile.ZipFile(source, "w") as zipped:
        zipped.writestr("test.data", json.dumps(message()) + "\nnot json\n")
    output = tmp_path / "bad.npz"
    with pytest.raises(ArchiveFormatError):
        parse_orderbook(source, output)
    assert not output.exists()
    with pytest.raises(ArchiveFormatError):
        IntegerL2Book().apply({"type": "delta"})


def test_invalid_cts_is_represented_without_int64_overflow(tmp_path):
    raw = message()
    raw["cts"] = 1 << 100
    source = tmp_path / "cts.zip"
    archive(source, [raw])
    output = tmp_path / "cts.npz"
    parse_orderbook(source, output)
    with np.load(output) as data:
        assert not data["valid"][0]
        assert data["cts_ms"][0] == -1


def native_message(ts=1000, u=1, seq=100, kind="snapshot", bids=None, asks=None, depth=2):
    result = message(ts, u, seq, kind,
                     bids if bids is not None else [["100", "1"], ["99", "1"]],
                     asks if asks is not None else [["102", "1"], ["103", "1"]])
    result["topic"] = f"orderbook.{depth}.BTCUSDT"
    return result


def test_native_window_moves_only_after_complete_venue_depth_update():
    native = IntegerL2Book(decision_depth=1, coverage_policy="bybit_native_window")
    assert native.apply(native_message()).valid
    # The venue transmits the new edge even if its resting size did not change.
    # Removing/adding both sides is one atomic event, preserving top-N count.
    shifted = native_message(1100, 2, 101, "delta",
                             [["100", "0"], ["98", "1"]],
                             [["103", "0"], ["101", "1"]])
    assert native.apply(shifted).valid
    assert native.bid_floor == 980
    assert native.ask_ceiling == 1020
    shifted_again = native_message(1200, 3, 102, "delta",
                                   [["99", "0"], ["97", "1"]],
                                   [["102", "0"], ["100", "1"]])
    result = native.apply(shifted_again)
    assert result.valid
    assert result.mid == 99
    assert native.bid_floor == 970
    assert native.ask_ceiling == 1010


def test_native_count_failure_never_trims_or_synthetically_fills():
    for changes in [[ ["98", "1"] ], [["100", "0"]]]:
        native = IntegerL2Book(decision_depth=1, coverage_policy="bybit_native_window")
        assert native.apply(native_message()).valid
        result = native.apply(native_message(1100, 2, 101, "delta", changes, []))
        assert not result.valid
        assert native.counts["native_window_depth_violations"] == 1
        assert native.bid_floor == 990  # Failed update never widens the edge.
        assert not native.apply(native_message(1200, 3, 102, "delta", [], [])).valid
        assert native.apply(native_message(1300, 20, 200)).valid


def test_native_snapshot_requires_full_advertised_depth():
    native = IntegerL2Book(decision_depth=1, coverage_policy="bybit_native_window")
    assert not native.apply(native_message(depth=3)).valid
    assert native.counts["native_window_depth_violations"] == 1


def test_native_mode_still_rejects_missing_messages_and_changed_topic():
    native = IntegerL2Book(decision_depth=1, coverage_policy="bybit_native_window")
    assert native.apply(native_message()).valid
    assert not native.apply(native_message(1100, 3, 102, "delta", [], [])).valid
    assert native.counts["update_id_gaps"] == 1
    assert native.apply(native_message(1200, 10, 200)).valid
    assert not native.apply(native_message(1300, 11, 201, "delta", [], [], depth=3)).valid
    assert native.counts["topic_depth_mismatches"] == 1


def test_generic_initial_prefix_remains_immutable_and_policy_is_explicit():
    generic = IntegerL2Book(decision_depth=1)
    assert generic.coverage_policy == "initial_prefix"
    assert generic.apply(native_message()).valid
    assert generic.apply(native_message(1100, 2, 101, "delta",
                                        [["100", "0"], ["98", "1"]],
                                        [["103", "0"], ["101", "1"]])).valid
    assert generic.bid_floor == 990
    assert not generic.apply(native_message(1200, 3, 102, "delta",
                                            [["99", "0"], ["97", "1"]],
                                            [["102", "0"], ["100", "1"]])).valid
    with pytest.raises(ValueError):
        IntegerL2Book(coverage_policy="infer_from_any_deeper_key")


def test_native_depth_check_occurs_after_whole_atomic_batch():
    native = IntegerL2Book(decision_depth=1, coverage_policy="bybit_native_window")
    assert native.apply(native_message()).valid
    result = native.apply(native_message(1100, 2, 101, "delta",
                                          [["102", "1"], ["99", "0"]],
                                          [["102", "0"], ["104", "1"]]))
    assert result.valid  # Bid insertion transiently crossed prior best ask.
    assert len(native.bids) == len(native.asks) == 2
    assert result.mid == 102.5


def test_parse_orderbook_native_mode_is_requested_and_recorded(tmp_path):
    raw = message()
    raw["topic"] = "orderbook.10.BTCUSDT"
    source = tmp_path / "native.zip"
    archive(source, [raw])
    output = tmp_path / "native.npz"
    quality = parse_orderbook(source, output, coverage_policy="bybit_native_window")
    assert quality["coverage_policy"] == "bybit_native_window"
    assert quality["valid_fraction"] == 1
    assert len(quality["coverage_contract_sources"]) == 3
