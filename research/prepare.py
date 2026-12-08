"""Reconstruct archive books and build strictly past-only research features.

This is exchange-publication-time research under declared latency assumptions.
It does not fabricate collector receive timestamps or an executable backtest.
"""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import zipfile

import numpy as np
import pandas as pd

from research.flow import VpinState, flow_features
from research.orderbook import parse_orderbook


def fingerprint(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_record(record):
    path = Path(record["path"])
    if record.get("status") != "complete" or not record.get("crc_verified"):
        raise ValueError(f"Archive is not verified: {path}")
    if path.stat().st_size != record["bytes"] or fingerprint(path) != record["sha256"]:
        raise ValueError(f"Raw archive no longer matches its download manifest: {path}")


def day_start_ms(date):
    return int(dt.datetime.fromisoformat(date).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


def asof_indices(times, queries):
    """Last observed timestamp <= query. Missing prefixes return -1."""
    return np.searchsorted(times, queries, side="right") - 1


def lookup(times, values, queries, max_age=None):
    if len(times) == 0:
        return np.full(len(queries), np.nan)
    indices = asof_indices(times, queries)
    safe = np.maximum(indices, 0)
    result = np.asarray(values, dtype=float)[safe].copy()
    valid = indices >= 0
    if max_age is not None:
        valid &= queries - times[safe] <= max_age
    result[~valid] = np.nan
    return result


def csv_chunks(path, columns, chunksize=500000):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            if len(archive.namelist()) != 1:
                raise ValueError(f"Expected one CSV member: {path}")
            with archive.open(archive.namelist()[0]) as stream:
                yield from pd.read_csv(stream, usecols=columns, chunksize=chunksize)
    else:
        yield from pd.read_csv(path, usecols=columns, chunksize=chunksize)


def load_trades(record, cache):
    """Keep event time distinct from assumed availability time."""
    path = Path(record["path"])
    validate_record(record)
    cached = cache / f"{record['venue']}_trades_{record['date']}.npz"
    metadata = cached.with_suffix(".json")
    signature = {"raw_sha256": record["sha256"], "reader_version": 1}
    if cached.exists() and metadata.exists() and json.loads(metadata.read_text()).get("signature") == signature:
        return dict(np.load(cached)), json.loads(metadata.read_text())["quality"]
    times, volumes, signs = [], [], []
    regressions = 0
    invalid = 0
    last = -1
    if record["venue"] == "bybit":
        columns = ["timestamp", "side", "size"]
    else:
        columns = ["time", "qty", "is_buyer_maker"]
    for frame in csv_chunks(path, columns):
        if record["venue"] == "bybit":
            # ceil prevents making fractional-ms executions available too early.
            ts = np.ceil(frame["timestamp"].to_numpy(dtype=float) * 1000).astype(np.int64)
            volume = frame["size"].to_numpy(dtype=float)
            side = frame["side"].map({"Buy": 1, "Sell": -1}).to_numpy(dtype=float)
        else:
            ts = frame["time"].to_numpy(dtype=np.int64)
            volume = frame["qty"].to_numpy(dtype=float)
            maker = frame["is_buyer_maker"]
            if maker.dtype != bool:
                maker = maker.astype(str).str.lower().map({"true": True, "false": False})
                if maker.isna().any():
                    raise ValueError("Invalid Binance aggressor-side flag")
            side = np.where(maker.to_numpy(), -1, 1)
        good = np.isfinite(volume) & (volume > 0) & np.isin(side, [-1, 1]) & (ts > 0)
        invalid += int((~good).sum())
        if not good.all():
            raise ValueError(f"Invalid trade rows: {path}")
        regressions += int((np.diff(ts) < 0).sum()) + int(len(ts) > 0 and ts[0] < last)
        if len(ts):
            last = int(ts[-1])
        times.append(ts)
        volumes.append(volume)
        signs.append(side.astype(np.int8))
    ts = np.concatenate(times)
    volume = np.concatenate(volumes)
    side = np.concatenate(signs)
    # Explicit event-time canonicalization, not a reconstruction of actual receipt.
    order = np.argsort(ts, kind="stable")
    arrays = {"ts_ms": ts[order], "volume": volume[order], "side": side[order]}
    quality = {"rows": len(ts), "invalid_rows": invalid,
               "timestamp_regressions_before_event_time_sort": regressions,
               "first_ts_ms": int(ts.min()), "last_ts_ms": int(ts.max()),
               "volume_btc": float(volume.sum()), "source_time": "execution",
               "timestamp_order_policy": "stable execution-time canonicalization; no receive-time claim"}
    np.savez_compressed(cached, **arrays)
    metadata.write_text(json.dumps({"signature": signature, "quality": quality}, indent=2) + "\n")
    return arrays, quality


def load_leader(record, cache):
    validate_record(record)
    cached = cache / f"binance_bookTicker_{record['date']}.npz"
    metadata = cached.with_suffix(".json")
    signature = {"raw_sha256": record["sha256"], "reader_version": 1}
    if cached.exists() and metadata.exists() and json.loads(metadata.read_text()).get("signature") == signature:
        return dict(np.load(cached)), json.loads(metadata.read_text())["quality"]
    times, mids, ids = [], [], []
    regressions = 0
    last = -1
    for frame in csv_chunks(Path(record["path"]), ["update_id", "best_bid_price", "best_ask_price", "event_time"]):
        ts = frame["event_time"].to_numpy(dtype=np.int64)
        bid = frame["best_bid_price"].to_numpy(dtype=float)
        ask = frame["best_ask_price"].to_numpy(dtype=float)
        if not ((bid > 0) & (ask > bid) & np.isfinite(bid) & np.isfinite(ask)).all():
            raise ValueError("Invalid/crossed Binance bookTicker")
        regressions += int((np.diff(ts) < 0).sum()) + int(len(ts) > 0 and ts[0] < last)
        if len(ts):
            last = int(ts[-1])
        times.append(ts)
        mids.append((bid + ask) / 2)
        ids.append(frame["update_id"].to_numpy(dtype=np.int64))
    ts = np.concatenate(times)
    mid = np.concatenate(mids)
    update_ids = np.concatenate(ids)
    order = np.argsort(ts, kind="stable")
    arrays = {"ts_ms": ts[order], "mid": mid[order]}
    quality = {"rows": len(ts), "first_ts_ms": int(ts.min()), "last_ts_ms": int(ts.max()),
               "timestamp_regressions_before_event_time_sort": regressions,
               "update_id_regressions_in_file": int((np.diff(update_ids) < 0).sum()),
               "source_time": "exchange event/publication time",
               "timestamp_order_policy": "stable event-time canonicalization; no receive-time claim"}
    np.savez_compressed(cached, **arrays)
    metadata.write_text(json.dumps({"signature": signature, "quality": quality}, indent=2) + "\n")
    return arrays, quality


def return_bps(current, previous):
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10000 * np.log(current / previous)


def build_day(book, leader, trades, anchors, protocol, vpin_times, vpin_values):
    """Features are prefix invariant; only label columns read future books."""
    age = protocol["book_max_age_ms"]
    quantum = protocol["strict_availability_quantum_ms"]
    times = book["ts_ms"]
    if not len(times):
        raise ValueError("An empty orderbook day cannot supply research labels")
    gap_counts = np.concatenate(([0], np.cumsum(np.diff(times) > age)))
    feature_time = anchors - quantum
    indices = asof_indices(times, feature_time)
    safe = np.maximum(indices, 0)
    healthy = (indices >= 0) & book["valid"][safe].astype(bool) & (anchors - times[safe] <= age)
    table = {"t_ms": anchors, "book_age_ms": anchors - times[safe]}
    for name in ("obi1", "obi5", "obi10"):
        values = book[name][safe].astype(float).copy()
        values[~healthy] = np.nan
        table[name] = values
    past_mid = lookup(times, book["mid"], feature_time, age)
    past_100 = lookup(times, book["mid"], feature_time - 100, age)
    past_1000 = lookup(times, book["mid"], feature_time - 1000, age)
    table["own_ret_100ms"] = return_bps(past_mid, past_100)
    table["own_absret_1s"] = np.abs(return_bps(past_mid, past_1000))
    for window, name in [(100, "own_ret_100ms"), (1000, "own_absret_1s")]:
        previous_i = asof_indices(times, feature_time - window)
        previous_safe = np.maximum(previous_i, 0)
        same_segment = (previous_i >= 0) & book["valid"][previous_safe].astype(bool)
        same_segment &= book["segment"][previous_safe] == book["segment"][safe]
        same_segment &= gap_counts[previous_safe] == gap_counts[safe]
        table[name][~same_segment] = np.nan
    table.update(flow_features(trades["availability_ms"], trades["volume"], trades["side"], anchors))
    if len(vpin_times):
        table["vpin"] = lookup(np.asarray(vpin_times), np.asarray(vpin_values), feature_time)
    else:
        table["vpin"] = np.full(len(anchors), np.nan)
    for delay in protocol["leader_assumed_delays_ms"]:
        now = lookup(leader["ts_ms"], leader["mid"], feature_time - delay, protocol["leader_max_age_ms"])
        previous = lookup(leader["ts_ms"], leader["mid"], feature_time - delay - 100, protocol["leader_max_age_ms"])
        table[f"leader_ret_100ms_d{delay}"] = return_bps(now, previous)
    current_i = asof_indices(times, anchors)
    current_safe = np.maximum(current_i, 0)
    table["mid"] = lookup(times, book["mid"], anchors, age)
    # No label or trailing-return control may bridge a source interval whose
    # length exceeds the declared freshness threshold, even if endpoints exist.
    for horizon in protocol["horizons_ms"]:
        end = anchors + horizon
        future_i = asof_indices(times, end)
        future_safe = np.maximum(future_i, 0)
        valid = healthy & (current_i >= 0) & (future_i >= 0)
        valid &= book["valid"][current_safe].astype(bool) & book["valid"][future_safe].astype(bool)
        valid &= (anchors - times[current_safe] <= age) & (end - times[future_safe] <= age)
        valid &= (book["segment"][safe] == book["segment"][current_safe])
        valid &= (book["segment"][current_safe] == book["segment"][future_safe])
        valid &= gap_counts[current_safe] == gap_counts[future_safe]
        # A file ending before the requested endpoint does not establish a label.
        valid &= end <= times[-1]
        values = return_bps(book["mid"][future_safe], book["mid"][current_safe])
        values[~valid] = np.nan
        table[f"y_{horizon}"] = values
    for name in ("own_ret_100ms", "own_absret_1s", "vpin", "signed_flow", "trade_intensity_1s"):
        table[name][~healthy] = np.nan
    return pd.DataFrame(table)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    parser.add_argument("--protocol", type=Path, default=Path("research/protocol.json"))
    parser.add_argument("--output", type=Path, default=Path("data/processed"))
    parser.add_argument("--cache", type=Path, default=Path("data/cache"))
    parser.add_argument("--quality", type=Path, default=Path("data/quality.json"))
    args = parser.parse_args(argv)
    manifest = json.loads(args.manifest.read_text())
    protocol = json.loads(args.protocol.read_text())
    if manifest["status"] != "complete" or len(manifest["files"]) != len(protocol["dates"]) * 4:
        raise ValueError("Need all four verified products for every declared day")
    records = {(row["date"], row["venue"], row["kind"]): row for row in manifest["files"]}
    if any(row["status"] != "complete" for row in records.values()):
        raise ValueError("Manifest contains incomplete files")
    args.output.mkdir(parents=True, exist_ok=True)
    args.cache.mkdir(parents=True, exist_ok=True)
    first = protocol["dates"][0]
    first_trades, _ = load_trades(records[first, "bybit", "trades"], args.cache)
    start = day_start_ms(first)
    calibration_end = start + protocol["vpin_calibration_hours"] * 3600000
    calibration = (first_trades["ts_ms"] >= start) & (first_trades["ts_ms"] < calibration_end)
    bucket_volume = float(first_trades["volume"][calibration].sum() / 60)
    if bucket_volume <= 0:
        raise ValueError("No positive calibration volume")
    vpin = VpinState(bucket_volume, protocol["vpin_completed_buckets"])
    vpin_times, vpin_values = [], []
    previous_trade_tail = None
    quality = {"protocol_sha256": fingerprint(args.protocol), "manifest_sha256": fingerprint(args.manifest),
               "source_sha256": {str(path): fingerprint(path) for path in
                                 [Path("research/prepare.py"), Path("research/orderbook.py"), Path("research/flow.py")]},
               "bucket_volume_btc": bucket_volume, "calibration_end_ms": calibration_end,
               "time_claim": "exchange publication-time asof with declared latency assumptions, not observed receipt-time causality",
               "days": {}}
    for date in protocol["dates"]:
        print(f"Preparing {date}", flush=True)
        book_record = records[date, "bybit", "orderbook"]
        book_path = args.cache / f"bybit_book_{date}.npz"
        parser_stamp = book_path.with_suffix(".source.json")
        validate_record(book_record)
        book_signature = {"raw_sha256": book_record["sha256"], "parser_sha256": fingerprint(Path("research/orderbook.py")),
                          "coverage_policy": protocol["orderbook_coverage_policy"]}
        if not book_path.exists() or not parser_stamp.exists() or json.loads(parser_stamp.read_text()) != book_signature:
            book_quality = parse_orderbook(Path(book_record["path"]), book_path,
                                           coverage_policy=protocol["orderbook_coverage_policy"])
            parser_stamp.write_text(json.dumps(book_signature, indent=2) + "\n")
        else:
            book_quality = json.loads(book_path.with_suffix(".quality.json").read_text())
        book = dict(np.load(book_path))
        leader, leader_quality = load_leader(records[date, "binance", "bookTicker"], args.cache)
        trades, trade_quality = load_trades(records[date, "bybit", "trades"], args.cache)
        _, binance_trades_quality = load_trades(records[date, "binance", "trades"], args.cache)
        trades["availability_ms"] = trades["ts_ms"] + protocol["trade_assumed_publication_delay_ms"]
        for timestamp, volume, side in zip(trades["availability_ms"], trades["volume"], trades["side"]):
            if timestamp < calibration_end + protocol["trade_assumed_publication_delay_ms"]:
                continue
            value = vpin.update(int(timestamp), float(volume), int(side))
            if value is not None:
                vpin_times.append(int(timestamp))
                vpin_values.append(value)
        anchors = np.arange(day_start_ms(date), day_start_ms(date) + 86400000, protocol["grid_ms"], dtype=np.int64)
        anchors = anchors[anchors > calibration_end + protocol["trade_assumed_publication_delay_ms"]]
        flow_input = {name: trades[name] for name in ("availability_ms", "volume", "side")}
        if previous_trade_tail is not None:
            flow_input = {name: np.concatenate((previous_trade_tail[name], flow_input[name]))
                          for name in flow_input}
        frame = build_day(book, leader, flow_input, anchors, protocol, vpin_times, vpin_values)
        # Preserve yesterday's delayed arrivals and past-only one-second window.
        # Do not silently substitute zero for unprovided prior-day trade history.
        next_day = day_start_ms(date) + 86400000
        tail_mask = trades["availability_ms"] >= next_day - 1000
        previous_trade_tail = {name: trades[name][tail_mask] for name in flow_input}
        destination = args.output / f"{date}.parquet"
        frame.to_parquet(destination, index=False, compression="zstd")
        per_day = {"orderbook": book_quality, "bybit_trades": trade_quality,
                   "binance_bookTicker": leader_quality, "binance_trades": binance_trades_quality,
                   "anchors": len(frame), "processed_sha256": fingerprint(destination),
                   "features_missing_fraction": {name: float(frame[name].isna().mean()) for name in ["obi5", "vpin", "leader_ret_100ms_d50"]},
                   "label_nan_fraction": {str(h): float(frame[f"y_{h}"].isna().mean()) for h in protocol["horizons_ms"]},
                   "label_zero_fraction_finite": {str(h): float((frame[f"y_{h}"].dropna() == 0).mean()) for h in protocol["horizons_ms"]},
                   "vpin_completed_buckets_cumulative": vpin.completed_buckets}
        quality["days"][date] = per_day
        args.quality.parent.mkdir(parents=True, exist_ok=True)
        args.quality.write_text(json.dumps(quality, indent=2) + "\n")
        print(f"Wrote {destination}: {len(frame):,} anchors", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
