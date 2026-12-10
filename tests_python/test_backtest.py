import json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pandas as pd
import pytest
from research.backtest import Bot, Order, FeedObservation, fifo_trade, replay_day, validate_config
from research.prepare import day_start_ms


def config():
    return json.loads(Path('research/sprint3_protocol.json').read_text())


def test_fifo_requires_trades_and_rejects_activation_ties_and_trade_through():
    o=Order(1,1,100,active=True,ahead=10,activated=1000)
    assert not fifo_trade(o,1000,100,100,-1)
    assert not fifo_trade(o,1001,99,100,-1)
    assert not fifo_trade(o,1001,100,100,1)
    assert not fifo_trade(o,1002,100,7,-1)
    assert o.ahead==3 and o.active
    assert not fifo_trade(o,1003,100,3,-1)
    assert o.ahead==0 and o.active
    assert fifo_trade(o,1004,100,1,-1)
    assert not fifo_trade(o,1005,100,100,-1)


def test_cancel_in_flight_allows_fill_and_old_ack_cannot_clear_replacement():
    b=Bot(5,False,0,0,config());events=[]
    schedule=lambda *args:events.append(args)
    o=Order(1,1,100,status='cancel_pending',active=True,activated=0)
    b.orders[1]=o
    b.trade(1000,100,1,-1,202,schedule)
    assert b.position==1 and b.local_position==0 and b.cash==-100
    b.event('cancel',2000,o,None,schedule)
    b.event('filled',6000,(o,1),None,schedule)
    assert b.local_position==1
    new=Order(2,1,99);b.orders[1]=new
    b.event('cancelled',7000,o,None,schedule)
    assert b.orders[1] is new


def test_post_only_rejects_and_queue_seeds_at_twice_visible():
    b=Bot(5,False,0,0,config());events=[];schedule=lambda *args:events.append(args)
    book=SimpleNamespace(healthy=True,bid_floor=90,ask_ceiling=110,
                         bid_prices=[99,100],ask_prices=[101,102],bids={100:7},asks={101:8})
    o=Order(1,1,101);b.event('entry',100,o,book,schedule)
    assert not o.active and events[-1][1]=='rejected'
    o=Order(2,1,100);b.event('entry',100,o,book,schedule)
    assert o.ahead==14 and o.active
    book.bids[100]=0  # Cancellation never improves modeled FIFO position.
    assert o.ahead==14


def test_delayed_observation_skew_is_bounded_and_stale_book_cancels():
    b=Bot(10,True,100,0,config());b.observed=FeedObservation(100,101,.9,1000,1000,1000)
    events=[];schedule=lambda *args:events.append(args)
    b.decision(2000,False,schedule)
    assert b.desired[1]<=100 and b.desired[-1]>=101
    assert all(t>=12000 for t,_,_,_ in events)
    b.decision(600000,False,schedule)
    assert b.desired=={1:None,-1:None}


def test_integer_flatten_walks_levels_and_preserves_cash():
    b=Bot(5,False,0,0,config());b.position=3;b.cash=-300
    book=SimpleNamespace(bid_prices=[98,99],ask_prices=[101],bids={99:2,98:5},asks={101:5})
    b.flatten(1,book)
    assert b.cash==-4 and b.position==0 and b.taker_notional==296


@pytest.mark.parametrize("order_lots", [1, 10])
def test_synthetic_replay_is_deterministic_and_attribution_reconciles(tmp_path,monkeypatch,order_lots):
    import gzip,zipfile,hashlib
    cfg=config() if order_lots == 1 else json.loads(Path('research/sprint3_size10_protocol.json').read_text())
    cfg['session_duration_ms']=6000
    day='2024-01-09';start=day_start_ms(day)
    raw=tmp_path/'book.zip';messages=[]
    bids=[[f'{10-i*.1:.1f}','0.001'] for i in range(10)]
    asks=[[f'{10.1+i*.1:.1f}','0.001'] for i in range(10)]
    for i in range(60):
        messages.append({'topic':'orderbook.10.BTCUSDT','type':'snapshot' if i==0 else 'delta','ts':start+i*100,'cts':start+i*100,
                         'data':{'s':'BTCUSDT','b':bids if i==0 else [],'a':asks if i==0 else [],'u':i+1,'seq':i+1}})
    with zipfile.ZipFile(raw,'w') as z:z.writestr('book.data','\n'.join(map(json.dumps,messages)))
    trades=tmp_path/'trades.csv.gz'
    rows=[]
    for i in range(1,590):
        rows.append(f'{(start*1000+i*10000)/1000000:.6f},{"Buy" if i%2 else "Sell"},0.100,{"10.6" if i%2 else "9.5"}')
    with gzip.open(trades,'wt') as f:f.write('timestamp,side,size,price\n'+'\n'.join(rows))
    def record(path,kind):
        return {'date':day,'venue':'bybit','kind':kind,'path':str(path),'status':'complete','crc_verified':True,'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    # Relative source paths are part of provenance; copy the real source for hashing.
    source=Path('research/backtest.py').read_bytes()
    monkeypatch.chdir(tmp_path)
    Path('research').mkdir();Path('research/backtest.py').write_bytes(source)
    Path('data/cache').mkdir(parents=True)
    np.savez('data/cache/bybit_book_2024-01-09.npz',cts_ms=np.array([start+i*100 for i in range(60)]),mid=np.full(60,10.05))
    manifest={'files':[record(raw,'orderbook'),record(trades,'trades')]}
    a=tmp_path/'a';b=tmp_path/'b';a.mkdir();b.mkdir()
    r1=replay_day(day,manifest,cfg,{'slope':0,'mean':0},a)
    r2=replay_day(day,manifest,cfg,{'slope':0,'mean':0},b)
    from research.backtest_checks import validate_ledger
    for path in a.glob('fills_*.csv.gz'):
        name=path.name.removeprefix('fills_').removesuffix('.csv.gz')
        validate_ledger(pd.read_csv(path),pd.read_csv(a/f'equity_base_{name}.csv'),
                        np.array([start+i*100 for i in range(60)])*1000,np.full(60,201),cfg,start*1000)
    pd.testing.assert_frame_equal(pd.DataFrame(r1),pd.DataFrame(r2))
    assert sum(r['fills'] for r in r1)>0
    for r in r1:
        assert abs(r['gross_pnl_usdt']-(r['spread_capture_usdt']-r['adverse_selection_cost_usdt']+r['inventory_drift_usdt']))<1e-10
        assert abs(r['net_pnl_usdt']-(r['gross_pnl_usdt']-r['trading_fees_usdt']-r['funding_stress_usdt']))<1e-10
    # Byte-for-byte output reproducibility, including gzip headers.
    for p in a.iterdir():assert p.read_bytes()==(b/p.name).read_bytes()


import pytest
from research.backtest_checks import validate_ledger


@pytest.mark.parametrize('kind', ['filled', 'cancelled', 'rejected'])
@pytest.mark.parametrize('blocked_by', ['expired', 'closing_flag', 'closing_deadline'])
def test_every_ack_retry_rechecks_current_send_eligibility(kind, blocked_by):
    b = Bot(10, False, 0, 0, config())
    b.observed = FeedObservation(100, 101, 0, 0, 0, 0)
    b.desired[1] = 95
    o = Order(1, 1, 95, remaining=0)
    b.orders[1] = o
    now = 511000 if blocked_by == 'expired' else 400000
    b.closing = blocked_by == 'closing_flag'
    b.stop_time = now if blocked_by == 'closing_deadline' else 2**63-1
    events = []
    b.event(kind, now, (o, 1) if kind == 'filled' else o, None, lambda *x: events.append(x))
    assert b.orders[1] is None
    assert not events
    assert b.local_position == (1 if kind == 'filled' else 0)


def test_send_gate_allows_exact_age_boundary_and_blocks_one_microsecond_later():
    b = Bot(5, False, 0, 0, config())
    b.observed = FeedObservation(100, 101, 0, 0, 0, 5000)
    b.desired[1] = 95
    events = []
    b.submit(1, 500000, lambda *x: events.append(x))
    assert len(events) == 1
    b.orders[1] = None
    b.submit(1, 500001, lambda *x: events.append(x))
    assert len(events) == 1


def test_raw_backed_publication_fresh_matching_stale_delta_is_not_tradable():
    b = Bot(10, True, 1, 0, config())
    b.observed = FeedObservation(100, 101, .8,
        1704781353373000, 1704781349434000, 1704781353383000)
    events = []
    b.decision(1704781353400000, False, lambda *x: events.append(x))
    assert b.desired == {1: None, -1: None} and not events


@pytest.mark.parametrize('field', ['publication_us', 'matching_us', 'received_us'])
def test_future_timestamp_is_never_send_eligible(field):
    from dataclasses import replace
    b = Bot(5, False, 0, 0, config())
    b.observed = replace(FeedObservation(100, 101, 0, 0, 0, 5000), **{field: 10001})
    assert not b.fresh(10000)


def test_transport_and_receive_ages_are_distinct_bounded_clocks():
    cfg = config(); cfg['max_transport_age_ms'] = 5; cfg['max_receive_age_ms'] = 10
    b = Bot(5, False, 0, 0, cfg)
    b.observed = FeedObservation(100, 101, 0, 0, 0, 6000)
    assert not b.fresh(7000)  # 6 ms transport, even though received only 1 ms ago.
    b.observed = FeedObservation(100, 101, 0, 0, 0, 5000)
    assert b.fresh(15000) and not b.fresh(15001)


@pytest.mark.parametrize('key,value', [('price_tick_usdt', .01), ('btc_per_lot', .01),
                                      ('local_risk_buffer_lots', 1), ('order_lots', 0)])
def test_incompatible_protocol_is_rejected_before_source_io(key, value):
    cfg = config(); cfg[key] = value
    with pytest.raises(ValueError):
        replay_day('missing', {}, cfg, {}, Path('unused'))


def test_nondefault_supported_buffer_is_enforced():
    cfg = config(); cfg['local_risk_buffer_lots'] = 3
    b = Bot(5, False, 0, 0, cfg)
    b.observed = FeedObservation(100, 101, 0, 0, 0, 0); b.desired[1] = 95
    b.local_position = 7
    events = []
    b.submit(1, 1000, lambda *x: events.append(x))
    assert not events
    b.local_position = 6
    b.submit(1, 1000, lambda *x: events.append(x))
    assert len(events) == 1


def test_ten_lot_queue_partial_fills_cancellation_and_delayed_inventory():
    cfg = json.loads(Path('research/sprint3_size10_protocol.json').read_text())
    b = Bot(10, False, 0, 0, cfg)
    o = Order(1, 1, 100, status='resting', active=True, ahead=5, activated=0, quantity=10)
    b.orders[1] = o
    events = []
    schedule = lambda *x: events.append(x)
    b.trade(1000, 100, 9, -1, 201, schedule)
    assert (o.ahead, o.remaining, b.position, b.local_position, b.cash) == (0, 6, 4, 0, -400)
    b.event('filled', 11000, events[-1][3], None, schedule)
    assert b.local_position == 4 and b.orders[1] is o
    o.status = 'cancel_pending'
    b.trade(12000, 100, 3, -1, 201, schedule)
    b.event('cancel', 13000, o, None, schedule)
    b.trade(14000, 100, 100, -1, 201, schedule)
    assert b.position == 7 and o.remaining == 3 and b.maker_notional == 700
    b.event('filled', 22000, (o, 3), None, schedule)
    b.event('cancelled', 23000, o, None, schedule)
    assert b.local_position == 7 and b.orders[1] is None


def test_ten_lot_submission_and_client_accept_do_not_read_unacked_venue_fill():
    cfg = json.loads(Path('research/sprint3_size10_protocol.json').read_text())
    b = Bot(5, False, 0, 0, cfg)
    b.observed = FeedObservation(100, 101, 0, 0, 0, 0); b.desired[1] = 95
    events = []; schedule = lambda *x: events.append(x)
    b.submit(1, 1000, schedule)
    o = b.orders[1]
    assert o.quantity == o.remaining == o.client_remaining == 10
    o.active = False; o.remaining = 0  # Fully filled at venue, ACK still in flight.
    b.event('accepted', 11000, o, None, schedule)
    assert o.status == 'resting' and b.local_position == 0
    b.event('filled', 12000, (o, 10), None, schedule)
    assert b.local_position == 10 and o.client_remaining == 0


def test_mm_sizing_protocol_rejects_small_order():
    cfg = json.loads(Path('research/sprint3_size10_protocol.json').read_text())
    cfg['order_lots'] = 1
    with pytest.raises(ValueError, match='MM sizing'):
        validate_config(cfg)


def test_terminal_drains_public_trades_books_and_own_messages_before_flatten(tmp_path, monkeypatch):
    import research.backtest as m
    cfg = config(); cfg['session_duration_ms'] = 6000
    day = '2024-01-09'; start = day_start_ms(day); terminal = start*1000+5900000
    messages = []
    for i in range(60):
        p = 20 if i == 59 else 10
        snapshot = i in (0, 59)
        messages.append({'topic':'orderbook.10.BTCUSDT','type':'snapshot' if snapshot else 'delta',
            'ts':start+i*100,'cts':start+i*100,'data':{'s':'BTCUSDT','u':i+1,'seq':i+1,
            'b':[[f'{p-j*.1:.1f}','0.001'] for j in range(10)] if snapshot else [],
            'a':[[f'{p+.1+j*.1:.1f}','0.001'] for j in range(10)] if snapshot else []}})
    monkeypatch.chdir(tmp_path); Path('data/cache').mkdir(parents=True); Path('out').mkdir()
    np.savez('data/cache/bybit_book_2024-01-09.npz',cts_ms=np.array([start,start+5900]),mid=np.array([10.05,20.05]))
    records=[dict(date=day,venue='bybit',kind=k,path='unused') for k in ('trades','orderbook')]
    arrays={'t':np.array([start*1000+2020000,terminal]),'p':np.array([95,195]),'q':np.array([100,100]),'s':np.array([-1,-1])}
    monkeypatch.setattr(m,'validate_record',lambda r:None)
    monkeypatch.setattr(m,'matching_trades',lambda r,c:arrays)
    monkeypatch.setattr(m,'_records',lambda p:enumerate(messages,1))
    seen=[]; original_flatten=m.Bot.flatten; original_decision=m.Bot.decision; original_event=m.Bot.event; original_trade=m.Bot.trade
    def decision(self, now, closing, schedule):
        if now == start*1000+2000000:
            schedule(terminal,'cancel',self,Order(999,1,95))
        return original_decision(self,now,closing,schedule)
    def event(self,kind,now,order,book,schedule):
        if now == terminal: seen.append((self.name,kind,book.bid_prices[-1]))
        return original_event(self,kind,now,order,book,schedule)
    def trade(self,now,*args):
        if now == terminal: seen.append((self.name,'public_trade',0))
        return original_trade(self,now,*args)
    def flatten(self,now,book):
        seen.append((self.name,'flatten',book.bid_prices[-1]))
        assert (self.name,'cancel',200) in seen and (self.name,'public_trade',0) in seen
        return original_flatten(self,now,book)
    for name,value in [('decision',decision),('event',event),('trade',trade),('flatten',flatten)]:monkeypatch.setattr(m.Bot,name,value)
    m.replay_day(day,{'files':records},cfg,{'slope':0,'mean':0},Path('out'))
    fills=pd.read_csv('out/fills_2024-01-09_baseline_5ms.csv.gz')
    terminal_fills=fills[fills.liquidity=='terminal_taker']
    assert len(terminal_fills) and (terminal_fills.price_ticks==200).all()
    assert (terminal_fills.mid2_fill==401).all() and (terminal_fills.mid2_markout==401).all()


def accounting_fixture():
    start = day_start_ms('2024-01-09')*1000
    terminal = start+16*3600000000+5900000
    times = np.array([start, terminal]); mids = np.array([201, 401])
    fills = pd.DataFrame(dict(t_us=[start+2020000,terminal],signed_lots=[1,-1],price_ticks=[95,200],
        mid2_fill=[201,401],mid2_markout=[201,401],liquidity=['maker','terminal_taker'],order_id=[1,0],
        spread_usdt=[.00055,-.00005],adverse_cost_usdt=[0.,0.],drift_usdt=[.01,0.]))
    curve = pd.DataFrame(dict(t_us=[start+3000000,start+8*3600000000,start+16*3600000000,terminal],
        cash_units=[-95,-95,-95,105],inventory_mark_units=[100.5,100.5,100.5,0],
        maker_notional_units=[95]*4,taker_notional_units=[0,0,0,200],
        funding_stress_usdt=[0,1.005e-6,2.01e-6,2.01e-6]))
    return fills, curve, times, mids, config(), start


def test_verifier_reconstructs_funding_marks_cash_and_inclusive_terminal():
    result=validate_ledger(*accounting_fixture())
    assert result['gross']==.0105 and result['peak_position']==1
    assert result['funding']==pytest.approx(2.01e-6)
    assert max(result['errors'].values()) < 1e-12


@pytest.mark.parametrize('corruption', ['markout', 'offsetting_components'])
def test_verifier_rejects_bad_attribution_even_when_gross_and_net_stay_unchanged(corruption):
    fills,curve,times,mids,cfg,start=accounting_fixture()
    if corruption=='markout':
        fills.loc[0,'mid2_markout']+=2
        fills.loc[0,'adverse_cost_usdt']-=.0001
        fills.loc[0,'drift_usdt']-=.0001
    else:
        fills.loc[0,'adverse_cost_usdt']+=.001
        fills.loc[0,'drift_usdt']+=.001
    assert (fills.spread_usdt-fills.adverse_cost_usdt+fills.drift_usdt).sum()==pytest.approx(.0105)
    with pytest.raises(ValueError,match='Ledger verification'):
        validate_ledger(fills,curve,times,mids,cfg,start)


@pytest.mark.parametrize('column', ['cash_units','inventory_mark_units','maker_notional_units',
                                    'taker_notional_units','funding_stress_usdt'])
def test_verifier_rejects_intermediate_path_corruption_with_unchanged_terminal(column):
    fills,curve,times,mids,cfg,start=accounting_fixture()
    curve.loc[1,column]+=1
    with pytest.raises(ValueError,match=column):
        validate_ledger(fills,curve,times,mids,cfg,start)
