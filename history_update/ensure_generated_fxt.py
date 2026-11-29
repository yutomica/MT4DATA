"""Validate native staging FXT; repair the known absolute-final-bar defect.

Unknown failures are retained and rejected. Native replay runs only after the
failure is confined to the entirely invalid last bar. No production FXT is
changed here; the normal transactional delta engine remains the apply gate.
"""
import argparse,hashlib,json,os,re,subprocess,sys
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--candidate',type=Path,required=True)
p.add_argument('--csv-root',type=Path,required=True)
p.add_argument('--inspection-dir',type=Path,required=True)
p.add_argument('--cache',type=Path,required=True)
p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve();w.mkdir(parents=True,exist_ok=False);scripts=Path(__file__).resolve().parent
cmd=[sys.executable,str(scripts/'fxt_delta.py'),'inspect','--target',str(a.candidate),'--work',str(w/'inspection')]
r=subprocess.run(cmd,capture_output=True,text=True);(w/'initial-inspection.log').write_text(r.stdout+r.stderr)
if r.returncode==0:
    (w/'complete.json').write_text(json.dumps({'status':'valid_native','candidate':str(a.candidate.resolve())},indent=2));raise SystemExit(0)
match=re.search(r'inconsistent modeled time at record (\d+)',r.stderr)
if not match:raise ValueError('Unknown native failure; diagnosis required, candidate retained')
dtype=np.dtype([('bar','<i8'),('prices','<f8',4),('volume','<i8'),('time','<u4'),('flag','<i4')])
rows=np.memmap(a.candidate,dtype=dtype,offset=728,mode='r');last=int(rows['bar'][-1]);tail_start=int(np.searchsorted(rows['bar'],last))
if int(match[1])!=tail_start:raise ValueError('Failure is not confined to final bar')
import struct
with a.candidate.open('rb') as f:h=f.read(728)
symbol=h[196:208].split(b'\0')[0].decode('ascii');period=struct.unpack_from('<i',h,208)[0]
tail=rows[tail_start:]
if not np.all((tail['flag']!=0)&((tail['time']<last)|(tail['time']>=last+period*60))):raise ValueError('Unrecognized mixed final-bar defect')
cache=a.cache.resolve()/symbol
if not cache.exists():
    subprocess.run([sys.executable,str(scripts/'native_replay.py'),'--symbol',symbol,'--csv-root',str(a.csv_root),'--inspection-dir',str(a.inspection_dir),'--work',str(cache)],check=True)
if not (cache/'complete.json').is_file() or not (cache/'restored.json').is_file():raise ValueError('Replay cache incomplete; inspect recovery before retry')
mapping=json.loads((cache/'csv/replay.json').read_text())
with (a.csv_root/symbol/f'{symbol}1.csv').open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
if digest!=mapping['source_sha256']:raise ValueError('Replay cache source changed')
name=f'{symbol}{period}_0';raw_replay=cache/name/(name+'.fxt');replay=cache/name/'trimmed'/(name+'.fxt')
proof=json.loads((cache/name/'generation.json').read_text())
if not proof['independent_repeat'] or len(proof['results'])!=2 or proof['results'][0]['sha256']!=proof['results'][1]['sha256']:raise ValueError('Independent native replay not proven')
with raw_replay.open('rb') as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!=proof['results'][0]['sha256']:raise ValueError('Native replay changed')
trimmed=json.loads((cache/name/'trimmed/inspection/inspection.json').read_text())
with replay.open('rb') as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!=trimmed['sha256']:raise ValueError('Trimmed replay changed')
subprocess.run([sys.executable,str(scripts/'validate_replay_tail.py'),'--reference',str(a.candidate),'--replay',str(replay),'--mapping',str(cache/'csv/replay.json'),'--expected-bars',str(a.csv_root/symbol/f'{symbol}{period}.csv'),'--expected-m1',str(a.csv_root/symbol/f'{symbol}1.csv'),'--work',str(w/'repair')],check=True)
repair=json.loads((w/'repair/repair.json').read_text())
del tail,rows
original=w/'original-native.fxt';os.rename(a.candidate,original)
os.rename(repair['output'],a.candidate)
(w/'complete.json').write_text(json.dumps({'status':'repaired_and_validated','candidate':str(a.candidate.resolve()),'original_native':str(original),'repair':repair,'independent_replay':str(cache/name/'generation.json')},indent=2))
print(symbol,period,'native final-bar defect repaired and validated',flush=True)
