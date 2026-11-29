"""Compare short native MT4 generation with the damaged M15 tail, read-only."""
import argparse, json, struct
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve()
dtype=np.dtype([('bar','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('time','<u4'),('flag','<i4')])
results=[]
for symbol in ['EURJPY','EURUSD']:
    info=json.loads((w/f'{symbol}-original.json').read_text());target=Path(info['path'])
    generated=w/f'{symbol}-repair-generated'/target.name
    new=np.fromfile(generated,dtype=dtype,offset=728)
    boundary=info['last']
    with target.open('rb') as f:
        # The previous entire bar is smaller than this bounded sample.
        sample_start=max(728,target.stat().st_size-56*200000)
        f.seek(sample_start);sample=f.read()
    old=np.frombuffer(sample,dtype=dtype)
    starts=np.flatnonzero(old['bar']==boundary)
    if not len(starts) or starts[0]==0:raise ValueError('Final bar/overlap not located')
    cut=sample_start+int(starts[0])*56
    previous=boundary-900
    old_overlap=old[old['bar']==previous];new_overlap=new[new['bar']==previous]
    old_tail=old[old['bar']==boundary];new_tail=new[new['bar']==boundary]
    invalid=(new['flag']!=0)&((new['time']<new['bar'])|(new['time']>=new['bar']+900))
    row={'symbol':symbol,'cut':cut,'boundary':boundary,'previous_bar_records':len(old_overlap),'overlap_equal':old_overlap.tobytes()==new_overlap.tobytes(),'original_tail_records':len(old_tail),'generated_tail_records':len(new_tail),'generated_invalid_times':int(invalid.sum()),'generated_time_reversals':int(np.sum(np.diff(new['time'].astype('int64'))<0)),'generated_first_bad_record':int(np.flatnonzero(invalid)[0]) if np.any(invalid) else None,'last_generated_bar':int(new['bar'][-1]),'last_generated_time':int(new['time'][-1]),'field_matches':{key:np.array_equal(old_tail[key],new_tail[key]) for key in dtype.names}}
    active=new[(new['flag']!=0)&(new['bar']<boundary)]
    original_overlap=old[(old['bar']>=active['bar'][0])&(old['bar']<boundary)]
    hd=np.dtype([('time','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('spread','<i4'),('real','<i8')])
    h=np.fromfile(w/f'preserved/history/default/{symbol}1.hst',dtype=hd,offset=148)
    h=h[(h['time']>=boundary)&(h['time']<boundary+900)]
    aggregate=[h['open'][0],max(h['high']),min(h['low']),h['close'][-1],sum(h['volume'])]
    row['all_overlap_records']=len(active)
    row['all_overlap_bytes_equal']=original_overlap.tobytes()==active.tobytes()
    row['source_m1_rows']=len(h)
    row['source_m1_aggregate_matches_native']=aggregate==[new_tail[k][-1] for k in ['open','high','low','close','volume']]
    if not row['all_overlap_bytes_equal'] or not row['source_m1_aggregate_matches_native'] or np.any(invalid):raise ValueError('Native repair proof failed')
    (w/f'{symbol}-tail-comparison.json').write_text(json.dumps(row,indent=2));results.append(row)
print(json.dumps(results,indent=2))
