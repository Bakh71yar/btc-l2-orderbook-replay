"""Prepare verified archive caches as downloads complete; no model evaluation."""

import argparse
import json
from pathlib import Path
import time

from research.orderbook import parse_orderbook
from research.prepare import fingerprint, load_leader, load_trades, validate_record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    parser.add_argument("--protocol", type=Path, default=Path("research/protocol.json"))
    parser.add_argument("--cache", type=Path, default=Path("data/cache"))
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--max-wait", type=int, default=7200)
    args = parser.parse_args(argv)
    args.cache.mkdir(parents=True, exist_ok=True)
    protocol = json.loads(args.protocol.read_text())
    done = set()
    started = time.monotonic()
    while True:
        manifest = json.loads(args.manifest.read_text())
        for record in manifest["files"]:
            key = record["relative_path"]
            if record["status"] != "complete" or key in done:
                continue
            print(f"Caching verified {record['date']} {record['venue']} {record['kind']}", flush=True)
            if record["kind"] == "orderbook":
                destination = args.cache / f"bybit_book_{record['date']}.npz"
                stamp = destination.with_suffix(".source.json")
                signature = {"raw_sha256": record["sha256"],
                             "parser_sha256": fingerprint(Path("research/orderbook.py")),
                             "coverage_policy": protocol["orderbook_coverage_policy"]}
                if not destination.exists() or not stamp.exists() or json.loads(stamp.read_text()) != signature:
                    validate_record(record)
                    quality = parse_orderbook(Path(record["path"]), destination,
                                              coverage_policy=protocol["orderbook_coverage_policy"])
                    stamp.write_text(json.dumps(signature, indent=2) + "\n")
                    print(json.dumps({"date": record["date"], "book_quality": quality}), flush=True)
            elif record["kind"] == "bookTicker":
                _, quality = load_leader(record, args.cache)
                print(json.dumps(quality), flush=True)
            elif record["kind"] == "trades":
                _, quality = load_trades(record, args.cache)
                print(json.dumps(quality), flush=True)
            else:
                raise ValueError(f"Unsupported archive product: {record['kind']}")
            done.add(key)
        expected = manifest["requested"]["expected_files"]
        if manifest["status"] == "complete" and len(done) == expected:
            print(f"Cached all {expected} verified archives", flush=True)
            return 0
        if manifest["status"] == "partial":
            raise RuntimeError("Archive download ended partially; inspect manifest before retry")
        if not args.watch:
            print(f"Cached {len(done)} currently verified archives; downloads are incomplete", flush=True)
            return 0
        if time.monotonic() - started >= args.max_wait:
            raise TimeoutError("Cache watcher timed out while waiting for verified archives")
        time.sleep(10)  # Background process; the chat's execution tool yields immediately.


if __name__ == "__main__":
    raise SystemExit(main())
