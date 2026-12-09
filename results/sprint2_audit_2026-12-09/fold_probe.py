import json
from pathlib import Path
import pandas as pd
import numpy as np
from research.evaluate import midnight_ms, training_mask, _finite_rows, SPECS, PURGE_MS
protocol=json.loads(Path('research/protocol.json').read_text())
days=protocol['dates']
calibration_end=midnight_ms(days[0])+3600000+101
rows=[]
for day in days:
    frame=pd.read_parquet(Path('data/processed')/f'{day}.parquet',columns=['t_ms','obi5','own_ret_100ms','leader_ret_100ms_d50','vpin','own_absret_1s','trade_intensity_1s','y_1000'])
    t=frame.t_ms.to_numpy()
    r={'day':day,'grid_n':len(t),'grid_min':int(t[0]),'grid_max':int(t[-1]),'grid_step_unique':np.unique(np.diff(t)).tolist(),'day_start':midnight_ms(day),'models':{}}
    for spec in (SPECS[1],next(s for s in SPECS if s.name=='lead_d50'),SPECS[-1]):
        finite=_finite_rows(frame,spec,1000)
        train=finite & training_mask(t,midnight_ms(day)+86400000,calibration_end)
        test=finite & (t<midnight_ms(day)+86400000-PURGE_MS)
        r['models'][spec.name]={'finite_n':int(finite.sum()),'train_to_nextday_n':int(train.sum()),'train_min':int(t[train][0]),'train_max':int(t[train][-1]),'train_max_label_end':int(t[train][-1]+1000),'oos_n':int(test.sum()),'oos_min':int(t[test][0]),'oos_max':int(t[test][-1]),'oos_max_label_end':int(t[test][-1]+1000)}
    rows.append(r)
print(json.dumps(rows,indent=2))
