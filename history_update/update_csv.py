"""Clean M1 CSVs or merge an incremental download while preserving prior bars."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path
import pandas as pd

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--existing',type=Path,required=False)
p.add_argument('--download',type=Path,required=False)
p.add_argument('--symbol',choices=['USDJPY','EURJPY','EURUSD'],required=False)
p.add_argument('--boundary',required=False)
p.add_argument('--out-dir',type=Path,required=False)
p.add_argument('--input',type=Path,help='Clean one CSV without merging or touching MT4')
p.add_argument('-o','--output',type=Path)
p.add_argument('--replay-source',type=Path,help='Prepared seven-column M1 CSV for isolated native tail replay')
p.add_argument('--shift-days',type=int,default=7)
a=p.parse_args()
if a.replay_source:
    if not a.symbol or not a.out_dir or a.out_dir.exists() or a.shift_days<=0 or a.shift_days%7:raise ValueError('Replay requires symbol, new output directory and positive whole-week shift')
    df=pd.read_csv(a.replay_source,header=None,names=['date','time','open','high','low','close','volume'],float_precision='round_trip')
    df.index=pd.to_datetime(df.pop('date')+' '+df.pop('time'),format='%Y.%m.%d %H:%M')
    if not df.index.is_unique or not df.index.is_monotonic_increasing:raise ValueError('Replay source not ordered/unique')
    latest=df.index[-1];start=latest.normalize()-pd.Timedelta(days=14)
    original=df.loc[start:latest].copy();shift=pd.Timedelta(days=a.shift_days)
    replay=original.copy();replay.index-=shift
    guard=df.loc[(df.index>=replay.index[-1].normalize()+pd.Timedelta(days=1))&(df.index<=(replay.index[-1].normalize()+pd.Timedelta(days=5)))].copy()
    if guard.empty or guard.index[0].normalize()<=replay.index[-1].normalize():raise ValueError('Need actual subsequent trading-day context at replay dates')
    guard=guard.loc[guard.index.normalize()==guard.index[0].normalize()]
    combined=pd.concat([replay,guard])
    if not combined.index.is_unique or not combined.index.is_monotonic_increasing:raise ValueError('Replay/context overlap')
    if combined.isna().any().any() or combined.isin([float('inf'),float('-inf')]).any().any():raise ValueError('Invalid replay input')
    if (combined[['open','high','low','close']]<=0).any().any() or (combined.volume<0).any() or (combined.volume%1!=0).any():raise ValueError('Invalid replay OHLCV')
    if (combined.low>combined[['open','close']].min(axis=1)).any() or (combined.high<combined[['open','close']].max(axis=1)).any():raise ValueError('Invalid replay prices')
    a.out_dir.mkdir(parents=True);counts={}
    for period in [1,15,30,60]:
        bars=combined if period==1 else combined.resample(f'{period}min',origin='start_day').agg({'open':'first','high':'max','low':'min','close':'last','volume':'sum'}).dropna()
        bars=bars.copy();bars.volume=bars.volume.astype('int64');counts[str(period)]=len(bars)
        bars.insert(0,'date',bars.index.strftime('%Y.%m.%d'));bars.insert(1,'time',bars.index.strftime('%H:%M'))
        bars.to_csv(a.out_dir/f'{a.symbol}{period}.csv',header=False,index=False,lineterminator='\n')
    with a.replay_source.open('rb') as f:source_hash=hashlib.file_digest(f,'sha256').hexdigest()
    manifest={'purpose':'Temporary native-generator replay, never production history','source':str(a.replay_source.resolve()),'source_sha256':source_hash,'original_start':str(original.index[0]),'original_latest':str(latest),'replay_start':str(replay.index[0]),'replay_latest':str(replay.index[-1]),'shift_seconds':int(shift.total_seconds()),'context_first':str(guard.index[0]),'context_last':str(guard.index[-1]),'replay_m1_rows':len(replay),'context_m1_rows':len(guard),'counts':counts,'context_policy':'Actual source bars at their original dates. Context is generated to stabilize the preceding bar, then excluded by trim_native_replay. Only replay timestamps are translated; OHLCV unchanged.'}
    (a.out_dir/'replay.json').write_text(json.dumps(manifest,indent=2));print(json.dumps(manifest));raise SystemExit(0)
clean=a.input is not None
if clean:
    if any([a.existing,a.download,a.boundary,a.out_dir]):p.error('--input cannot be combined with merge arguments')
    output=a.output or a.input.with_name(a.input.stem+'_cleaned.csv')
    if output.resolve()==a.input.resolve() or output.exists():raise FileExistsError('Use a new output path')
else:
    if not all([a.existing,a.download,a.symbol,a.boundary,a.out_dir]) or a.output:p.error('Merge requires --existing --download --symbol --boundary --out-dir')
    if a.out_dir.exists():raise FileExistsError(a.out_dir)
    boundary=pd.Timestamp(a.boundary)
    if boundary.second or boundary.microsecond:raise ValueError('Boundary must be a minute timestamp')
frames=[];inputs=[]
for path in ([a.input] if clean else [a.existing,a.download]):
    if path.suffix.lower()=='.zip':
        if not a.symbol:p.error('ZIP input requires --symbol')
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None:raise ValueError('ZIP CRC failure')
            names=[n for n in z.namelist() if n.lower().endswith('.csv')]
            if names!=[a.symbol+'_M1.csv']:raise ValueError('Unexpected CSV member/symbol')
            with z.open(names[0]) as f:df=pd.read_csv(f,header=None,dtype=str,encoding='utf-8-sig')
    else:df=pd.read_csv(path,header=None,dtype=str,encoding='utf-8-sig')
    canonical=list(df.iloc[0])==['time','open','high','low','close','volume']
    if canonical:
        df=df.iloc[1:]
        times=pd.to_datetime(df[0],format='%Y-%m-%d %H:%M:%S');values=df.iloc[:,1:].copy()
    elif df.shape[1]==6:
        times=pd.to_datetime(df[0],format='%Y.%m.%d %H:%M');values=df.iloc[:,1:].copy()
    elif df.shape[1]==7:
        times=pd.to_datetime(df[0]+' '+df[1],format='%Y.%m.%d %H:%M');values=df.iloc[:,2:].copy()
    else:raise ValueError('Expected MT4DATA six/seven-column input')
    if (times.dt.second!=0).any() or (times.dt.microsecond!=0).any():raise ValueError('M1 timestamp must be minute-aligned')
    values.columns=['open','high','low','close','volume']
    values.index=pd.DatetimeIndex(times)
    values=values.loc[values.index>=pd.Timestamp('2015-07-01')]
    numeric=values.apply(pd.to_numeric)
    if numeric.isna().any().any() or numeric.isin([float('inf'),float('-inf')]).any().any():raise ValueError('Nonfinite OHLCV')
    if (numeric[['open','high','low','close']]<=0).any().any() or (numeric.volume<0).any() or (numeric.volume%1!=0).any():raise ValueError('Invalid OHLCV')
    if (numeric.low>numeric[['open','close']].min(axis=1)).any() or (numeric.high<numeric[['open','close']].max(axis=1)).any():raise ValueError('Inconsistent OHLC')
    duplicated=numeric[numeric.index.duplicated(keep=False)]
    if not duplicated.empty and (duplicated.groupby(level=0).nunique()>1).any().any():raise ValueError('Conflicting duplicate timestamps')
    values=values.loc[~values.index.duplicated(keep='first')].sort_index()
    if values.empty:raise ValueError('No usable data')
    frames.append(values)
    with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    inputs.append({'path':str(path.resolve()),'sha256':digest,'rows':len(values),'first':str(values.index[0]),'last':str(values.index[-1])})
if clean:
    output.parent.mkdir(parents=True,exist_ok=True)
    result=frames[0].copy()
    if df.shape[1]==7:
        result.insert(0,'date',result.index.strftime('%Y.%m.%d'));result.insert(1,'time',result.index.strftime('%H:%M'))
    else:result.insert(0,'time',result.index.strftime('%Y.%m.%d %H:%M'))
    result.to_csv(output,index=False,header=False,lineterminator='\n')
    print(json.dumps({'output':str(output.resolve()),'rows':len(result),'input':inputs[0]}))
    raise SystemExit(0)
old,new=frames
if not old.index.min()<=boundary<=old.index.max() or new.index.min()>boundary:raise ValueError('Boundary not covered')
common=old.index.intersection(new.index)
common=common[common>=boundary]
if not len(common):raise ValueError('No boundary overlap')
left=old.loc[common].apply(pd.to_numeric);right=new.loc[common].apply(pd.to_numeric)
bad=(left!=right).any(axis=1)
a.out_dir.mkdir(parents=True)
if bad.any():
    pd.concat({'existing':old.loc[common[bad]],'download':new.loc[common[bad]]},axis=1).to_csv(a.out_dir/'conflicts.csv')
    raise ValueError('Overlap conflicts; originals preserved')
added=new.loc[(new.index>=boundary)&~new.index.isin(old.index)]
merged=pd.concat([old,added]).sort_index()
# Source history can predate the FXT; preserve it, and state the downloaded upper bound separately.
full=merged.copy();full.insert(0,'time',full.index.strftime('%Y.%m.%d %H:%M'))
full.to_csv(a.out_dir/(a.symbol+'_M1_cleaned.csv'),header=False,index=False,lineterminator='\n')
export=merged.loc[merged.index<=new.index.max()].apply(pd.to_numeric)
for period in [1,15,30,60]:
    bars=export if period==1 else export.resample(str(period)+'min',origin='start_day',label='left',closed='left').agg({'open':'first','high':'max','low':'min','close':'last','volume':'sum'}).dropna()
    bars=bars.copy();bars['volume']=bars.volume.astype('int64')
    bars.insert(0,'date',bars.index.strftime('%Y.%m.%d'));bars.insert(1,'time',bars.index.strftime('%H:%M'))
    bars.to_csv(a.out_dir/(a.symbol+str(period)+'.csv'),header=False,index=False,lineterminator='\n')
gaps=export.index.to_series().diff()
gaps=gaps[(gaps>pd.Timedelta(minutes=1))&(gaps.index>=boundary)]
gaps.to_csv(a.out_dir/'gap_candidates.csv',header=['duration'])
manifest={'status':'prepared' if len(added) else 'no_change','symbol':a.symbol,'inputs':inputs,'boundary':str(boundary),'download_latest':str(new.index.max()),'added_rows':len(added),'overlap_rows_verified':len(common),'output_rows':len(merged),'gap_candidates':len(gaps),'note':'Gap candidates require market-calendar review; MT4 files have not been changed.'}
(a.out_dir/'manifest.json').write_text(json.dumps(manifest,indent=2))
print(json.dumps(manifest),flush=True)
