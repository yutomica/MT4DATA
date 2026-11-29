"""Validate MT4 HST against merged MT4DATA CSV and emit append-only import files."""
import argparse,hashlib,json,struct,subprocess
from pathlib import Path
import numpy as np
import pandas as pd
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--csv-root',type=Path,required=True)
p.add_argument('--history',type=Path,required=True)
p.add_argument('--fallback-history',type=Path,help='Read default history only when the active server has no file')
p.add_argument('--out-dir',type=Path,required=True)
a=p.parse_args()
a.out_dir.mkdir(parents=True,exist_ok=False)
plans=[]
for symbol in ['USDJPY','EURJPY','EURUSD']:
 for period in [1,15,30,60]:
    path=a.history/f'{symbol}{period}.hst'
    if not path.exists() and a.fallback_history:path=a.fallback_history/path.name
    with path.open('rb') as f:header=f.read(148)
    version=struct.unpack_from('<i',header)[0]
    actual_symbol=header[68:80].split(b'\0')[0].decode('ascii')
    actual_period,digits=struct.unpack_from('<2i',header,80)
    if (actual_symbol,actual_period)!=(symbol,period):raise ValueError('HST identity mismatch')
    if version==401:
        dtype=np.dtype([('time','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('spread','<i4'),('real_volume','<i8')])
    elif version==400:
        dtype=np.dtype([('time','<u4'),('open','<f8'),('low','<f8'),('high','<f8'),('close','<f8'),('volume','<f8')])
    else:raise ValueError('Unsupported HST version')
    if (path.stat().st_size-148)%dtype.itemsize:raise ValueError('Incomplete HST record')
    old=np.memmap(path,mode='r',offset=148,dtype=dtype)
    if len(old)==0 or np.any(np.diff(old['time'].astype('int64'))<=0):raise ValueError('HST timestamps are not unique/ordered')
    csvpath=a.csv_root/symbol/f'{symbol}{period}.csv'
    frame=pd.read_csv(csvpath,header=None,names=['date','time','open','high','low','close','volume'],float_precision='round_trip')
    frame.index=pd.to_datetime(frame['date']+' '+frame['time'],format='%Y.%m.%d %H:%M')
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:raise ValueError('CSV not ordered/unique')
    oldtimes=pd.to_datetime(old['time'],unit='s')
    if not oldtimes.isin(frame.index).all():raise ValueError('Merged CSV loses existing HST bars')
    comparison=frame.loc[oldtimes]
    for field in ['open','high','low','close']:
        if np.any(np.rint(comparison[field].to_numpy()*10**digits)!=np.rint(old[field]*10**digits)):
            raise ValueError(f'{symbol}/{period}: existing HST {field} differs from MT4DATA baseline')
    if np.any(comparison.volume.to_numpy()!=old['volume']):raise ValueError(f'{symbol}/{period}: existing HST volume differs')
    delta=frame.loc[frame.index>oldtimes[-1]]
    if frame.loc[frame.index<=oldtimes[-1]].shape[0]!=len(old):raise ValueError('Historical gaps require a separate import plan')
    target=a.out_dir/f'{symbol}{period}.csv'
    delta.to_csv(target,index=False,header=False,lineterminator='\n')
    with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    plans.append({'symbol':symbol,'period':period,'hst':str(path.resolve()),'hst_sha256':digest,'csv':str(target.resolve()),'csv_windows':subprocess.check_output(['wslpath','-w',str(target.resolve())],text=True).strip(),'csv_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'before_rows':len(old),'added_rows':len(delta),'expected_rows':len(old)+len(delta),'before_last':str(oldtimes[-1]),'after_last':str(frame.index[-1]),'status':'ready' if len(delta) else 'no_change'})
    print(f'{symbol}/{period}: validated {len(old)} existing bars, {len(delta)} append bars',flush=True)
(a.out_dir/'plan.json').write_text(json.dumps(plans,indent=2))
