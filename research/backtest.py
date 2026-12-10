"""Deterministic event-time small-order maker replay; explicit modeled fills."""
from __future__ import annotations

import argparse
import heapq
import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
import numpy as np
import pandas as pd

from research.orderbook import IntegerL2Book, _records, parse_fixed
from research.prepare import day_start_ms, fingerprint, validate_record


def validate_config(config):
    # This engine deliberately has one fixed-point instrument representation.
    for key, expected in [('price_tick_usdt', 0.1), ('btc_per_lot', 0.001)]:
        if config[key] != expected:
            raise ValueError(f'Unsupported fixed-point unit: {key}')
    for key in ['order_lots', 'inventory_limit_lots', 'local_risk_buffer_lots',
                'decision_interval_ms', 'max_publication_age_ms',
                'max_matching_age_ms', 'max_transport_age_ms', 'max_receive_age_ms']:
        if type(config[key]) is not int or config[key] <= 0:
            raise ValueError(f'Expected a positive integer: {key}')
    if config['local_risk_buffer_lots'] < 2 * config['order_lots']:
        raise ValueError('Risk buffer must cover two full orders')
    if config['inventory_limit_lots'] <= config['local_risk_buffer_lots'] + config['order_lots']:
        raise ValueError('Inventory cap too small for order and risk buffer')
    if 60000 % config['decision_interval_ms'] or 2000 % config['decision_interval_ms']:
        raise ValueError('Decision cadence must preserve minute/funding sampling')
    if config.get('fee_applicability') == 'mm_size_criterion_only':
        if config['mm_min_order_lots'] != 10 or config['order_lots'] < config['mm_min_order_lots']:
            raise ValueError('Order does not meet the declared MM sizing criterion')


@dataclass(frozen=True)
class FeedObservation:
    bid: int
    ask: int
    obi: float
    publication_us: int
    matching_us: int
    received_us: int


@dataclass
class Order:
    oid: int
    side: int
    price: int
    status: str = 'pending'
    active: bool = False
    ahead: int = 0
    activated: int = 0
    quantity: int = 1
    remaining: int | None = None
    client_remaining: int | None = None

    def __post_init__(self):
        self.remaining = self.quantity if self.remaining is None else self.remaining
        self.client_remaining = self.quantity if self.client_remaining is None else self.client_remaining


def fifo_trade(order, timestamp, price, quantity, aggressor):
    if not order.active or timestamp <= order.activated or price != order.price or aggressor != -order.side:
        return 0
    consumed = min(order.ahead, quantity)
    order.ahead -= consumed
    filled = min(order.remaining, quantity - consumed)
    order.remaining -= filled
    if order.remaining == 0:
        order.active = False
    return filled


class Bot:
    def __init__(self, latency_ms, skew, slope, mean, config):
        validate_config(config)
        self.delay = latency_ms * 1000
        self.name = f'{"obi5_skew" if skew else "baseline"}_{latency_ms}ms'
        self.skew, self.slope, self.mean, self.config = skew, slope, mean, config
        self.orders = {1: None, -1: None}
        self.desired = {1: None, -1: None}
        self.position = self.local_position = self.cash = 0
        self.oid = 0
        self.observed = None
        self.closing = False
        self.stop_time = 2**63 - 1
        self.fills = []
        self.curve = []
        self.maker_notional = self.taker_notional = 0
        self.funding_stress = 0.
        self.counts = {'submitted': 0, 'post_only_rejected': 0, 'uncovered_rejected': 0,
                       'cancels': 0, 'stale_decisions': 0, 'max_abs_position_lots': 0,
                       'blocked_stale_submissions': 0, 'blocked_closing_submissions': 0,
                       'maker_fill_lots': 0}

    def fresh(self, now):
        o = self.observed
        if o is None:
            return False
        return (0 <= o.received_us - o.publication_us <= self.config['max_transport_age_ms'] * 1000
                and all(0 <= now - timestamp <= self.config[key] * 1000 for timestamp, key in [
            (o.publication_us, 'max_publication_age_ms'),
            (o.matching_us, 'max_matching_age_ms'),
            (o.received_us, 'max_receive_age_ms')]))

    def submit(self, side, now, schedule):
        price = self.desired[side]
        if price is None or self.orders[side] is not None:
            return
        # Every send path, including all ACK-triggered retries, uses this gate.
        if self.closing or now >= self.stop_time:
            self.counts['blocked_closing_submissions'] += 1
            return
        if not self.fresh(now):
            self.counts['blocked_stale_submissions'] += 1
            return
        qty = self.config['order_lots']
        if side * self.local_position + qty > self.config['inventory_limit_lots'] - self.config['local_risk_buffer_lots']:
            return
        self.oid += 1
        order = Order(self.oid, side, price, quantity=qty)
        self.orders[side] = order
        self.counts['submitted'] += 1
        schedule(now + self.delay, 'entry', self, order)

    def decision(self, now, closing, schedule):
        self.closing = self.closing or closing or now >= self.stop_time
        fresh = self.fresh(now)
        if not fresh:
            self.counts['stale_decisions'] += 1
        if fresh and not self.closing:
            bid, ask, obi = self.observed.bid, self.observed.ask, self.observed.obi
            mid = (bid + ask) / 2
            alpha = self.slope * (obi-self.mean) if self.skew else 0.
            shift = float(np.clip(mid*alpha/10000, -self.config['max_obi_skew_ticks'], self.config['max_obi_skew_ticks']))
            reservation = mid + shift - self.local_position*self.config['inventory_penalty_ticks_per_lot']
            self.desired = {1: min(bid, math.floor(reservation-self.config['half_width_ticks'])),
                            -1: max(ask, math.ceil(reservation+self.config['half_width_ticks']))}
        else:
            self.desired = {1: None, -1: None}
        for side, order in self.orders.items():
            if order is not None and order.status == 'resting' and order.price != self.desired[side]:
                order.status = 'cancel_pending'
                self.counts['cancels'] += 1
                schedule(now+self.delay, 'cancel', self, order)
            self.submit(side, now, schedule)

    def event(self, kind, now, order, book, schedule):
        if kind == 'entry':
            covered = book.healthy and book.bid_floor <= order.price <= book.ask_ceiling
            crossed = (order.side == 1 and order.price >= book.ask_prices[0]) or (order.side == -1 and order.price <= book.bid_prices[-1])
            if not covered or crossed:
                self.counts['post_only_rejected' if crossed else 'uncovered_rejected'] += 1
                schedule(now+self.delay, 'rejected', self, order)
            else:
                order.active = True
                order.activated = now
                quantities = book.bids if order.side == 1 else book.asks
                order.ahead = self.config['queue_ahead_multiplier'] * quantities.get(order.price, 0)
                schedule(now+self.delay, 'accepted', self, order)
        elif kind == 'accepted':
            # Client status must not inspect an unacknowledged venue fill.
            if self.orders[order.side] is order and order.status == 'pending':
                order.status = 'resting'
        elif kind == 'cancel':
            order.active = False
            schedule(now+self.delay, 'cancelled', self, order)
        elif kind in ('cancelled', 'rejected', 'filled'):
            if kind == 'filled':
                order, filled_quantity = order
                self.local_position += order.side * filled_quantity
                order.client_remaining -= filled_quantity
                if order.client_remaining > 0:
                    return
            if self.orders[order.side] is order:
                self.orders[order.side] = None
                self.submit(order.side, now, schedule)

    def trade(self, now, price, quantity, side, mid2, schedule):
        order = self.orders[-side]
        take = fifo_trade(order, now, price, quantity, side) if order is not None else 0
        if take:
            self.position += order.side * take
            self.cash -= order.side * order.price * take
            self.maker_notional += order.price * take
            self.counts['maker_fill_lots'] += take
            self.fills.append((now, order.side*take, order.price, mid2, 'maker', order.oid))
            self.counts['max_abs_position_lots'] = max(self.counts['max_abs_position_lots'], abs(self.position))
            if abs(self.position) > self.config['inventory_limit_lots']:
                raise RuntimeError('Inventory risk invariant violated')
            schedule(now+self.delay, 'filled', self, (order, take))

    def flatten(self, now, book):
        if any(o is not None and o.active for o in self.orders.values()):
            raise RuntimeError('Live order survived terminal cancellation')
        remaining = abs(self.position)
        side = -1 if self.position > 0 else 1
        prices = book.bid_prices[::-1] if side == -1 else book.ask_prices
        quantities = book.bids if side == -1 else book.asks
        for price in prices:
            take = min(remaining, quantities[price])
            if take:
                self.cash -= side*price*take
                self.taker_notional += price*take
                self.fills.append((now, side*take, price, book.bid_prices[-1]+book.ask_prices[0], 'terminal_taker', 0))
                remaining -= take
            if not remaining:
                break
        if remaining:
            raise RuntimeError('Insufficient terminal liquidation depth')
        self.position = self.local_position = 0


def matching_trades(record, cache):
    path = cache/f"matching_trades_{record['date']}.npz"
    stamp = path.with_suffix('.json')
    signature = {'raw': record['sha256'], 'source': fingerprint(Path(__file__))}
    validate_record(record)
    if path.exists() and stamp.exists() and json.loads(stamp.read_text()) == signature:
        return dict(np.load(path))
    ts, price, qty, side = [], [], [], []
    for frame in pd.read_csv(record['path'], usecols=['timestamp','price','size','side'], dtype=str, chunksize=500000):
        ts.append(np.fromiter((parse_fixed(v, 1000000) for v in frame.timestamp), dtype=np.int64))
        price.append(np.fromiter((parse_fixed(v, 10) for v in frame.price), dtype=np.int64))
        qty.append(np.fromiter((parse_fixed(v, 1000) for v in frame['size']), dtype=np.int64))
        side.append(frame.side.map({'Buy': 1, 'Sell': -1}).to_numpy(dtype=np.int8))
    values = dict(t=np.concatenate(ts), p=np.concatenate(price), q=np.concatenate(qty), s=np.concatenate(side))
    if (np.diff(values['t']) < 0).any() or (values['q'] <= 0).any():
        raise ValueError('Unordered or invalid matching trades')
    np.savez_compressed(path, **values)
    stamp.write_text(json.dumps(signature))
    return values


def replay_day(day, manifest, config, coefficients, output):
    validate_config(config)
    records = {(r['date'], r['kind']): r for r in manifest['files'] if r['venue']=='bybit'}
    trades = matching_trades(records[day,'trades'], Path('data/cache'))
    record = records[day,'orderbook']; validate_record(record)
    stream = iter(_records(Path(record['path'])))
    next_book = next(stream, None)
    start = day_start_ms(day)*1000
    terminal = start+config.get('session_duration_ms',86400000)*1000-100000
    stop = terminal-900000
    bots = [Bot(d, skew, coefficients['slope'], coefficients['mean'], config)
            for d in config['latency_ms'] for skew in (False, True)]
    shadow = Bot(10, True, coefficients['slope'], coefficients['mean'], config)
    shadow.name = 'determinism_shadow'
    bots.append(shadow)
    for bot in bots:
        bot.stop_time = stop
    book = IntegerL2Book(coverage_policy='bybit_native_window')
    heap, serial = [], 0
    def schedule(t, kind, bot, value):
        nonlocal serial
        serial += 1
        heapq.heappush(heap, (t, serial, kind, bot, value))
    trade_i = int(np.searchsorted(trades['t'], start))
    timer = start+2000000
    last_book_time = -1
    while True:
        bt = int(next_book[1]['cts'])*1000 if next_book else 2**63-1
        tt = int(trades['t'][trade_i]) if trade_i < len(trades['t']) else 2**63-1
        ht = heap[0][0] if heap else 2**63-1
        now = min(bt, tt, ht, timer, terminal)
        # Adversarial ties: public trades, book event, timer decisions, then own
        # messages. A same-time trade can fill before a cancellation, never after
        # a newly arriving order. Same-time feed arrival is not decision-visible.
        if tt == now:
            if book.healthy:
                mid2 = book.bid_prices[-1]+book.ask_prices[0]
                for bot in bots:
                    bot.trade(now, int(trades['p'][trade_i]), int(trades['q'][trade_i]), int(trades['s'][trade_i]), mid2, schedule)
            trade_i += 1
        elif bt == now:
            if bt < last_book_time:
                raise RuntimeError('Regressing matching-engine book time')
            observation = book.apply(next_book[1])
            if observation is None or not observation.valid:
                raise RuntimeError('Invalid source book; no partial-day selection allowed')
            last_book_time = bt
            for bot in bots:
                arrival = observation.ts_ms*1000+bot.delay
                payload = FeedObservation(book.bid_prices[-1], book.ask_prices[0], observation.obi5,
                                          observation.ts_ms*1000, bt, arrival)
                schedule(arrival, 'feed', bot, payload)
            next_book = next(stream, None)
        elif timer == now and now < terminal:
            for bot in bots:
                bot.decision(now, now >= stop, schedule)
                if (now-start) % 28800000000 == 0:
                    bot.funding_stress += abs(bot.position)*(book.bid_prices[-1]+book.ask_prices[0])/2/10000 * config['funding_stress_bps_per_8h']/10000
                if (now-start) % 60000000 == 0 and book.healthy:
                    mid2 = book.bid_prices[-1]+book.ask_prices[0]
                    bot.curve.append((now, bot.cash, bot.position*mid2/2, bot.maker_notional, bot.taker_notional, bot.funding_stress))
            timer += config['decision_interval_ms']*1000
        elif ht == now:
            _, _, kind, bot, value = heapq.heappop(heap)
            if kind == 'feed':
                bot.observed = value
            else:
                bot.event(kind, now, value, book, schedule)
        else:
            # Inclusive terminal: all public events and queued own messages at T
            # have drained in the normal priority order before this liquidation.
            if now != terminal:
                raise RuntimeError('Unexpected event boundary')
            if not book.healthy or terminal-last_book_time > config['max_matching_age_ms']*1000:
                raise RuntimeError('Unhealthy terminal book; no liquidation price invented')
            for bot in bots:
                bot.closing = True
                bot.flatten(now, book)
                bot.curve.append((now, bot.cash, 0, bot.maker_notional, bot.taker_notional, bot.funding_stress))
            break
    # Future marks are bookkeeping only, unavailable to strategy/queue execution.
    source = dict(np.load(f'data/cache/bybit_book_{day}.npz'))
    marks_t = source['cts_ms']*1000
    marks_mid2 = np.rint(source['mid']*20).astype(np.int64)
    terminal_mid2 = book.bid_prices[-1]+book.ask_prices[0]
    rows=[]
    reference = next(b for b in bots if b.name=='obi5_skew_10ms')
    if (shadow.fills, shadow.curve, shadow.cash, shadow.counts) != (reference.fills, reference.curve, reference.cash, reference.counts):
        raise RuntimeError('Independent same-input determinism shadow diverged')
    for bot in bots:
        if bot is shadow:
            continue
        fills = pd.DataFrame(bot.fills, columns=['t_us','signed_lots','price_ticks','mid2_fill','liquidity','order_id'])
        horizon = np.minimum(fills.t_us.to_numpy()+1000000, terminal)
        indices = np.searchsorted(marks_t, horizon, side='right')-1
        if (indices < 0).any():
            raise RuntimeError('Missing past markout observation')
        fills['mid2_markout'] = marks_mid2[indices]
        fills['spread_usdt'] = fills.signed_lots*(fills.mid2_fill-2*fills.price_ticks)/20000
        fills['adverse_cost_usdt'] = -fills.signed_lots*(fills.mid2_markout-fills.mid2_fill)/20000
        fills['drift_usdt'] = fills.signed_lots*(terminal_mid2-fills.mid2_markout)/20000
        gross = bot.cash/10000
        identity = (fills.spread_usdt-fills.adverse_cost_usdt+fills.drift_usdt).sum()
        if abs(gross-identity) > 1e-8:
            raise RuntimeError('Attribution does not reconcile to flat cash PnL')
        fills.to_csv(output/f'fills_{day}_{bot.name}.csv.gz', index=False, compression={'method':'gzip','mtime':0})
        curve = pd.DataFrame(bot.curve,columns=['t_us','cash_units','inventory_mark_units','maker_notional_units','taker_notional_units','funding_stress_usdt'])
        curve.to_csv(output/f'equity_base_{day}_{bot.name}.csv', index=False)
        for fee in config['maker_fees_bps']:
            fees = bot.maker_notional/10000*fee/10000 + bot.taker_notional/10000*5.5/10000
            net = gross-fees-bot.funding_stress
            equity = (curve.cash_units+curve.inventory_mark_units)/10000 - curve.maker_notional_units/10000*fee/10000 - curve.taker_notional_units/10000*5.5/10000 - curve.funding_stress_usdt
            delta = np.diff(np.r_[0.,equity])
            std = delta.std(ddof=1) if len(delta)>1 else 0.
            downside = np.sqrt(np.mean(np.minimum(delta,0)**2))
            rows.append(dict(day=day,strategy='obi5_skew' if bot.skew else 'baseline',latency_ms=bot.delay//1000,maker_fee_bps=fee,
                fills=int((fills.liquidity=='maker').sum()),terminal_taker_lots=int(fills.loc[fills.liquidity=='terminal_taker','signed_lots'].abs().sum()),
                spread_capture_usdt=fills.spread_usdt.sum(),adverse_selection_cost_usdt=fills.adverse_cost_usdt.sum(),inventory_drift_usdt=fills.drift_usdt.sum(),
                gross_pnl_usdt=gross,trading_fees_usdt=fees,funding_stress_usdt=bot.funding_stress,net_fee_only_usdt=gross-fees,net_pnl_usdt=net,
                turnover_usdt=(bot.maker_notional+bot.taker_notional)/10000,
                turnover_over_capital=(bot.maker_notional+bot.taker_notional)/10000/config['reference_capital_usdt'],
                max_drawdown_usdt=float((np.maximum.accumulate(np.r_[0.,equity])[1:]-equity).max()),
                sharpe_annualized_descriptive=delta.mean()/std*np.sqrt(525600) if std else None,
                sortino_annualized_descriptive=delta.mean()/downside*np.sqrt(525600) if downside else None,**bot.counts))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--protocol', type=Path, default=Path('research/sprint3_protocol.json'))
    parser.add_argument('--output', type=Path, default=Path('results/sprint3'))
    args = parser.parse_args()
    config_path=args.protocol
    config=json.loads(config_path.read_text())
    validate_config(config)
    manifest=json.loads(Path('data/manifest.json').read_text())
    coeff=pd.read_csv('results/sprint2/coefficients.csv')
    coeff=coeff[(coeff.model=='obi5')&(coeff.horizon_ms==1000)&(coeff.feature=='obi5')]
    output=args.output;output.mkdir(parents=True,exist_ok=True)
    if (output/'daily_metrics.csv').exists() or (output/'run_metadata.json').exists():
        raise ValueError('Refusing to overwrite an existing replay; use a new output directory')
    rows=[]
    for day in config['oos_days']:
        row=coeff[coeff.fold.str.endswith('->'+day)].iloc[0]
        if row.fold.split('->')[0].split('..')[-1] >= day:
            raise RuntimeError('Noncausal coefficient selection')
        print('Replaying',day,flush=True)
        rows.extend(replay_day(day,manifest,config,{'slope':row.coefficient_per_train_sd/row.train_scale,'mean':row.train_mean},output))
        pd.DataFrame(rows).to_csv(output/'daily_metrics.csv',index=False)
    files=[config_path,Path(__file__),Path('research/orderbook.py'),Path('research/prepare.py'),
           Path('tests_python/test_backtest.py'),Path('data/manifest.json'),Path('results/sprint2/coefficients.csv')]
    metadata={'input_sha256':{str(p):fingerprint(p) for p in files},
              'protocol_path': str(config_path), 'freeze_commit': subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
              'deterministic':True,'prediction_refit':False,'downloaded_data':False,'limitations':config['limitations']}
    (output/'run_metadata.json').write_text(json.dumps(metadata,indent=2)+'\n')


if __name__=='__main__':
    main()
