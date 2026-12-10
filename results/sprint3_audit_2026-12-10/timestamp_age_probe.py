import json
from pathlib import Path
import numpy as np
from research.prepare import day_start_ms
cfg=json.loads(Path('research/sprint3_protocol.json').read_text())
rows=[]
for day in cfg['oos_days']:
    start=day_start_ms(day)*1000
    terminal=start+86400000000-100000
    closing=terminal-900000
    timers=np.arange(start+2000000,terminal,cfg['decision_interval_ms']*1000,dtype=np.int64)
    with np.load(f'data/cache/bybit_book_{day}.npz') as c:
        ts=c['ts_ms']*1000;cts=c['cts_ms']*1000
        for delay in cfg['latency_ms']:
            # Replay handles a timer before same-time feed messages.
            idx=np.searchsorted(ts+delay*1000,timers,side='left')-1
            safe=np.maximum(idx,0)
            publication_age=timers-ts[safe]
            matching_age=timers-cts[safe]
            gate=(idx>=0)&(publication_age>=0)&(publication_age<=cfg['max_book_age_ms']*1000)
            mismatch=gate&(matching_age>cfg['max_book_age_ms']*1000)
            details=[{'timer_us':int(timers[i]),'cache_index':int(idx[i]),'publication_age_us':int(publication_age[i]),'matching_age_us':int(matching_age[i]),'closed_session':bool(timers[i]>=closing),'source_ts_ms':int(ts[idx[i]]//1000),'source_cts_ms':int(cts[idx[i]]//1000)} for i in np.flatnonzero(mismatch)]
            rows.append({'day':day,'delay_ms':delay,'timer_decisions':len(timers),'pubfresh_matchingstale_decisions':int(mismatch.sum()),'open_session_mismatches':int((mismatch&(timers<closing)).sum()),'details':details})
print(json.dumps(rows,indent=2))
