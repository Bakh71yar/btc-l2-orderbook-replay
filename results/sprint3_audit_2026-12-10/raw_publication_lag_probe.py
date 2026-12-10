import json
from pathlib import Path
from research.orderbook import _records
manifest=json.loads(Path('data/manifest.json').read_text())
r=next(r for r in manifest['files'] if r['date']=='2024-01-09' and r['venue']=='bybit' and r['kind']=='orderbook')
for i,(line,m) in enumerate(_records(Path(r['path']))):
    if i>=229405:
        d=m['data']
        print(json.dumps({'zero_index':i,'raw_line':line,'kind':m['type'],'ts_ms':m['ts'],'cts_ms':m['cts'],'lag_ms':m['ts']-m['cts'],'u':d['u'],'seq':d['seq'],'bid_updates':len(d['b']),'ask_updates':len(d['a']),'b_first2':d['b'][:2],'a_first2':d['a'][:2]}))
    if i>=229410:break
