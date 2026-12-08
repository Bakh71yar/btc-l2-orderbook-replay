"""Archive integrity regressions. All network and downloader I/O is local/mocked."""

import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import zipfile

import pytest

from research import download


def archive_bytes(kind="gzip"):
    payload = b"timestamp,side\n1704672000.1,Buy\n"
    if kind == "gzip":
        return gzip.compress(payload)
    output = io.BytesIO()
    # Stored bytes make intentional CRC corruption precise and format-independent.
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("trades.csv", payload)
    return output.getvalue()


def spec_for(venue="bybit"):
    specs = download.build_specs("2024-01-08", "2024-01-08")
    return next(row for row in specs if row["venue"] == venue and row["kind"] == "trades")


def mock_metadata(monkeypatch, payload, checksum=None):
    monkeypatch.setattr(download, "remote_metadata", lambda url: {
        "head_length": len(payload), "etag": '"test-etag"', "last_modified": None})
    monkeypatch.setattr(download, "official_checksum", lambda spec: checksum)


def fake_transfer(monkeypatch, payload, calls):
    def run(args, **kwargs):
        assert args[0] == "curl"
        assert args[args.index("--continue-at") + 1] == "-"
        destination = Path(args[args.index("--output") + 1])
        assert destination.name.endswith(".part")
        calls.append(destination)
        destination.write_bytes(payload)
        return subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(download.subprocess, "run", run)


def forbid_transfer(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Unexpected network/download subprocess")
    monkeypatch.setattr(download.subprocess, "run", unexpected)


def test_plan_has_four_distinct_products_per_utc_day():
    specs = download.build_specs("2024-01-08", "2024-01-11")
    assert len(specs) == 16
    assert len({row["relative_path"] for row in specs}) == 16
    assert len({row["url"] for row in specs}) == 16
    for day in ("2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11"):
        assert {(row["venue"], row["kind"]) for row in specs if row["date"] == day} == {
            ("bybit", "orderbook"), ("bybit", "trades"),
            ("binance", "bookTicker"), ("binance", "trades")}


@pytest.mark.parametrize("start,end,symbol", [
    ("2024-01-11", "2024-01-08", "BTCUSDT"),
    ("2024-02-30", "2024-03-01", "BTCUSDT"),
    ("not-a-date", "2024-01-08", "BTCUSDT"),
    ("2024-01-08", "2024-01-08", "../BTCUSDT"),
    ("2024-01-08", "2024-01-08", "BTC/USDT"),
    ("2024-01-08", "2024-01-08", "BTCUSDT;id"),
])
def test_invalid_dates_and_path_like_symbols_cannot_form_download_plan(start, end, symbol):
    with pytest.raises(ValueError):
        download.build_specs(start, end, symbol)


@pytest.mark.parametrize("kind,suffix", [("gzip", ".csv.gz"), ("zip", ".zip")])
def test_real_archive_crc_validation_accepts_valid_streams(tmp_path, kind, suffix):
    path = tmp_path / ("archive" + suffix)
    path.write_bytes(archive_bytes(kind))
    download.verify_crc(path, path.name)


@pytest.mark.parametrize("kind,suffix", [("gzip", ".csv.gz"), ("zip", ".zip")])
def test_real_crc_validation_rejects_corruption(tmp_path, kind, suffix):
    payload = bytearray(archive_bytes(kind))
    if kind == "gzip":
        payload[-8] ^= 1  # CRC trailer only; compressed data remains decodable.
    else:
        index = payload.index(b"1704672000.1")
        payload[index] ^= 1  # Keep ZIP structure, violate its recorded member CRC.
    path = tmp_path / ("archive" + suffix)
    path.write_bytes(payload)
    with pytest.raises((ValueError, OSError, zipfile.BadZipFile)):
        download.verify_crc(path, path.name)


def test_completed_name_is_not_exposed_until_crc_and_hash_verification(tmp_path, monkeypatch):
    spec = spec_for()
    payload = archive_bytes()
    mock_metadata(monkeypatch, payload)
    calls = []
    fake_transfer(monkeypatch, payload, calls)
    final = tmp_path / spec["relative_path"]
    original_verify = download.verify_crc
    crc_calls = []

    def inspect_before_promotion(path, archive_name):
        assert not final.exists()
        assert path.name.endswith(".part")
        crc_calls.append(path)
        original_verify(path, archive_name)

    monkeypatch.setattr(download, "verify_crc", inspect_before_promotion)
    record = download.download_one(spec, tmp_path, timeout=1)
    assert record["status"] == "complete"
    assert record["sha256"] == hashlib.sha256(payload).hexdigest()
    assert record["bytes"] == len(payload)
    assert record["crc_verified"] is True
    assert len(calls) == len(crc_calls) == 1
    assert final.read_bytes() == payload
    assert not final.with_name(final.name + ".part").exists()


def test_crc_failure_keeps_partial_and_never_advertises_completed_file(tmp_path, monkeypatch):
    payload = bytearray(archive_bytes())
    payload[-8] ^= 1
    payload = bytes(payload)
    spec = spec_for()
    mock_metadata(monkeypatch, payload)
    fake_transfer(monkeypatch, payload, [])
    record = download.download_one(spec, tmp_path, 1)
    final = tmp_path / spec["relative_path"]
    assert record["status"] == "failed"
    assert "CRC" in record["error"]
    assert record["partial_bytes"] == len(payload)
    assert not final.exists()
    assert final.with_name(final.name + ".part").exists()


def test_official_hash_mismatch_blocks_promotion_even_with_valid_zip_crc(tmp_path, monkeypatch):
    payload = archive_bytes("zip")
    spec = spec_for("binance")
    mock_metadata(monkeypatch, payload, checksum="0" * 64)
    fake_transfer(monkeypatch, payload, [])
    record = download.download_one(spec, tmp_path, 1)
    final = tmp_path / spec["relative_path"]
    assert record["status"] == "failed"
    assert "Official SHA256 mismatch" in record["error"]
    assert not final.exists()
    assert final.with_name(final.name + ".part").exists()


def test_complete_length_partial_is_verified_and_promoted_without_download(tmp_path, monkeypatch):
    payload = archive_bytes()
    spec = spec_for()
    mock_metadata(monkeypatch, payload)
    forbid_transfer(monkeypatch)
    final = tmp_path / spec["relative_path"]
    partial = final.with_name(final.name + ".part")
    partial.parent.mkdir(parents=True)
    partial.write_bytes(payload)
    record = download.download_one(spec, tmp_path, 1)
    assert record["status"] == "complete"
    assert record["crc_verified"]
    assert final.read_bytes() == payload
    assert not partial.exists()


def test_reused_completed_archive_is_rehashed_and_crc_checked(tmp_path, monkeypatch):
    payload = archive_bytes("zip")
    spec = spec_for("binance")
    expected = hashlib.sha256(payload).hexdigest()
    mock_metadata(monkeypatch, payload, checksum=expected)
    forbid_transfer(monkeypatch)
    final = tmp_path / spec["relative_path"]
    final.parent.mkdir(parents=True)
    final.write_bytes(payload)
    original_verify = download.verify_crc
    verified = []

    def verify(path, archive_name):
        verified.append(path)
        original_verify(path, archive_name)

    monkeypatch.setattr(download, "verify_crc", verify)
    record = download.download_one(spec, tmp_path, 1)
    assert record["status"] == "complete"
    assert record["reused_existing"] is True
    assert record["sha256"] == record["official_sha256"] == expected
    assert verified == [final]


def test_wrong_length_download_is_failed_before_completed_promotion(tmp_path, monkeypatch):
    payload = archive_bytes()
    spec = spec_for()
    mock_metadata(monkeypatch, payload + b"missing byte")
    fake_transfer(monkeypatch, payload, [])
    record = download.download_one(spec, tmp_path, 1)
    assert record["status"] == "failed"
    assert "Length mismatch" in record["error"]
    assert not (tmp_path / spec["relative_path"]).exists()


def test_manifest_replaces_old_version_only_after_complete_json_is_written(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    path.write_text('{"status":"old"}\n')
    original_replace = download.os.replace
    calls = []

    def replace(source, destination):
        assert json.loads(path.read_text()) == {"status": "old"}
        assert json.loads(Path(source).read_text()) == {"status": "complete", "files": [1, 2]}
        calls.append((source, destination))
        original_replace(source, destination)

    monkeypatch.setattr(download.os, "replace", replace)
    download.write_manifest(path, {"status": "complete", "files": [1, 2]})
    assert len(calls) == 1
    assert json.loads(path.read_text()) == {"status": "complete", "files": [1, 2]}
    assert not path.with_name(path.name + ".tmp").exists()


def test_failed_manifest_replace_preserves_previous_json(tmp_path, monkeypatch):
    path = tmp_path / "manifest.json"
    path.write_text('{"status":"old"}\n')

    def fail(source, destination):
        raise OSError("simulated atomic replace failure")

    monkeypatch.setattr(download.os, "replace", fail)
    with pytest.raises(OSError):
        download.write_manifest(path, {"status": "complete"})
    assert json.loads(path.read_text()) == {"status": "old"}
