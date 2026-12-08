#!/usr/bin/env python3
"""Archive release latency summaries with a bounded external process lifetime."""

import argparse
import csv
import datetime
import hashlib
import json
import platform
from pathlib import Path
import subprocess
import sys


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", default="build")
    parser.add_argument("--output", required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--samples", type=int, default=200000)
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    if args.runs < 1 or args.timeout <= 0 or not 1000 <= args.samples <= 2000000:
        parser.error("Require runs >= 1, timeout > 0, samples in [1000, 2000000]")
    root = Path(__file__).resolve().parents[1]
    build = (root / args.build).resolve()
    output = (root / args.output).resolve()
    # Refuse to overwrite any previous evidence, including partial failed runs.
    output.mkdir(parents=True, exist_ok=False)
    command = [str(build / "latency_bench"), "--samples", str(args.samples)]
    files = [*sorted((root / "include").rglob("*.hpp")),
             *sorted((root / "tests").rglob("*.cpp")),
             root / "benchmarks/latency_bench.cpp", root / "CMakeLists.txt",
             root / "cmake/CheckUbsanGate.cmake", Path(__file__).resolve()]
    manifest = {
        "recorded_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "os": platform.platform(), "machine": platform.machine(),
        "compiler": subprocess.check_output(["clang++", "--version"], text=True),
        "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "source_sha256": {str(p.relative_to(root)): sha256(p) for p in files},
        "benchmark_binary_sha256": sha256(build / "latency_bench"),
        "compile_commands": json.loads((build / "compile_commands.json").read_text()),
        "command": command, "external_timeout_seconds": args.timeout, "runs": [],
        "canonical_run": "run_01.csv; first by order, not best latency",
        "constraints": ["Unpinned threads; scheduler/DVFS/background load uncontrolled",
                        "Synthetic warm-cache workload; timer overhead included",
                        "Individual durations not archived; per-run summaries only",
                        "Guarded pipeline case is same-thread, not one-way feed latency"],
    }
    expected_checksums = None
    result_code = 0
    for index in range(1, args.runs + 1):
        prefix = output / f"run_{index:02}"
        record = {"index": index, "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        try:
            run = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=args.timeout)
            stdout, stderr, status = run.stdout, run.stderr, run.returncode
        except subprocess.TimeoutExpired as error:
            def decode(value):
                return value.decode(errors="replace") if isinstance(value, bytes) else (value or "")
            stdout, stderr, status = decode(error.stdout), decode(error.stderr), 124
            stderr += "\nExternal benchmark timeout expired.\n"
        prefix.with_suffix(".csv").write_text(stdout)
        prefix.with_suffix(".metadata.txt").write_text(stderr)
        record["returncode"] = status
        record["csv_sha256"] = sha256(prefix.with_suffix(".csv"))
        manifest["runs"].append(record)
        (output / "environment.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"Run {index}: status={status}\n{stdout}{stderr}", flush=True)
        if status != 0:
            result_code = 1
            break
        rows = list(csv.DictReader(stdout.splitlines()))
        if len(rows) != 8:
            raise RuntimeError("Expected eight complete workload summaries")
        checksums = {row["benchmark"]: row["checksum"] for row in rows}
        if expected_checksums is not None and checksums != expected_checksums:
            raise RuntimeError("Benchmark result checksums changed across repetitions")
        expected_checksums = checksums
        for row in rows:
            values = [int(row[name]) for name in ("min_ns", "p50_ns", "p99_ns", "p999_ns", "max_ns")]
            if values != sorted(values):
                raise RuntimeError("Unordered percentile summary")
    return result_code


if __name__ == "__main__":
    sys.exit(main())
