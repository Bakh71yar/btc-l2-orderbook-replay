import json
from pathlib import Path
import numpy as np
import pandas as pd

protocol=json.loads(Path('research/protocol.json').read_text())
age=protocol['book_max_age_ms']
results=[]
all_intervals=[]
all_start_ages=[]
all_end_ages=[]
all_feature_lags=[]
for date in protocol['dates']:
    with np.load(f'data/cache/bybit_book_{date}.npz') as raw:
        source=pd.DataFrame({name:raw[name] for name in ['ts_ms','mid','obi5','segment','valid']})
    source['gap_group']=np.r_[0,np.cumsum(np.diff(source.ts_ms.to_numpy())>age)]
    frame=pd.read_parquet(f'data/processed/{date}.parquet',columns=['t_ms','obi5','own_ret_100ms','y_1000'])
    query=pd.DataFrame({'query':frame.t_ms.to_numpy()})
    feature=pd.merge_asof(query,source,left_on='query',right_on='ts_ms',direction='backward',allow_exact_matches=False,tolerance=age)
    current=pd.merge_asof(query,source,left_on='query',right_on='ts_ms',direction='backward',allow_exact_matches=True,tolerance=age)
    future_query=pd.DataFrame({'query':frame.t_ms.to_numpy()+1000})
    future=pd.merge_asof(future_query,source,left_on='query',right_on='ts_ms',direction='backward',allow_exact_matches=True,tolerance=age)
    feature_ok=feature.valid.eq(True).to_numpy()
    obi=np.where(feature_ok,feature.obi5.to_numpy(),np.nan)
    label_ok=(feature_ok & current.valid.eq(True).to_numpy() & future.valid.eq(True).to_numpy()
              & feature.segment.eq(current.segment).to_numpy()
              & current.segment.eq(future.segment).to_numpy()
              & current.gap_group.eq(future.gap_group).to_numpy()
              & (future_query['query'].to_numpy()<=source.ts_ms.iloc[-1]))
    expected=np.where(label_ok,10000*np.log(future.mid.to_numpy()/current.mid.to_numpy()),np.nan)
    actual=frame.y_1000.to_numpy()
    selected=label_ok & np.isfinite(actual)
    # Timing distributions use the same control-valid/end-purged subset as OBI5.
    day_end=int(pd.Timestamp(date,tz='UTC').timestamp()*1000)+86400000
    timing_selected=selected & np.isfinite(frame.own_ret_100ms.to_numpy()) & (frame.t_ms.to_numpy()<day_end-1000)
    interval=(future.ts_ms.to_numpy()-current.ts_ms.to_numpy())[timing_selected]
    start_age=(query['query'].to_numpy()-current.ts_ms.to_numpy())[timing_selected]
    end_age=(future_query['query'].to_numpy()-future.ts_ms.to_numpy())[timing_selected]
    feature_lag=(query['query'].to_numpy()-feature.ts_ms.to_numpy())[timing_selected]
    out={'date':date,'rows':len(frame),'obi5_mismatches':int(np.count_nonzero(~np.isclose(obi,frame.obi5.to_numpy(),rtol=0,atol=1e-12,equal_nan=True))),
         'y1000_mismatches':int(np.count_nonzero(~np.isclose(expected,actual,rtol=0,atol=1e-12,equal_nan=True))),
         'valid_y1000':int(selected.sum()),'obi5_eligible_rows':int(timing_selected.sum()),'first_source_ms':int(source.ts_ms.iloc[0]),'last_source_ms':int(source.ts_ms.iloc[-1]),
         'effective_source_interval_ms':dict(zip(['min','p01','p50','p99','max'],np.quantile(interval,[0,.01,.5,.99,1]).tolist())),
         'feature_lag_ms':dict(zip(['min','p50','p99','max'],np.quantile(feature_lag,[0,.5,.99,1]).tolist()))}
    if date!=protocol['dates'][0]:
        all_intervals.append(interval);all_start_ages.append(start_age);all_end_ages.append(end_age);all_feature_lags.append(feature_lag)
    results.append(out)
quantiles=lambda arr:dict(zip(['min','p01','p50','p99','max'],np.quantile(np.concatenate(arr),[0,.01,.5,.99,1]).tolist()))
summary={'per_day':results,'pooled_OOS_effective_source_interval_ms':quantiles(all_intervals),
         'pooled_OOS_start_quote_age_ms':quantiles(all_start_ages),'pooled_OOS_end_quote_age_ms':quantiles(all_end_ages),
         'pooled_OOS_obi_quote_publication_age_ms':quantiles(all_feature_lags)}
print(json.dumps(summary,indent=2))
