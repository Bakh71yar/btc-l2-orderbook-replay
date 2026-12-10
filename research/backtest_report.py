"""Summarize deterministic replay outputs without changing any strategy choice."""
import json
import argparse
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('results/sprint3'))
    out=parser.parse_args().output
    metadata=json.loads((out/'run_metadata.json').read_text())
    config=json.loads(Path(metadata['protocol_path']).read_text())
    daily=pd.read_csv(out/'daily_metrics.csv')
    assert len(daily)==90 and len(daily.day.unique())==3
    keys=['strategy','latency_ms','maker_fee_bps']
    totals=['fills','terminal_taker_lots','spread_capture_usdt','adverse_selection_cost_usdt','inventory_drift_usdt',
            'gross_pnl_usdt','trading_fees_usdt','funding_stress_usdt','net_fee_only_usdt','net_pnl_usdt','turnover_usdt',
            'turnover_over_capital','submitted','post_only_rejected','uncovered_rejected','cancels','stale_decisions','blocked_stale_submissions','blocked_closing_submissions','maker_fill_lots']
    rows=[]
    for (strategy,latency,fee),group in daily.groupby(keys):
        row=dict(zip(keys,(strategy,int(latency),float(fee))))
        row.update(group[totals].sum().to_dict())
        row['max_abs_position_lots']=int(group.max_abs_position_lots.max())
        combined=[];offset=0.
        for day in sorted(group.day):
            c=pd.read_csv(out/f'equity_base_{day}_{strategy}_{latency}ms.csv')
            equity=(c.cash_units+c.inventory_mark_units)/10000-c.maker_notional_units/10000*fee/10000-c.taker_notional_units/10000*5.5/10000-c.funding_stress_usdt
            combined.extend((offset+equity).tolist());offset+=float(equity.iloc[-1])
        combined=np.r_[0.,combined];changes=np.diff(combined)
        row['max_drawdown_usdt']=float(np.max(np.maximum.accumulate(combined)-combined))
        row['sharpe_annualized_descriptive']=float(changes.mean()/changes.std(ddof=1)*np.sqrt(525600)) if changes.std() else np.nan
        downside=np.sqrt(np.mean(np.minimum(changes,0)**2))
        row['sortino_annualized_descriptive']=float(changes.mean()/downside*np.sqrt(525600)) if downside else np.nan
        assert abs(row['net_pnl_usdt']-offset)<1e-8
        assert abs(row['gross_pnl_usdt']-(row['spread_capture_usdt']-row['adverse_selection_cost_usdt']+row['inventory_drift_usdt']))<1e-8
        rows.append(row)
    aggregate=pd.DataFrame(rows)
    aggregate['fee_applicability']=config['fee_applicability']
    aggregate['rebate_entitlement_verified']=False
    aggregate['order_lots']=config['order_lots']
    aggregate.to_csv(out/'aggregate_metrics.csv',index=False)
    comparison=aggregate.pivot(index=['latency_ms','maker_fee_bps'],columns='strategy',values='net_pnl_usdt').reset_index()
    comparison['obi_minus_baseline_usdt']=comparison.obi5_skew-comparison.baseline
    comparison.to_csv(out/'comparison.csv',index=False)
    fig,axes=plt.subplots(1,3,figsize=(14,4),constrained_layout=True)
    for ax,lat in zip(axes,(5,10,15)):
        for strategy in ('baseline','obi5_skew'):
            sub=aggregate[(aggregate.latency_ms==lat)&(aggregate.strategy==strategy)].sort_values('maker_fee_bps')
            ax.plot(sub.maker_fee_bps,sub.net_pnl_usdt,'o-',label=strategy)
        ax.axhline(0,color='black',lw=.8);ax.set(title=f'{lat}ms per latency component',xlabel='Maker fee per fill (bp)',ylabel='Three-day net after funding stress (USDT)');ax.legend();ax.grid(alpha=.2)
    fig.suptitle('Conditional L2 FIFO replay; no market impact or live receipt-time proof')
    fig.savefig(out/'fee_latency_pnl.png',dpi=150);plt.close(fig)
    lines=['# Sprint 3: deterministic maker replay','','## Scope and locked assumptions','',
           f'Corrected engine frozen at {metadata["freeze_commit"]}; protocol: {metadata["protocol_path"]}. Fixes S3-006..011 were specified after the original results and before this rerun. Three previously studied OOS days 2024-01-09..11, six independent strategy/latency counterfactuals, five fee repricings: 90 daily / 30 aggregate scenarios. No data downloads or forecast refit. This is strategy development on an inspected sample, not a new independent strategy holdout.',
           '', f'OBI5 exclusively skews passive reservation prices; baseline has the same inventory control but zero OBI contribution. Feed, entry, cancellation and response each use 5/10/15 ms separately. Fees do not change quote placement. Order size {config["order_lots"]} lots ({config["order_lots"]*.001:g} BTC)/side, inventory cap {config["inventory_limit_lots"]*.001:g} BTC; half-width 5 ticks and cap 5 tick OBI skew, refreshed every 200 ms. Full policy and tie-order/queue/terminal conventions: research/SPRINT3.md.',
           '', '## Net PnL by fee and latency','', '| Per-component latency ms | Maker fee bp | Baseline USDT | OBI5-skew USDT | Difference USDT |','| ---: | ---: | ---: | ---: | ---: |']
    for r in comparison.itertuples():lines.append(f'| {r.latency_ms} | {r.maker_fee_bps:g} | {r.baseline:.6f} | {r.obi5_skew:.6f} | {r.obi_minus_baseline_usdt:.6f} |')
    lines+=['',config['rebate_eligibility'],'','Negative fee rows are hypothetical repricings. Meeting the current MM sizing criterion alone does not establish approval, 30-day share, January 2024 terms or account fee entitlement. A one-lot quote is below the current 10-lot sizing criterion. The separate 10-lot experiment supports partial fills, a 100-lot inventory limit and 20-lot headroom; it is not a tenfold scaling of one-lot PnL.','','Net above includes maker fees/rebates, fixed 5.5 bp terminal taker fee and 1 bp absolute-inventory funding stress at 08/16 UTC. Funding and account/fee eligibility are scenarios, not dated historical reconstructions. Fee-only net is separately stored. Negative fees are rebates. No fee tier was chosen because of this table.','','![PnL sensitivity](fee_latency_pnl.png)','','## Attribution: representative fixed 10 ms / VIP0 scenario','',
            '| Strategy | Spread | Adverse cost | Inventory drift | Gross | Trading fees | Funding stress | Net USDT |','| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in aggregate[(aggregate.latency_ms==10)&(aggregate.maker_fee_bps==2)].itertuples():
        lines.append(f'| {r.strategy} | {r.spread_capture_usdt:.6f} | {r.adverse_selection_cost_usdt:.6f} | {r.inventory_drift_usdt:.6f} | {r.gross_pnl_usdt:.6f} | {r.trading_fees_usdt:.6f} | {r.funding_stress_usdt:.6f} | {r.net_pnl_usdt:.6f} |')
    lines+=['','Identity verified for every scenario: Net=Spread-Adverse+Drift-TradingFees-FundingStress. Attribution uses per-fill signed-quantity vintages with 1 s recorded-mid markouts, clipped at terminal; overlapping distinct-fill vintages reconcile by linear inventory superposition. Markout and drift can offset. Full fills, prices, timestamps, order IDs and attribution are saved in fills_*.csv.gz. No future markout affects quoting/fills.',
            '', '## Risk, determinism and remaining uncertainty','',
            'aggregate_metrics.csv includes marked-minute maximum drawdown, turnover and descriptive annualized 24/7 minute-change Sharpe/Sortino. Daily positions start/end flat and terminal close walks the reconstructed book. These ratios from three days are not reliable risk-adjusted performance estimates. Capital reference is fixed by the selected protocol, not optimized leverage.',
            '', 'Independent 10 ms OBI shadow states match actual fills/equity/counters/cash exactly each day; a complete synthetic replay run twice produces byte-identical files. FIFO tests cover activation ties, partial queue depletion, cancellation races, stale acknowledgements, post-only rejects and attribution/cash identities.',
            '', 'L2 queue position is unobserved: 2x displayed queue ahead, no cancellation advancement, exact-price trades only and no trade-through fills are a restrictive proxy, not a proven PnL lower bound. Published 100 ms books do not reveal true depth at microsecond order arrival. Existing resting orders can fill during delayed cancellation; stale feed gates new decisions. Hypothetical small orders do not change historical trades/book. Account entitlement, historical instrument filters, historical funding, market impact and live receipt clocks are unverified. Sprint 4 receipt-time capture and new independent strategy periods remain required. Do not equate any positive scenario or rebate with deployable edge.',
            '', 'Exchange request-rate limits, throttling and disconnect/recovery of private order state are not modeled. Rejections retry the latest desired quote after the response delay; request/cancel/reject counts are saved so this assumption can be audited. Strategy computation time is zero in this baseline; the 200 ms decision cadence and four explicit latency components define availability. Minute marks can miss intraminute drawdowns; the final sample is 100 ms before UTC end.',
            '', '## Artifacts','', '- daily_metrics.csv: 90 daily scenarios; aggregate_metrics.csv: 30 three-day scenarios.', '- comparison.csv: all baseline-versus-skew paired scenarios.', '- fills_*.csv.gz: every modeled execution and reconciled attribution.', '- equity_base_*.csv: fee-independent principal, notional and funding paths.', '- run_metadata.json: frozen engine/protocol/input fingerprints.', '- verification.json: post-run reconciliation, complete input/source/artifact fingerprints and test evidence.', '']
    lines += ['Freshness is rechecked on every submission/retry using separate publication, matching-state, receive and transport clocks (500 ms bounds). The absolute closing deadline gates ACK retries too. At terminal T, public trades, book messages and queued own messages at T drain before liquidation; terminal markouts use the same inclusive book convention.', '', 'Original results are preserved in results/sprint3_original_0a08a21 with original source and SHA256 preservation manifest. Corrected one-lot runs are in results/sprint3; the separately frozen 10-lot sizing experiment is in results/sprint3_size10. No new data or forecasts were selected.', '']
    (out/'report.md').write_text('\n'.join(lines))


if __name__=='__main__':
    main()
