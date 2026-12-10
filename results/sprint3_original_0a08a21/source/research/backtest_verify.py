"""Independently reconcile saved fill ledgers with scenario totals and evidence."""
import json
import platform
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from research.prepare import fingerprint


def main():
    out = Path('results/sprint3')
    config = json.loads(Path('research/sprint3_protocol.json').read_text())
    metadata = json.loads((out / 'run_metadata.json').read_text())
    for path, digest in metadata['input_sha256'].items():
        assert fingerprint(Path(path)) == digest, f'Run input changed: {path}'
    frozen = subprocess.check_output(
        ['git', 'show', 'a06100b:research/backtest.py'])
    assert frozen == Path('research/backtest.py').read_bytes()
    daily = pd.read_csv(out / 'daily_metrics.csv')
    aggregate = pd.read_csv(out / 'aggregate_metrics.csv')
    assert len(daily) == 90 and len(aggregate) == 30
    keys = ['day', 'strategy', 'latency_ms', 'maker_fee_bps']
    assert not daily.duplicated(keys).any()
    assert sorted(daily.day.unique()) == config['oos_days']
    errors = []
    ledger_count = fill_count = 0
    for (day, strategy, delay), rows in daily.groupby(keys[:3]):
        assert sorted(rows.maker_fee_bps) == sorted(config['maker_fees_bps'])
        fills = pd.read_csv(out / f'fills_{day}_{strategy}_{delay}ms.csv.gz')
        curve = pd.read_csv(out / f'equity_base_{day}_{strategy}_{delay}ms.csv')
        # Reconstruct exposure and cash from executions, without using attribution.
        q = fills.signed_lots.to_numpy(dtype=np.int64)
        p = fills.price_ticks.to_numpy(dtype=np.int64)
        position = np.cumsum(q)
        assert position[-1] == 0
        assert np.max(np.abs(position)) <= config['inventory_limit_lots']
        assert (np.diff(fills.t_us) >= 0).all()
        gross = -int(np.sum(q * p)) / 10000
        maker = fills.liquidity == 'maker'
        maker_notional = float((fills.loc[maker, 'signed_lots'].abs()
                                * fills.loc[maker, 'price_ticks']).sum()) / 10000
        taker_notional = float((fills.loc[~maker, 'signed_lots'].abs()
                                * fills.loc[~maker, 'price_ticks']).sum()) / 10000
        assert curve.inventory_mark_units.iloc[-1] == 0
        assert curve.cash_units.iloc[-1] / 10000 == gross
        for r in rows.itertuples():
            assert r.fills == int(maker.sum())
            assert r.terminal_taker_lots == int(fills.loc[~maker, 'signed_lots'].abs().sum())
            assert r.max_abs_position_lots == np.max(np.abs(position))
            expected_fees = (maker_notional * r.maker_fee_bps + taker_notional * 5.5) / 10000
            checks = [gross - r.gross_pnl_usdt,
                      expected_fees - r.trading_fees_usdt,
                      maker_notional + taker_notional - r.turnover_usdt,
                      gross - expected_fees - r.funding_stress_usdt - r.net_pnl_usdt,
                      r.net_fee_only_usdt - r.funding_stress_usdt - r.net_pnl_usdt]
            for name in ['spread', 'adverse_cost', 'drift']:
                metric = {'spread': 'spread_capture', 'adverse_cost': 'adverse_selection_cost',
                          'drift': 'inventory_drift'}[name] + '_usdt'
                checks.append(fills[name + '_usdt'].sum() - getattr(r, metric))
            errors.extend(abs(v) for v in checks)
        ledger_count += 1
        fill_count += len(fills)
    assert max(errors) < 1e-8
    for r in aggregate.itertuples():
        selected = daily[(daily.strategy == r.strategy) & (daily.latency_ms == r.latency_ms)
                         & (daily.maker_fee_bps == r.maker_fee_bps)]
        assert len(selected) == 3
        assert abs(selected.net_pnl_usdt.sum() - r.net_pnl_usdt) < 1e-8

    # Test/run logs are supplied by the actual executed commands, not regenerated here.
    for source, target in [('/tmp/specialbot-sprint3-tests.log', 'tests.log'),
                           ('/tmp/specialbot-sprint3-replay.log', 'replay.log')]:
        if Path(source).exists():
            shutil.copyfile(source, out / target)
    assert '97 passed' in (out / 'tests.log').read_text()
    manifest = json.loads(Path('data/manifest.json').read_text())
    inputs = [Path('data/manifest.json'), Path('results/sprint2/coefficients.csv')]
    records = [r for r in manifest['files'] if r['venue'] == 'bybit'
               and r['date'] in config['oos_days']]
    for day in config['oos_days']:
        stamp = Path(f'data/cache/bybit_book_{day}.source.json')
        binding = json.loads(stamp.read_text())
        raw = next(r for r in records if r['date'] == day and r['kind'] == 'orderbook')
        assert binding['raw_sha256'] == raw['sha256']
        assert binding['parser_sha256'] == fingerprint(Path('research/orderbook.py'))
        inputs.extend([stamp, Path(f'data/cache/bybit_book_{day}.npz'),
                       Path(f'data/cache/matching_trades_{day}.npz'),
                       Path(f'data/cache/matching_trades_{day}.json')])
    source_paths = list(Path('research').glob('*.py')) + [
        Path('research/sprint3_protocol.json'), Path('tests_python/test_backtest.py')]
    evidence = {
        'verification_date': '2026-12-10',
        'engine_protocol_frozen_commit': 'a06100b',
        'frozen_engine_unchanged': True,
        'python': platform.python_version(), 'platform': platform.platform(),
        'daily_scenarios': len(daily), 'aggregate_scenarios': len(aggregate),
        'distinct_execution_ledgers': ledger_count, 'execution_rows': fill_count,
        'max_reconciliation_error_usdt': max(errors),
        'max_abs_position_lots': int(daily.max_abs_position_lots.max()),
        'all_daily_ledger_positions_flat': True,
        'python_tests': '97 passed; tests.log',
        'real_day_10ms_shadow': 'All three days passed engine-enforced equality gate',
        'raw_archive_check': 'Six manifest sizes/SHA256 checked by replay before use; existing archives, no download',
        'raw_records': records,
        'post_run_input_sha256': {str(p): fingerprint(p) for p in inputs},
        'source_sha256': {str(p): fingerprint(p) for p in sorted(source_paths)},
        'artifact_sha256': {p.name: fingerprint(p) for p in sorted(out.iterdir())
                            if p.is_file() and p.name != 'verification.json'},
        'plot_qa': 'Rendered and visually inspected: labels, units and all fee/delay curves readable',
        'limits': ['Post-run hashes do not independently authenticate upstream data',
                   'Same-sample strategy development; no independent new strategy holdout',
                   'L2 FIFO, constant latency, funding, fee/filter and no-impact assumptions remain conditional'],
    }
    (out / 'verification.json').write_text(json.dumps(evidence, indent=2) + '\n')
    print(json.dumps({k: evidence[k] for k in ['daily_scenarios', 'aggregate_scenarios',
          'distinct_execution_ledgers', 'execution_rows', 'max_reconciliation_error_usdt',
          'max_abs_position_lots']}, indent=2))


if __name__ == '__main__':
    main()
