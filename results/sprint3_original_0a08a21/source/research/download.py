"""Download complete public market-data days with resumable, verified files.

No ZIP is loaded into RAM or extracted. Files become visible without a .part
suffix only after length, stream CRC and available official checksum validation.
"""

import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
import zipfile


def build_specs(start, end, symbol="BTCUSDT"):
    """Return the four archive products for each inclusive UTC calendar day."""
    if not re.fullmatch(r"[A-Z0-9]{3,30}", symbol):
        raise ValueError("Invalid archive symbol")
    first, last = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    if last < first:
        raise ValueError("end must be on or after start")
    specs = []
    for offset in range((last - first).days + 1):
        day = (first + dt.timedelta(days=offset)).isoformat()
        products = [
            ("bybit", "linear", "orderbook", f"{day}_{symbol}_ob500.data.zip",
             f"https://quote-saver.bycsi.com/orderbook/linear/{symbol}/{day}_{symbol}_ob500.data.zip"),
            ("bybit", "linear", "trades", f"{symbol}{day}.csv.gz",
             f"https://public.bybit.com/trading/{symbol}/{symbol}{day}.csv.gz"),
        ]
        for kind in ("bookTicker", "trades"):
            name = f"{symbol}-{kind}-{day}.zip"
            products.append(("binance", "um", kind, name,
                             f"https://data.binance.vision/data/futures/um/daily/{kind}/{symbol}/{name}"))
        for venue, market, kind, name, url in products:
            specs.append({"date": day, "symbol": symbol, "venue": venue,
                          "market": market, "kind": kind, "url": url,
                          "relative_path": f"{venue}/{kind}/{symbol}/{name}"})
    return specs


def curl_small(url, head=False):
    args = ["curl", "--fail", "--location", "--silent", "--show-error",
            "--connect-timeout", "15", "--max-time", "30", "--retry", "2"]
    if head:
        args.append("--head")
    else:
        args.extend(["--max-filesize", "1048576"])
    result = subprocess.run(args + [url], capture_output=True, check=True,
                            text=True, timeout=100)
    return result.stdout


def remote_metadata(url):
    # Redirect responses can contain several header blocks; the final block is
    # authoritative. Header names are case insensitive.
    text = curl_small(url, head=True).replace("\r\n", "\n")
    blocks = [block for block in text.split("\n\n") if block.strip()]
    headers = {}
    for line in blocks[-1].splitlines()[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    length = headers.get("content-length")
    return {"head_length": int(length) if length is not None else None,
            "etag": headers.get("etag"), "last_modified": headers.get("last-modified")}


def official_checksum(spec):
    if spec["venue"] != "binance":
        return None
    text = curl_small(spec["url"] + ".CHECKSUM").strip()
    fields = text.split()
    if (len(fields) != 2 or not re.fullmatch(r"[a-fA-F0-9]{64}", fields[0]) or
            fields[1].lstrip("*") != Path(spec["relative_path"]).name):
        raise ValueError("Invalid official checksum document")
    return fields[0].lower()


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_crc(path, archive_name):
    if archive_name.endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != 1 or archive.getinfo(names[0]).is_dir():
                raise ValueError("Expected one regular archive member")
            bad = archive.testzip()  # Streaming decompression and CRC validation.
            if bad is not None:
                raise ValueError(f"ZIP CRC failure: {bad}")
    elif archive_name.endswith(".gz"):
        with gzip.open(path, "rb") as stream:
            while stream.read(1024 * 1024):
                pass  # Reading the trailer validates gzip CRC and length.
    else:
        raise ValueError("Unsupported archive extension")


def download_one(spec, output, timeout):
    start = time.monotonic()
    path = output / spec["relative_path"]
    partial = path.with_name(path.name + ".part")
    record = dict(spec, path=str(path), status="failed")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        metadata = remote_metadata(spec["url"])
        record.update(metadata)
        expected = official_checksum(spec)
        record["official_sha256"] = expected
        record["checksum_source"] = spec["url"] + ".CHECKSUM" if expected else None
        record["downloaded_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        # A previously completed file is re-hashed, and official hashes still
        # fetched. Local self-generated Bybit hashes are provenance, not source
        # authenticity attestations.
        candidate = path if path.exists() else partial
        if path.exists():
            record["reused_existing"] = True
        elif not (partial.exists() and metadata["head_length"] is not None and
                  partial.stat().st_size == metadata["head_length"]):
            if (partial.exists() and metadata["head_length"] is not None and
                    partial.stat().st_size > metadata["head_length"]):
                raise ValueError("Partial file is larger than remote object; inspect before retry")
            args = ["curl", "--fail", "--location", "--silent", "--show-error",
                    "--connect-timeout", "20", "--max-time", str(timeout),
                    "--retry", "3", "--retry-delay", "2", "--continue-at", "-",
                    "--output", str(partial), spec["url"]]
            run = subprocess.run(args, capture_output=True, text=True,
                                 timeout=timeout * 4 + 30)
            if run.returncode != 0:
                raise RuntimeError(f"curl exit {run.returncode}: {run.stderr.strip()}")
        size = candidate.stat().st_size
        if metadata["head_length"] is not None and size != metadata["head_length"]:
            raise ValueError(f"Length mismatch: local {size}, remote {metadata['head_length']}")
        digest = sha256_file(candidate)
        if expected is not None and digest != expected:
            raise ValueError(f"Official SHA256 mismatch for {path.name}")
        verify_crc(candidate, path.name)
        if candidate == partial:
            os.replace(partial, path)
        record.update(status="complete", bytes=size, sha256=digest, crc_verified=True)
    except Exception as error:
        record["error"] = f"{type(error).__name__}: {error}"
        record["partial_bytes"] = partial.stat().st_size if partial.exists() else 0
    record["elapsed_seconds"] = round(time.monotonic() - start, 3)
    return record


def write_manifest(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(content, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2024-01-08")
    parser.add_argument("--end", default="2024-01-11")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--output", type=Path, default=Path("data/raw"))
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.json"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= 8 or args.timeout < 1:
        parser.error("workers must be in [1,8] and timeout must be positive")
    try:
        specs = build_specs(args.start, args.end, args.symbol)
    except ValueError as error:
        parser.error(str(error))
    manifest = {"schema_version": 1,
                "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                "requested": {"start": args.start, "end": args.end, "symbol": args.symbol,
                              "workers": args.workers, "expected_files": len(specs)},
                "notes": ["Binance hashes are fetched from official CHECKSUM files",
                          "Bybit has no independently verified official checksum here",
                          "ZIP/gzip CRC is verified by full streaming decompression",
                          "Archive exchange timestamps are not local receive timestamps"],
                "status": "planned" if args.plan_only else "downloading", "files": []}
    if args.plan_only:
        print(json.dumps(dict(manifest, files=specs), indent=2))
        return 0
    write_manifest(args.manifest, manifest)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = {pool.submit(download_one, spec, args.output, args.timeout): spec for spec in specs}
        for future in concurrent.futures.as_completed(jobs):
            record = future.result()
            manifest["files"].append(record)
            manifest["files"].sort(key=lambda row: (row["date"], row["venue"], row["kind"]))
            write_manifest(args.manifest, manifest)
            print(json.dumps({key: record.get(key) for key in
                              ("date", "venue", "kind", "status", "bytes", "elapsed_seconds", "error")}),
                  flush=True)
    failed = sum(record["status"] != "complete" for record in manifest["files"])
    manifest["status"] = "complete" if failed == 0 else "partial"
    manifest["completed_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    write_manifest(args.manifest, manifest)
    print(f"Completed {len(specs) - failed}/{len(specs)} verified files", flush=True)
    return int(failed != 0)


if __name__ == "__main__":
    raise SystemExit(main())
