"""Read-only independent reconciliation of frozen Sprint 3 execution evidence.

Run from the repository root. This does not rerun raw event replay, reprice a
strategy differently, or overwrite results/sprint3.
"""

import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd


ROOT = Path("results/sprint3")
OUT = Path(__file__).resolve().parent


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def residual(actual, expected):
    return float(np.max(np.abs(np.asarray(actual) - np.asarray(expected))))


def main():
    verification = json.loads((ROOT / "verification.json").read_text())
    hashes = {}
    for field in ("source_sha256", "post_run_input_sha256", "artifact_sha256"):
        hashes[field] = {}
        for name, digest in verification[field].items():
            path = ROOT / name if field == "artifact_sha256" else Path(name)
            hashes[field][name] = sha256(path) == digest
        assert all(hashes[field].values()), field
    frozen = subprocess.check_output(["git", "show", "a06100b:research/backtest.py"])
    assert frozen == Path("research/backtest.py").read_bytes()
    config = json.loads(Path("research/sprint3_protocol.json").read_text())
    daily = pd.read_csv(ROOT / "daily_metrics.csv")
    aggregate = pd.read_csv(ROOT / "aggregate_metrics.csv")
    assert len(daily) == 90 and len(aggregate) == 30
    summaries = []
    errors = {name: 0.0 for name in (
        "fill_mid_ticks2", "markout_mid_ticks2", "spread_usdt", "adverse_cost_usdt",
        "drift_usdt", "cash_units", "inventory_mark_units", "funding_usdt",
        "scenario_net_usdt", "fees_usdt", "daily_risk", "aggregate_risk")}
    books = {}
    terminal_ties = []
    for day in config["oos_days"]:
        with np.load(f"data/cache/bybit_book_{day}.npz") as book:
            times = book["cts_ms"] * 1000
            mids = np.rint(book["mid"] * 20).astype(np.int64)
        assert np.all(np.diff(times) >= 0)
        books[day] = times, mids
        terminal = int(pd.Timestamp(day, tz="UTC").timestamp() * 1000000) + 86400000000 - 100000
        with np.load(f"data/cache/matching_trades_{day}.npz") as trades:
            trade_times = trades["t"]
        terminal_ties.append({"day": day,
                              "book_ties": int(np.sum(times == terminal)),
                              "trade_ties": int(np.sum(trade_times == terminal))})
    for (day, strategy, delay), scenarios in daily.groupby(["day", "strategy", "latency_ms"]):
        fills = pd.read_csv(ROOT / f"fills_{day}_{strategy}_{delay}ms.csv.gz")
        curve = pd.read_csv(ROOT / f"equity_base_{day}_{strategy}_{delay}ms.csv")
        t = fills.t_us.to_numpy(dtype=np.int64)
        q = fills.signed_lots.to_numpy(dtype=np.int64)
        p = fills.price_ticks.to_numpy(dtype=np.int64)
        position = np.cumsum(q)
        cash = np.cumsum(-q * p)
        assert position[-1] == 0 and np.max(np.abs(position)) <= config["inventory_limit_lots"]
        times, mids = books[day]
        terminal = int(curve.t_us.iloc[-1])
        terminal_mid = int(mids[np.searchsorted(times, terminal, side="left") - 1])
        fill_index = np.searchsorted(times, t, side="left") - 1
        horizon = np.minimum(t + 1000000, terminal)
        mark_index = np.searchsorted(times, horizon, side="right") - 1
        assert np.min(fill_index) >= 0 and np.min(mark_index) >= 0
        fill_mid = mids[fill_index]
        mark_mid = mids[mark_index]
        expected = {
            "fill_mid_ticks2": fill_mid, "markout_mid_ticks2": mark_mid,
            "spread_usdt": q * (fill_mid - 2 * p) / 20000,
            "adverse_cost_usdt": -q * (mark_mid - fill_mid) / 20000,
            "drift_usdt": q * (terminal_mid - mark_mid) / 20000,
        }
        for name, value in expected.items():
            column = {"fill_mid_ticks2": "mid2_fill", "markout_mid_ticks2": "mid2_markout"}.get(name, name)
            errors[name] = max(errors[name], residual(fills[column], value))
        ct = curve.t_us.to_numpy(dtype=np.int64)
        fi = np.searchsorted(t, ct, side="right")
        cash_at = np.r_[0, cash][fi]
        pos_at = np.r_[0, position][fi]
        curve_mark_index = np.searchsorted(times, ct, side="right") - 1
        mark_at = pos_at * mids[curve_mark_index] / 2
        errors["cash_units"] = max(errors["cash_units"], residual(curve.cash_units, cash_at))
        errors["inventory_mark_units"] = max(errors["inventory_mark_units"], residual(curve.inventory_mark_units, mark_at))
        start = int(pd.Timestamp(day, tz="UTC").timestamp() * 1000000)
        funding_t = start + np.array([8, 16], dtype=np.int64) * 3600000000
        funding_pos = np.r_[0, position][np.searchsorted(t, funding_t, side="right")]
        funding_mid = mids[np.searchsorted(times, funding_t, side="right") - 1] / 2
        charges = np.abs(funding_pos) * funding_mid / 10000 * config["funding_stress_bps_per_8h"] / 10000
        funding_path = np.array([charges[funding_t <= moment].sum() for moment in ct])
        errors["funding_usdt"] = max(errors["funding_usdt"], residual(curve.funding_stress_usdt, funding_path))
        maker = fills.liquidity.to_numpy() == "maker"
        maker_notional = float((np.abs(q[maker]) * p[maker]).sum()) / 10000
        taker_notional = float((np.abs(q[~maker]) * p[~maker]).sum()) / 10000
        for row in scenarios.itertuples():
            fees = (maker_notional * row.maker_fee_bps + taker_notional * 5.5) / 10000
            net = cash[-1] / 10000 - fees - charges.sum()
            errors["fees_usdt"] = max(errors["fees_usdt"], abs(fees - row.trading_fees_usdt))
            errors["scenario_net_usdt"] = max(errors["scenario_net_usdt"], abs(net - row.net_pnl_usdt))
            equity = (curve.cash_units + curve.inventory_mark_units) / 10000
            equity -= curve.maker_notional_units * row.maker_fee_bps / 1e8
            equity -= curve.taker_notional_units * 5.5 / 1e8 + curve.funding_stress_usdt
            path = np.r_[0.0, equity]
            changes = np.diff(path)
            risk = [np.max(np.maximum.accumulate(path) - path),
                    changes.mean() / changes.std(ddof=1) * np.sqrt(525600),
                    changes.mean() / np.sqrt(np.mean(np.minimum(changes, 0) ** 2)) * np.sqrt(525600)]
            errors["daily_risk"] = max(errors["daily_risk"], residual(risk, [row.max_drawdown_usdt, row.sharpe_annualized_descriptive, row.sortino_annualized_descriptive]))
        summaries.append({"day": day, "strategy": strategy, "latency_ms": int(delay),
                          "execution_rows": len(fills), "maker_fills": int(maker.sum()),
                          "gross_usdt": int(cash[-1]) / 10000,
                          "max_abs_position_lots": int(np.max(np.abs(position))),
                          "max_markout_age_us": int(np.max(horizon - times[mark_index])),
                          "terminal_book_ties": int(np.sum(times == terminal))})
    for row in aggregate.itertuples():
        path, offset = [0.0], 0.0
        for day in config["oos_days"]:
            curve = pd.read_csv(ROOT / f"equity_base_{day}_{row.strategy}_{row.latency_ms}ms.csv")
            equity = (curve.cash_units + curve.inventory_mark_units) / 10000
            equity -= curve.maker_notional_units * row.maker_fee_bps / 1e8
            equity -= curve.taker_notional_units * 5.5 / 1e8 + curve.funding_stress_usdt
            path.extend((offset + equity).tolist())
            offset += float(equity.iloc[-1])
        path = np.asarray(path)
        changes = np.diff(path)
        risk = [np.max(np.maximum.accumulate(path) - path),
                changes.mean() / changes.std(ddof=1) * np.sqrt(525600),
                changes.mean() / np.sqrt(np.mean(np.minimum(changes, 0) ** 2)) * np.sqrt(525600)]
        errors["aggregate_risk"] = max(errors["aggregate_risk"], residual(risk, [row.max_drawdown_usdt, row.sharpe_annualized_descriptive, row.sortino_annualized_descriptive]))
        assert abs(offset - row.net_pnl_usdt) < 1e-8
    assert max(errors.values()) < 1e-8, errors
    record = {"audit_date": "2026-12-10 Europe/Berlin", "audited_commit": "0a08a21",
              "hashes_match": hashes, "frozen_engine_unchanged": True,
              "daily_scenarios": len(daily), "aggregate_scenarios": len(aggregate),
              "execution_ledgers": len(summaries), "execution_rows": sum(r["execution_rows"] for r in summaries),
              "max_residuals": errors, "ledgers": summaries, "original_terminal_public_ties": terminal_ties,
              "scope": "Independent saved-ledger/cache reconciliation; no new raw replay or claim of calibrated fills."}
    (OUT / "reconciliation.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({key: record[key] for key in ("daily_scenarios", "aggregate_scenarios", "execution_ledgers", "execution_rows", "max_residuals")}, indent=2))


if __name__ == "__main__":
    main()
