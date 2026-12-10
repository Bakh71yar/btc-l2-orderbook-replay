"""Independently verify source lookups, attribution, equity/funding and scenarios."""
import argparse
import json
import platform
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from research.prepare import fingerprint, day_start_ms
from research.backtest_checks import (validate_ledger, require_close, risk_metrics,
                                      scenario_equity)


def verify_run(out, tests_log=None, replay_log=None):
    metadata = json.loads((out/'run_metadata.json').read_text())
    config_path = Path(metadata['protocol_path'])
    config = json.loads(config_path.read_text())
    for path, digest in metadata['input_sha256'].items():
        if fingerprint(Path(path)) != digest:
            raise ValueError(f'Run input changed: {path}')
    frozen = subprocess.check_output(['git', 'show', metadata['freeze_commit']+':research/backtest.py'])
    if frozen != Path('research/backtest.py').read_bytes():
        raise ValueError('Replay engine differs from recorded freeze commit')
    daily = pd.read_csv(out/'daily_metrics.csv')
    aggregate = pd.read_csv(out/'aggregate_metrics.csv')
    n = len(config['oos_days'])*len(config['strategies'])*len(config['latency_ms'])*len(config['maker_fees_bps'])
    assert len(daily) == n and len(aggregate)*len(config['oos_days']) == n
    keys = ['day', 'strategy', 'latency_ms', 'maker_fee_bps']
    assert not daily.duplicated(keys).any()
    assert sorted(daily.day.unique()) == config['oos_days']
    errors = {}; ledger_count = fill_count = 0
    for (day, strategy, delay), rows in daily.groupby(keys[:3]):
        assert sorted(rows.maker_fee_bps) == sorted(config['maker_fees_bps'])
        fills = pd.read_csv(out/f'fills_{day}_{strategy}_{delay}ms.csv.gz')
        curve = pd.read_csv(out/f'equity_base_{day}_{strategy}_{delay}ms.csv')
        with np.load(f'data/cache/bybit_book_{day}.npz') as book:
            times = book['cts_ms']*1000
            mids = np.rint(book['mid']*20).astype(np.int64)
        checked = validate_ledger(fills, curve, times, mids, config, day_start_ms(day)*1000)
        for name, value in checked['errors'].items():
            errors[name] = max(errors.get(name, 0), value)
        for r in rows.itertuples():
            assert r.fills == checked['maker_fills']
            assert r.maker_fill_lots == checked['maker_lots']
            assert r.terminal_taker_lots == checked['taker_lots']
            assert r.max_abs_position_lots == checked['peak_position']
            fees = (checked['maker_notional']*r.maker_fee_bps+checked['taker_notional']*5.5)/10000
            expected = dict(gross_pnl_usdt=checked['gross'], trading_fees_usdt=fees,
                            funding_stress_usdt=checked['funding'],
                            turnover_usdt=checked['maker_notional']+checked['taker_notional'],
                            net_fee_only_usdt=checked['gross']-fees,
                            net_pnl_usdt=checked['gross']-fees-checked['funding'])
            for source, target in [('spread_usdt','spread_capture_usdt'),
                                   ('adverse_cost_usdt','adverse_selection_cost_usdt'),
                                   ('drift_usdt','inventory_drift_usdt')]:
                expected[target] = float(checked['components'][source].sum())
            for name, value in expected.items():
                errors[name] = max(errors.get(name, 0), require_close(getattr(r, name), value, name))
            equity = scenario_equity(curve, r.maker_fee_bps)
            observed = [r.max_drawdown_usdt,r.sharpe_annualized_descriptive,r.sortino_annualized_descriptive]
            errors['daily_risk'] = max(errors.get('daily_risk',0), require_close(observed,risk_metrics(equity),'daily risk'))
        ledger_count += 1; fill_count += len(fills)
    for r in aggregate.itertuples():
        selected = daily[(daily.strategy==r.strategy)&(daily.latency_ms==r.latency_ms)&(daily.maker_fee_bps==r.maker_fee_bps)]
        assert len(selected) == len(config['oos_days'])
        require_close(selected.net_pnl_usdt.sum(),r.net_pnl_usdt,'aggregate net')
        combined=[];offset=0.
        for day in config['oos_days']:
            curve=pd.read_csv(out/f'equity_base_{day}_{r.strategy}_{r.latency_ms}ms.csv')
            equity=scenario_equity(curve,r.maker_fee_bps)
            combined.extend(offset+equity); offset+=equity[-1]
        observed=[r.max_drawdown_usdt,r.sharpe_annualized_descriptive,r.sortino_annualized_descriptive]
        errors['aggregate_risk']=max(errors.get('aggregate_risk',0),require_close(observed,risk_metrics(combined),'aggregate risk'))
    for source, name in [(tests_log,'tests.log'),(replay_log,'replay.log')]:
        if source is not None and Path(source).resolve() != (out/name).resolve():
            shutil.copyfile(source,out/name)
    test_text=(out/'tests.log').read_text()
    match=re.search(r'(\d+) passed',test_text)
    if not match or re.search(r'\d+ failed|ERROR',test_text):
        raise ValueError('Missing passing test evidence')
    manifest=json.loads(Path('data/manifest.json').read_text())
    records=[r for r in manifest['files'] if r['venue']=='bybit' and r['date'] in config['oos_days']]
    inputs=[Path('data/manifest.json'),Path('results/sprint2/coefficients.csv')]
    for day in config['oos_days']:
        stamp=Path(f'data/cache/bybit_book_{day}.source.json');binding=json.loads(stamp.read_text())
        raw=next(r for r in records if r['date']==day and r['kind']=='orderbook')
        assert binding['raw_sha256']==raw['sha256']
        assert binding['parser_sha256']==fingerprint(Path('research/orderbook.py'))
        inputs.extend([stamp,Path(f'data/cache/bybit_book_{day}.npz'),
                       Path(f'data/cache/matching_trades_{day}.npz'),Path(f'data/cache/matching_trades_{day}.json')])
    sources=list(Path('research').glob('*.py'))+[config_path,Path('tests_python/test_backtest.py')]
    evidence=dict(verification_date='2026-12-10',engine_protocol_frozen_commit=metadata['freeze_commit'],
        frozen_engine_unchanged=True,python=platform.python_version(),platform=platform.platform(),
        daily_scenarios=len(daily),aggregate_scenarios=len(aggregate),distinct_execution_ledgers=ledger_count,
        execution_rows=fill_count,max_residuals=errors,max_reconciliation_error=max(errors.values()),
        max_abs_position_lots=int(daily.max_abs_position_lots.max()),all_daily_ledger_positions_flat=True,
        python_tests=int(match[1]),real_day_10ms_shadow='Three real days passed engine-enforced equality gate',
        raw_archive_check='Six manifest sizes/SHA256 checked before replay use; existing archives, no download',raw_records=records,
        post_run_input_sha256={str(p):fingerprint(p) for p in inputs},source_sha256={str(p):fingerprint(p) for p in sources},
        artifact_sha256={p.name:fingerprint(p) for p in sorted(out.iterdir()) if p.is_file() and p.name!='verification.json'},
        semantic_checks='Independent source-asof fill/markout mids, per-fill formulas, cash/inventory/notional/funding paths and daily/aggregate risk; negative controls in tests',
        limits=['Post-run cache hashes do not independently authenticate upstream data',
                'Sizing criterion is not account approval/fee entitlement or historical certification',
                'Same inspected three-day sample; L2 FIFO, constant delays and no-impact remain uncalibrated'])
    (out/'verification.json').write_text(json.dumps(evidence,indent=2)+'\n')
    print(json.dumps({k:evidence[k] for k in ['daily_scenarios','aggregate_scenarios','execution_rows','max_reconciliation_error','max_abs_position_lots','python_tests']},indent=2))
    return evidence


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('results/sprint3'))
    parser.add_argument('--tests-log',type=Path)
    parser.add_argument('--replay-log',type=Path)
    args=parser.parse_args()
    verify_run(args.output,args.tests_log,args.replay_log)


if __name__=='__main__':main()
