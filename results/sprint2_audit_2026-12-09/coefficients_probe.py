import json
from pathlib import Path
import pandas as pd
import numpy as np
from research.evaluate import midnight_ms, training_mask, _finite_rows, SPECS, Moments
p=json.loads(Path('research/protocol.json').read_text()); days=p['dates']
coef=pd.read_csv('results/sprint2/coefficients.csv')
calibration_end=midnight_ms(days[0])+3600000+101
reports=[]
for spec in (SPECS[1],next(s for s in SPECS if s.name=='lead_d50'),SPECS[-1]):
    for i,test_day in enumerate(days[1:],1):
        moments=Moments(len(spec.features))
        for day in days[:i]:
            frame=pd.read_parquet(Path('data/processed')/f'{day}.parquet',columns=['t_ms',*spec.features,'y_1000'])
            mask=training_mask(frame.t_ms.to_numpy(),midnight_ms(test_day),calibration_end)&_finite_rows(frame,spec,1000)
            y=frame.y_1000.to_numpy()[mask]
            if spec.target=='absolute': y=np.abs(y)
            moments.add(frame.loc[mask,spec.features].to_numpy(),y)
        model=moments.fit()
        fold=f'{days[0]}..{days[i-1]}->{test_day}'
        record=coef[(coef.fold==fold)&(coef.model==spec.name)&(coef.horizon_ms==1000)].set_index('feature').loc[list(spec.features)]
        reports.append({'fold':fold,'model':spec.name,'train_n':model.count,'logged_train_n':int(record.train_n.iloc[0]),'max_mean_error':float(np.max(np.abs(model.x_mean-record.train_mean.to_numpy()))),'max_scale_error':float(np.max(np.abs(model.x_scale-record.train_scale.to_numpy()))),'max_coef_error':float(np.max(np.abs(model.coefficients-record.coefficient_per_train_sd.to_numpy()))),'intercept_error':float(abs(model.intercept-record.intercept_bp.iloc[0]))})
print(json.dumps(reports,indent=2))
