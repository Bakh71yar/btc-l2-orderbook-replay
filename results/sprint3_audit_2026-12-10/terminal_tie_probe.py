import json, tempfile, os
from pathlib import Path
from unittest.mock import patch
import numpy as np
import research.backtest as m
cfg=json.loads(Path('research/sprint3_protocol.json').read_text());cfg['session_duration_ms']=6000
start=m.day_start_ms('2024-01-09');messages=[]
for i in range(60):
    shifted=i==59
    p=20 if shifted else 10
    bids=[[f'{p-j*.1:.1f}','0.001'] for j in range(10)]
    asks=[[f'{p+.1+j*.1:.1f}','0.001'] for j in range(10)]
    messages.append({'topic':'orderbook.10.BTCUSDT','type':'snapshot' if i in (0,59) else 'delta','ts':start+i*100,'cts':start+i*100,'data':{'s':'BTCUSDT','b':bids if i in (0,59) else [],'a':asks if i in (0,59) else [],'u':i+1,'seq':i+1}})
seen=[];orig=m.Bot.flatten

def flatten(self,now,book):
    seen.append({'bot':self.name,'terminal_offset_us':now-start*1000,'best_bid_ticks':book.bid_prices[-1],'position_before_flatten':self.position})
    return orig(self,now,book)

with tempfile.TemporaryDirectory(prefix='specialbot_s3_tie_') as directory:
    os.chdir(directory);Path('data/cache').mkdir(parents=True);Path('out').mkdir()
    np.savez('data/cache/bybit_book_2024-01-09.npz',cts_ms=np.array([start,start+5900]),mid=np.array([10.05,20.05]))
    records=[{'date':'2024-01-09','venue':'bybit','kind':k,'path':'unused'} for k in ('trades','orderbook')]
    arrays={k:np.array([v],dtype=np.int64) for k,v in {'t':start*1000+2020000,'p':95,'q':100,'s':-1}.items()}
    with patch.object(m,'validate_record',lambda r:None),patch.object(m,'matching_trades',lambda r,c:arrays),patch.object(m,'_records',lambda p:enumerate(messages,1)),patch.object(m.Bot,'flatten',flatten):
        m.replay_day('2024-01-09',{'files':records},cfg,{'slope':0,'mean':0},Path('out'))
print(json.dumps({'book_update_at_terminal_us':5900000,'expected_new_bid_ticks':200,'observed_liquidation_books':seen},indent=2))
