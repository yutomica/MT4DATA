"""Replace a corrupt final M15 bar with validated native MT4 regeneration.
Explicit repair workflow, separate from the normal delta updater. Header,
preceding bytes and final aggregate OHLCV must stay unchanged.
"""
import argparse,hashlib,json,os,struct,subprocess
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('action',choices=['prepare','apply','rollback'])
p.add_argument('--original-info',type=Path)
p.add_argument('--candidate',type=Path)
p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve()
dtype=np.dtype([('bar','<i8'),('prices','<f8',4),('volume','<i8'),('time','<u4'),('flag','<i4')])
if a.action=='prepare':
    if not a.original_info or not a.candidate:p.error('prepare requires original-info and candidate')
    info=json.loads(a.original_info.read_text());target=Path(info['path']).resolve()
    if info['symbol'] not in ['EURJPY','EURUSD'] or info['period']!=15:raise ValueError('Repair is limited to the diagnosed M15 symbols')
    with target.open('rb') as f:
        header=f.read(728)
        sample_start=max(728,target.stat().st_size-56*10000)
        f.seek(sample_start);sample=f.read()
    if header.hex()!=info['header']:raise ValueError('Original header changed')
    old=np.frombuffer(sample,dtype=dtype);boundary=info['last']
    hits=np.flatnonzero(old['bar']==boundary)
    if not len(hits) or hits[0]==0:raise ValueError('Cannot locate complete final bar and overlap')
    cut=sample_start+int(hits[0])*56;tail=sample[int(hits[0])*56:]
    old_tail=np.frombuffer(tail,dtype=dtype)
    if not np.all(old_tail['bar']==boundary):raise ValueError('Unexpected final bar layout')
    if not np.all((old_tail['time']<boundary)|(old_tail['time']>=boundary+900)):raise ValueError('Expected exactly the diagnosed corrupt final bar')
    with a.candidate.open('rb') as f:new_header=f.read(728)
    if struct.unpack_from('<i',new_header)[0]!=405 or new_header[196:216]!=header[196:216]:raise ValueError('Candidate identity mismatch')
    new=np.fromfile(a.candidate,dtype=dtype,offset=728)
    if np.any(np.diff(new['bar'])<0) or np.any(np.diff(new['time'].astype('int64'))<0):raise ValueError('Candidate time reversal')
    if np.any((new['flag']!=0)&((new['time']<new['bar'])|(new['time']>=new['bar']+900))):raise ValueError('Candidate has invalid modeled times')
    previous=boundary-900
    left=old[old['bar']==previous];right=new[new['bar']==previous]
    if not len(left) or left.tobytes()!=right.tobytes():raise ValueError('Native overlap differs')
    fixed=new[new['bar']==boundary].tobytes()
    fixed_rows=np.frombuffer(fixed,dtype=dtype)
    if not len(fixed_rows):raise ValueError('Native tail missing')
    if not np.array_equal(old_tail[-1]['prices'],fixed_rows[-1]['prices']) or old_tail[-1]['volume']!=fixed_rows[-1]['volume']:raise ValueError('Native final OHLCV differs')
    if np.any(~np.isfinite(fixed_rows['prices'])) or np.any(fixed_rows['prices']<=0):raise ValueError('Invalid native tail prices')
    if not np.all(fixed_rows['prices'][:,0]==old_tail[0]['prices'][0]):raise ValueError('Native tail open differs')
    if np.any(fixed_rows['prices'][:,2]>np.minimum(fixed_rows['prices'][:,0],fixed_rows['prices'][:,3])) or np.any(fixed_rows['prices'][:,1]<np.maximum(fixed_rows['prices'][:,0],fixed_rows['prices'][:,3])):raise ValueError('Invalid native tail OHLC')
    original=hashlib.sha256();prefix=hashlib.sha256()
    with target.open('rb') as f:
        remaining=cut
        while remaining:
            chunk=f.read(min(8*1024*1024,remaining))
            if not chunk:raise ValueError('Truncated original')
            prefix.update(chunk);remaining-=len(chunk)
        actual_tail=f.read()
    original=prefix.copy();original.update(actual_tail)
    if original.hexdigest()!=info['sha256'] or actual_tail!=tail:raise ValueError('Original changed')
    expected=prefix.copy();expected.update(fixed)
    manifest={'status':'prepared','target':str(target),'original_sha256':info['sha256'],'expected_sha256':expected.hexdigest(),'prefix_sha256':prefix.hexdigest(),'cut':cut,'size':info['size'],'new_size':cut+len(fixed),'boundary':boundary,'original_records':len(old_tail),'replacement_records':len(fixed_rows),'header_sha256':hashlib.sha256(header).hexdigest(),'old_tail_sha256':hashlib.sha256(tail).hexdigest(),'new_tail_sha256':hashlib.sha256(fixed).hexdigest(),'candidate':str(a.candidate.resolve()),'candidate_sha256':hashlib.sha256(a.candidate.read_bytes()).hexdigest(),'changed_fields':['corrupt_final_bar_records'],'preceding_bytes_header_and_final_ohlcv_unchanged':True,'model_quality_note':'Original quality label retained; not recalculated.'}
    manifest['overlap_records']=len(old[old['bar']==previous])
    w.mkdir(parents=True,exist_ok=False)
    for name,data in [('original-header.bin',header),('original-tail.bin',tail),('repaired-tail.bin',fixed)]:
        with (w/name).open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
else:
    manifest=json.loads((w/'manifest.json').read_text());target=Path(manifest['target'])
    production='/MetaQuotes/Terminal/' in str(target)
    ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
    if production:
        if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('MT4 running')
        targetwin=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
    lock=target.with_name(target.name+'.repair-lock')
    for name,key in [('original-header.bin','header_sha256'),('original-tail.bin','old_tail_sha256'),('repaired-tail.bin','new_tail_sha256')]:
        if hashlib.sha256((w/name).read_bytes()).hexdigest()!=manifest[key]:raise ValueError('Recovery file changed')
    prefix=hashlib.sha256()
    with target.open('rb') as f:
        remaining=manifest['cut']
        while remaining:
            chunk=f.read(min(8*1024*1024,remaining))
            if not chunk:raise ValueError('Retained prefix truncated')
            prefix.update(chunk);remaining-=len(chunk)
        tail=f.read()
    if prefix.hexdigest()!=manifest['prefix_sha256']:raise ValueError('Retained prefix changed; no writes')
    actual=prefix.copy();actual.update(tail)
    if a.action=='apply':
        if manifest['status'] not in ['prepared','restored'] or actual.hexdigest()!=manifest['original_sha256']:raise ValueError('Not prepared/restored or target changed')
        if production:
            attrs=subprocess.check_output(['/mnt/c/Windows/System32/attrib.exe',targetwin],text=True)
            if 'R' not in attrs[:20]:raise ValueError('Expected protected original')
            (w/'attributes-before.txt').write_text(attrs)
        with lock.open('x') as f:f.write(str(w));f.flush();os.fsync(f.fileno())
        manifest['status']='applying'
        with (w/'manifest.json').open('w') as f:json.dump(manifest,f,indent=2);f.flush();os.fsync(f.fileno())
        data=(w/'repaired-tail.bin').read_bytes();expected=manifest['expected_sha256'];size=manifest['new_size']
    else:
        if manifest['status']=='verified' and not lock.exists():
            if actual.hexdigest()!=manifest['expected_sha256']:raise ValueError('Verified repair changed since completion')
            with lock.open('x') as f:f.write(str(w));f.flush();os.fsync(f.fileno())
        if manifest['status'] not in ['applying','applied','verified'] or not lock.exists() or lock.read_text()!=str(w):raise ValueError('No matching repair to restore')
        data=(w/'original-tail.bin').read_bytes();expected=manifest['original_sha256'];size=manifest['size']
    if production:subprocess.run(['/mnt/c/Windows/System32/attrib.exe','-R',targetwin],check=True)
    try:
        with target.open('r+b') as f:
            f.seek(manifest['cut']);f.write(data);f.truncate(size);f.flush();os.fsync(f.fileno())
    finally:
        if production:subprocess.run(['/mnt/c/Windows/System32/attrib.exe','+R',targetwin],check=True)
    digest=hashlib.sha256()
    with target.open('rb') as f:
        while chunk:=f.read(8*1024*1024):digest.update(chunk)
    if digest.hexdigest()!=expected:raise ValueError('Post-write full hash mismatch; rollback required')
    if production:
        attrs=subprocess.check_output(['/mnt/c/Windows/System32/attrib.exe',targetwin],text=True)
        if 'R' not in attrs[:20]:raise ValueError('Read-only attribute missing')
        (w/'attributes-after.txt').write_text(attrs)
    manifest['status']='applied' if a.action=='apply' else 'restored'
    if a.action=='rollback':lock.unlink()
with (w/'manifest.next.json').open('w') as f:json.dump(manifest,f,indent=2);f.flush();os.fsync(f.fileno())
os.replace(w/'manifest.next.json',w/'manifest.json')
print(json.dumps(manifest),flush=True)
