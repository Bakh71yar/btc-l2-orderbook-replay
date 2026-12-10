import json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pandas as pd
from research.backtest import Bot, Order, fifo_trade, replay_day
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
    b.event('filled',6000,o,None,schedule)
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
    b=Bot(10,True,100,0,config());b.observed=(100,101,.9,1000)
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


def test_synthetic_replay_is_deterministic_and_attribution_reconciles(tmp_path,monkeypatch):
    import gzip,zipfile,hashlib
    cfg=config();cfg['session_duration_ms']=6000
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
    pd.testing.assert_frame_equal(pd.DataFrame(r1),pd.DataFrame(r2))
    assert sum(r['fills'] for r in r1)>0
    for r in r1:
        assert abs(r['gross_pnl_usdt']-(r['spread_capture_usdt']-r['adverse_selection_cost_usdt']+r['inventory_drift_usdt']))<1e-10
        assert abs(r['net_pnl_usdt']-(r['gross_pnl_usdt']-r['trading_fees_usdt']-r['funding_stress_usdt']))<1e-10
    # Byte-for-byte output reproducibility, including gzip headers.
    for p in a.iterdir():assert p.read_bytes()==(b/p.name).read_bytes()
