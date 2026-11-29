"""Validate a translated native replay against unshifted native ticks.

Only a wholly corrupt final bar may be replaced. The output is a NEW staging
FXT, never an in-place production mutation. All retained bytes are identical.
"""
import argparse,csv,hashlib,json,struct,subprocess,sys,io
from pathlib import Path
import numpy as np
from datetime import datetime,timezone

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--reference',type=Path,required=True)
p.add_argument('--replay',type=Path,required=True)
p.add_argument('--mapping',type=Path,required=True)
p.add_argument('--expected-bars',type=Path,required=True)
p.add_argument('--expected-m1',type=Path,required=True)
p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve();w.mkdir(parents=True,exist_ok=False)
dtype=np.dtype([('bar','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('time','<u4'),('flag','<i4')])
mapping=json.loads(a.mapping.read_text());shift=mapping['shift_seconds']
with a.reference.open('rb') as f:header=f.read(728)
with a.replay.open('rb') as f:rh=f.read(728)
if header[196:216]!=rh[196:216] or struct.unpack_from('<i',header)[0]!=405:raise ValueError('Replay identity mismatch')
period=struct.unpack_from('<i',header,208)[0];last=struct.unpack_from('<i',header,224)[0]
old=np.memmap(a.reference,dtype=dtype,offset=728,mode='r')
new=np.fromfile(a.replay,dtype=dtype,offset=728)
new['bar']+=shift;new['time']=(new['time'].astype('int64')+shift).astype('uint32')
start=int(np.searchsorted(old['bar'],last));tail=old[start:]
if not len(tail) or not np.all(tail['bar']==last):raise ValueError('Invalid reference final bar')
bad=(tail['flag']!=0)&((tail['time']<last)|(tail['time']>=last+period*60))
if not np.all(bad):raise ValueError('Repair is limited to an entirely invalid final bar')
fixed=new[new['bar']==last]
if not len(fixed) or np.any(fixed['flag']==0):raise ValueError('Replay final modeled bar missing')
if np.any(np.diff(new['bar'])<0) or np.any(np.diff(new['time'].astype('int64'))<0):raise ValueError('Replay time reversal')
if np.any((new['flag']!=0)&((new['time']<new['bar'])|(new['time']>=new['bar']+period*60))):raise ValueError('Replay modeled time invalid')
compare=last//86400*86400-3*86400
left_start=int(np.searchsorted(old['bar'],compare));left=old[left_start:start]
right=new[(new['bar']>=compare)&(new['bar']<last)]
if len(np.unique(left['bar']))<24 or left.tobytes()!=right.tobytes():raise ValueError('Native replay compatibility not proven across prior bars')
# The reference path is the prepared aggregate CSV, not the broken FXT.
with a.expected_bars.open('rb') as stream:
    start_byte=max(0,a.expected_bars.stat().st_size-131072);stream.seek(start_byte)
    if start_byte:stream.readline()
    bar_text=stream.read().decode('utf-8-sig')
with io.StringIO(bar_text) as stream:
    expected=None
    for row in csv.reader(stream):
        stamp=int(datetime.strptime(row[0]+' '+row[1],'%Y.%m.%d %H:%M').replace(tzinfo=timezone.utc).timestamp())
        if stamp==last:expected=row
if expected is None:raise ValueError('Expected final source bar missing')
for key,val in zip(['open','high','low','close','volume'],expected[2:]):
    if float(fixed[-1][key])!=float(val):raise ValueError('Replayed final OHLCV differs from source')
latest=int(datetime.fromisoformat(mapping['original_latest']).replace(tzinfo=timezone.utc).timestamp())
if int(fixed[-1]['time'])//60*60!=latest or np.any(fixed['time']>latest+59):raise ValueError('Replay does not terminate at latest source M1')
from replay_m1 import validate_m1
source_count,compressed_closes=validate_m1(fixed,last,period,a.expected_m1)
for key in ['open','high','low','close','volume']:
    if fixed[-1][key]!=tail[-1][key]:raise ValueError('Repair would change final aggregate')
cut=728+start*56;dest=w/a.reference.name;prefix=hashlib.sha256();full=hashlib.sha256()
with a.reference.open('rb') as src,dest.open('xb') as out:
    remaining=cut
    while remaining:
        chunk=src.read(min(8*1024*1024,remaining))
        if not chunk:raise ValueError('Truncated reference')
        out.write(chunk);prefix.update(chunk);full.update(chunk);remaining-=len(chunk)
    out.write(fixed.tobytes());full.update(fixed.tobytes())
subprocess.run([sys.executable,str(Path(__file__).with_name('fxt_delta.py')),'inspect','--target',str(dest),'--work',str(w/'inspection')],check=True)
manifest={'status':'validated_repair','reference':str(a.reference.resolve()),'replay':str(a.replay.resolve()),'mapping':str(a.mapping.resolve()),'output':str(dest),'shift_seconds':shift,'cut':cut,'boundary':last,'old_tail_records':len(tail),'new_tail_records':len(fixed),'overlap_records':len(left),'overlap_bars':len(np.unique(left['bar'])),'retained_prefix_sha256':prefix.hexdigest(),'repaired_sha256':full.hexdigest(),'tail_sha256':hashlib.sha256(fixed.tobytes()).hexdigest(),'source_final_ohlcv_verified':True,'source_m1_rows_verified':source_count,'native_compressed_minute_closes':compressed_closes,'latest_m1_verified':True,'retained_prefix_and_header_unchanged':True}
(w/'repair.json').write_text(json.dumps(manifest,indent=2));print(json.dumps(manifest))
