"""Independent saved-ledger semantics; never imports execution/attribution code."""
import numpy as np


def require_close(actual, expected, label, atol=1e-8):
    a, e = np.asarray(actual, dtype=float), np.asarray(expected, dtype=float)
    if a.shape != e.shape or not np.allclose(a, e, rtol=0, atol=atol, equal_nan=True):
        raise ValueError(f'Ledger verification failed: {label}')
    finite = np.isfinite(a) & np.isfinite(e)
    return float(np.max(np.abs(a[finite]-e[finite]))) if finite.any() else 0.


def risk_metrics(equity):
    path = np.r_[0., equity]
    delta = np.diff(path)
    std = delta.std(ddof=1) if len(delta) > 1 else 0.
    downside = np.sqrt(np.mean(np.minimum(delta, 0.)**2))
    return [float(np.max(np.maximum.accumulate(path)-path)),
            float(delta.mean()/std*np.sqrt(525600)) if std else np.nan,
            float(delta.mean()/downside*np.sqrt(525600)) if downside else np.nan]


def validate_ledger(fills, curve, times, mids2, config, start):
    """Rebuild each component, source lookup, intermediate marks and funding."""
    t = fills.t_us.to_numpy(dtype=np.int64)
    q = fills.signed_lots.to_numpy(dtype=np.int64)
    p = fills.price_ticks.to_numpy(dtype=np.int64)
    if not len(curve) or (np.diff(t) < 0).any() or (np.diff(times) < 0).any():
        raise ValueError('Missing curve or nonmonotone event clock')
    terminal = int(curve.t_us.iloc[-1])
    maker = fills.liquidity.to_numpy() == 'maker'
    if not np.isin(fills.liquidity, ['maker', 'terminal_taker']).all():
        raise ValueError('Unknown execution liquidity type')
    # Maker trades precede equal-time public books; terminal liquidation follows.
    fill_idx = np.searchsorted(times, t, side='left')-1
    fill_idx[~maker] = np.searchsorted(times, t[~maker], side='right')-1
    mark_idx = np.searchsorted(times, np.minimum(t+1000000, terminal), side='right')-1
    terminal_idx = np.searchsorted(times, terminal, side='right')-1
    if (fill_idx < 0).any() or (mark_idx < 0).any() or terminal_idx < 0:
        raise ValueError('Source book has no past observation')
    mid_fill, mid_mark, mid_terminal = mids2[fill_idx], mids2[mark_idx], mids2[terminal_idx]
    expected = dict(mid2_fill=mid_fill, mid2_markout=mid_mark,
                    spread_usdt=q*(mid_fill-2*p)/20000,
                    adverse_cost_usdt=-q*(mid_mark-mid_fill)/20000,
                    drift_usdt=q*(mid_terminal-mid_mark)/20000)
    errors = {name: require_close(fills[name], value, name) for name, value in expected.items()}
    position = np.cumsum(q); cash = np.cumsum(-q*p)
    if len(position) and (position[-1] != 0 or np.abs(position).max() > config['inventory_limit_lots']):
        raise ValueError('Nonflat ledger or inventory cap violation')
    ct = curve.t_us.to_numpy(dtype=np.int64)
    indices = np.searchsorted(t, ct, side='right')
    book_idx = np.searchsorted(times, ct, side='right')-1
    if (book_idx < 0).any():
        raise ValueError('Curve mark has no past book')
    pos_at = np.r_[0, position][indices]
    maker_path = np.cumsum(np.where(maker, np.abs(q)*p, 0))
    taker_path = np.cumsum(np.where(~maker, np.abs(q)*p, 0))
    expected_curve = dict(cash_units=np.r_[0, cash][indices],
                          inventory_mark_units=pos_at*mids2[book_idx]/2,
                          maker_notional_units=np.r_[0, maker_path][indices],
                          taker_notional_units=np.r_[0, taker_path][indices])
    funding_t = start + np.array([8, 16], dtype=np.int64)*3600000000
    funding_t = funding_t[funding_t <= terminal]
    if len(funding_t):
        fidx = np.searchsorted(times, funding_t, side='right')-1
        if (fidx < 0).any():
            raise ValueError('Funding mark has no past book')
        fund_pos = np.r_[0, position][np.searchsorted(t, funding_t, side='right')]
        charges = np.abs(fund_pos)*mids2[fidx]/2/1e8*config['funding_stress_bps_per_8h']
        funding = np.array([charges[funding_t <= moment].sum() for moment in ct])
    else:
        funding = np.zeros(len(ct))
    expected_curve['funding_stress_usdt'] = funding
    for name, values in expected_curve.items():
        errors[name] = require_close(curve[name], values, name)
    gross = int(cash[-1])/10000 if len(cash) else 0.
    errors['attribution_gross'] = require_close(
        np.sum(expected['spread_usdt']-expected['adverse_cost_usdt']+expected['drift_usdt']),
        gross, 'gross cash attribution')
    return dict(errors=errors, gross=gross, maker_fills=int(maker.sum()),
                maker_lots=int(np.abs(q[maker]).sum()), taker_lots=int(np.abs(q[~maker]).sum()),
                peak_position=int(np.abs(position).max()) if len(position) else 0,
                maker_notional=float(maker_path[-1])/10000 if len(q) else 0.,
                taker_notional=float(taker_path[-1])/10000 if len(q) else 0.,
                funding=float(funding[-1]), components=expected)


def scenario_equity(curve, fee):
    return ((curve.cash_units+curve.inventory_mark_units)/10000
            - curve.maker_notional_units*fee/1e8 - curve.taker_notional_units*5.5/1e8
            - curve.funding_stress_usdt).to_numpy()
