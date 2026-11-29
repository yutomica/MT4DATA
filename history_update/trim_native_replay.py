"""Exclude real context bars from a native replay, preserving selected records."""
import argparse,hashlib,json,struct,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True);p.add_argument('--latest',required=True);p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve();w.mkdir(parents=True,exist_ok=False)
with a.input.open('rb') as f:h=f.read(728)
period,model,bars=struct.unpack_from('<3i',h,208)
if struct.unpack_from('<i',h)[0]!=405 or model!=0 or period not in [15,30,60]:raise ValueError('Unsupported replay format')
dtype=np.dtype([('bar','<i8'),('skip','V40'),('time','<u4'),('flag','<i4')]);r=np.fromfile(a.input,dtype=dtype,offset=728)
if np.any(np.diff(r['bar'])<0):raise ValueError('Replay bar reversal')
latest=int(datetime.fromisoformat(a.latest).replace(tzinfo=timezone.utc).timestamp());last=latest//(period*60)*(period*60)
cut=int(np.searchsorted(r['bar'],last+period*60));kept=r[:cut]
if not cut or cut==len(r) or kept['bar'][-1]!=last or kept['time'][-1]//60*60!=latest:raise ValueError('Replay/context separation or latest M1 not confirmed')
bias=bars-len(np.unique(r['bar']))
if bias not in [0,1]:raise ValueError('Unsupported replay bar count bias')
updated=bytearray(h);struct.pack_into('<i',updated,216,len(np.unique(kept['bar']))+bias);struct.pack_into('<i',updated,224,last)
# Native TestToDate is excluded context; this staging header is bounded to kept data.
struct.pack_into('<i',updated,476,(latest//86400+1)*86400)
dest=w/a.input.name
with dest.open('xb') as f:f.write(updated);f.write(kept.tobytes())
subprocess.run([sys.executable,str(Path(__file__).with_name('fxt_delta.py')),'inspect','--target',str(dest),'--work',str(w/'inspection')],check=True)
with a.input.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
(w/'trim.json').write_text(json.dumps({'input':str(a.input.resolve()),'input_sha256':digest,'output':str(dest),'retained_records':len(kept),'excluded_context_records':len(r)-len(kept),'retained_body_sha256':hashlib.sha256(kept.tobytes()).hexdigest(),'header_changes':[216,224,476],'latest_m1':a.latest},indent=2))
