"""FXT v405/728/56 delta preparation, transactional apply, and rollback.
No MT4 launch. Requires a separately generated, overlapping model-0 FXT.
"""
import argparse
import hashlib
import json
import os
import struct
import subprocess
from pathlib import Path
import numpy as np
from file_hash import sha256_file

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('action',choices=['inspect','prepare','apply','rollback'])
p.add_argument('--target',type=Path)
p.add_argument('--delta',type=Path)
p.add_argument('--work',type=Path,required=True)
p.add_argument('--replace-tail',action='store_true')
p.add_argument('--target-inspection',type=Path,help='Reuse a full structural inspection only after a fresh whole-file hash match')
a=p.parse_args()
w=a.work.resolve()
dtype=np.dtype([('bar','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('time','<u4'),('flag','<i4')])
if a.action in ['inspect','prepare']:
    if not a.target or (a.action=='prepare' and not a.delta):
        p.error('prepare requires --target and --delta')
    paths=[a.target.resolve(strict=True)]
    if a.action=='prepare':paths.append(a.delta.resolve(strict=True))
    if (len(paths)==2 and paths[0]==paths[1]) or w.exists():
        raise ValueError('Distinct inputs and a new work directory required')
    infos=[]
    for path in paths:
        stat=path.stat()
        if a.action=='prepare' and path==paths[0] and a.target_inspection:
            cached=json.loads(a.target_inspection.read_text())
            if cached['path']!=str(path) or cached['size']!=stat.st_size or sha256_file(path)!=cached['sha256']:raise ValueError('Cached full inspection does not match current target bytes')
            with path.open('rb') as f:
                if f.read(728).hex()!=cached['header']:raise ValueError('Cached inspected header mismatch')
            cached['inspection_reused_from']=str(a.target_inspection.resolve())
            cached['fresh_full_hash_verified']=True
            infos.append(cached)
            continue
        if stat.st_size<=728 or (stat.st_size-728)%56:
            raise ValueError(f'{path}: unsupported FXT size')
        with path.open('rb') as f:
            header=f.read(728)
            version=struct.unpack_from('<i',header)[0]
            symbol=header[196:208].split(b'\0')[0].decode('ascii')
            period,model,bars,first,last=struct.unpack_from('<5i',header,208)
            if version!=405 or symbol not in ['USDJPY','EURJPY','EURUSD'] or period not in [15,30,60] or model!=0:
                raise ValueError(f'{path}: unsupported FXT identity')
            if struct.unpack_from('<2i',header,432)!=(0,0) or struct.unpack_from('<i',header,484)[0]!=0:
                raise ValueError('Unsupported internal bar references or generation errors')
            digest=hashlib.sha256(header)
            count=0; previous_bar=None; previous_time=None; unique=0; first_bar=None
            tail_start=728; previous_start=728; offset=728
            while chunk:=f.read(56*100000):
                digest.update(chunk)
                records=np.frombuffer(chunk,dtype=dtype)
                invalid=(records['bar'] % (period*60)!=0) | ((records['flag']!=0) & ((records['time']<records['bar']) | (records['time']>=records['bar']+period*60)))
                if np.any(invalid):
                    bad=int(np.flatnonzero(invalid)[0])
                    raise ValueError(f'{path}: inconsistent modeled time at record {count+bad}; no writes performed')
                if np.any(np.diff(records['bar'])<0) or np.any(np.diff(records['time'].astype('int64'))<0):
                    raise ValueError(f'{path}: time reversal')
                if previous_time is not None and (int(records['bar'][0])<previous_bar or int(records['time'][0])<previous_time):
                    raise ValueError(f'{path}: chunk time reversal')
                for field in ['open','high','low','close']:
                    if np.any(~np.isfinite(records[field])) or np.any(records[field]<=0):
                        raise ValueError(f'{path}: invalid price')
                if np.any(records['low']>np.minimum(records['open'],records['close'])) or np.any(records['high']<np.maximum(records['open'],records['close'])) or np.any(records['volume']<0):
                    raise ValueError(f'{path}: invalid OHLCV')
                starts=np.flatnonzero(np.r_[records['bar'][0]!=previous_bar,np.diff(records['bar'])!=0])
                for idx in starts:
                    previous_start=tail_start;tail_start=offset+int(idx)*56
                unique+=len(starts)
                active=np.flatnonzero(records['flag']!=0)
                if first_bar is None and len(active):first_bar=int(records['bar'][active[0]])
                if first_bar is not None and np.any((records['flag']==0) & (records['bar']>=first_bar)):
                    raise ValueError('Unexpected warm-up records after modeling started')
                previous_bar=int(records['bar'][-1]);previous_time=int(records['time'][-1])
                count+=len(records);offset+=len(chunk)
        if first_bar!=first or previous_bar!=last or bars-unique not in [0,1]:
            raise ValueError(f'{path}: header/body count or period mismatch ({unique} vs {bars})')
        if path.stat().st_size!=stat.st_size or path.stat().st_mtime_ns!=stat.st_mtime_ns:
            raise ValueError('Input changed during validation')
        infos.append({'path':str(path),'size':stat.st_size,'sha256':digest.hexdigest(),'header':header.hex(),'symbol':symbol,'period':period,'bars':bars,'body_bars':unique,'bar_count_bias':bars-unique,'first':first,'last':last,'last_time':previous_time,'tail_start':tail_start,'previous_start':previous_start})
    if a.action=='inspect':
        w.mkdir(parents=True)
        (w/'inspection.json').write_text(json.dumps(infos[0],indent=2))
        print(json.dumps({k:v for k,v in infos[0].items() if k!='header'}))
        raise SystemExit(0)
    old,new=infos
    if (old['symbol'],old['period'])!=(new['symbol'],new['period']):raise ValueError('Identity mismatch')
    oldh=bytes.fromhex(old['header']);newh=bytes.fromhex(new['header'])
    for start,end in [(0,68),(196,216),(256,272),(296,320)]:
        if oldh[start:end]!=newh[start:end]:raise ValueError('Incompatible generation/price specification')
    if new['last_time']<=old['last_time']:raise ValueError('No newer modeled data')
    boundary=old['last'] if a.replace_tail else old['last']+old['period']*60
    cut=old['tail_start'] if a.replace_tail else old['size']
    compare_start=old['previous_start'] if a.replace_tail else old['tail_start']
    with paths[0].open('rb') as f:
        f.seek(compare_start);overlap=f.read(cut-compare_start)
    if not overlap:raise ValueError('A complete overlap bar is required')
    overlap_bar=struct.unpack_from('<q',overlap)[0]
    delta_start=None;overlap_start=None;added_bars=0
    with paths[1].open('rb') as f:
        f.seek(728);offset=728;previous=None
        while chunk:=f.read(56*100000):
            r=np.frombuffer(chunk,dtype=dtype)
            if overlap_start is None:
                hits=np.flatnonzero(r['bar']==overlap_bar)
                if len(hits):overlap_start=offset+int(hits[0])*56
            if delta_start is None:
                hits=np.flatnonzero(r['bar']>=boundary)
                if len(hits):delta_start=offset+int(hits[0])*56
            starts=np.r_[r['bar'][0]!=previous,np.diff(r['bar'])!=0]
            added_bars+=int(np.count_nonzero(starts & (r['bar']>=boundary)))
            previous=int(r['bar'][-1]);offset+=len(chunk)
        if overlap_start is None or delta_start is None:raise ValueError('Delta lacks overlap or new range')
        f.seek(overlap_start)
        if f.read(len(overlap))!=overlap or overlap_start+len(overlap)!=delta_start:
            raise ValueError('Overlap differs; generation continuity not established')
    updated=bytearray(oldh)
    struct.pack_into('<i',updated,216,old['bars']-(1 if a.replace_tail else 0)+added_bars)
    struct.pack_into('<i',updated,224,new['last'])
    updated[476:480]=newh[476:480]
    # Preserve original modeling-quality label; it is not a new quality measurement.
    w.mkdir(parents=True)
    with paths[0].open('rb') as f:
        f.seek(cut);tail=f.read()
    if a.replace_tail:
        with paths[1].open('rb') as f:
            f.seek(delta_start)
            if f.read(len(tail))!=tail:raise ValueError('Existing tail is not an identical prefix of regenerated tail; replacement refused')
    for name,data in [('original-header.bin',oldh),('original-tail.bin',tail),('updated-header.bin',updated)]:
        with (w/name).open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    delta_hash=hashlib.sha256()
    with paths[1].open('rb') as f,(w/'append.bin').open('xb') as out:
        f.seek(delta_start)
        while chunk:=f.read(1024*1024):out.write(chunk);delta_hash.update(chunk)
        out.flush();os.fsync(out.fileno())
    manifest={'status':'prepared','target':old,'delta':new,'cut':cut,'boundary':boundary,'replace_tail':a.replace_tail,'append_bytes':(w/'append.bin').stat().st_size,'append_sha256':delta_hash.hexdigest(),'updated_header_sha256':hashlib.sha256(updated).hexdigest(),'original_tail_sha256':hashlib.sha256(tail).hexdigest(),'original_header_sha256':hashlib.sha256(oldh).hexdigest(),'model_quality_note':'Original historical quality label retained; not recomputed for the extended range.'}
    manifest['structural_header_changes']=[{'offset':offset,'field':name,'before':struct.unpack_from('<i',oldh,offset)[0],'after':struct.unpack_from('<i',updated,offset)[0]} for offset,name in [(216,'bars'),(224,'last_bar'),(476,'test_end')]]
    with (w/'manifest.json').open('x') as f:json.dump(manifest,f,indent=2);f.flush();os.fsync(f.fileno())
    print(json.dumps({'status':'prepared','work':str(w),'append_bytes':manifest['append_bytes'],'replaced_bytes':len(tail)}))
else:
    manifest=json.loads((w/'manifest.json').read_text())
    target=Path(manifest['target']['path'])
    # Refuse mutation while any Windows MT4 process is alive.
    if '/MetaQuotes/Terminal/' in str(target):
        running=subprocess.check_output(['/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoLogo','-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()
        if running!='0':raise RuntimeError('MT4 is running; no mutation allowed')
    lock=target.with_name(target.name+'.delta-lock')
    if a.action=='rollback' and manifest['status']=='verified' and not lock.exists():
        actual=sha256_file(target)
        if actual!=manifest['after_sha256']:raise ValueError('Verified file changed; rollback refused')
        with lock.open('x') as f:f.write(str(w))
    if a.action=='rollback' and (not lock.exists() or lock.read_text()!=str(w)):
        raise ValueError('Rollback requires the matching delta lock')
    if a.action=='apply':
        if manifest['status']!='prepared':raise ValueError('Not prepared; restore or inspect previous operation')
        actual=sha256_file(target)
        if actual!=manifest['target']['sha256']:raise ValueError('Target changed since preparation')
        for name,key in [('append.bin','append_sha256'),('updated-header.bin','updated_header_sha256'),('original-tail.bin','original_tail_sha256'),('original-header.bin','original_header_sha256')]:
            with (w/name).open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
            if actual!=manifest[key]:raise ValueError('Recovery/staging file changed')
        with lock.open('x') as f:f.write(str(w));f.flush();os.fsync(f.fileno())
        manifest['status']='applying'
        with (w/'manifest.next.json').open('w') as f:json.dump(manifest,f,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(w/'manifest.next.json',w/'manifest.json')
        with target.open('r+b') as f,(w/'append.bin').open('rb') as src:
            f.seek(manifest['cut'])
            while chunk:=src.read(1024*1024):f.write(chunk)
            f.truncate();f.flush();os.fsync(f.fileno())
            f.seek(0);f.write((w/'updated-header.bin').read_bytes());f.flush();os.fsync(f.fileno())
        # Prove that the preserved prefix and inserted data match the prepared sources.
        original=hashlib.sha256((w/'original-header.bin').read_bytes())
        appended=hashlib.sha256()
        with target.open('rb') as f:
            f.seek(728);remaining=manifest['cut']-728
            while remaining:
                chunk=f.read(min(1024*1024,remaining))
                if not chunk:raise ValueError('Truncated retained prefix')
                original.update(chunk);remaining-=len(chunk)
            while chunk:=f.read(1024*1024):appended.update(chunk)
        original.update((w/'original-tail.bin').read_bytes())
        if original.hexdigest()!=manifest['target']['sha256'] or appended.hexdigest()!=manifest['append_sha256']:
            raise ValueError('Post-write integrity check failed; rollback required')
        with target.open('rb') as f:
            if hashlib.sha256(f.read(728)).hexdigest()!=manifest['updated_header_sha256']:raise ValueError('Updated header mismatch; rollback required')
        manifest['retained_prefix_verified']=True;manifest['append_verified']=True;manifest['updated_header_verified']=True
        manifest['status']='applied_unverified'
    else:
        if manifest['status'] not in ['applying','applied_unverified','patched_unverified','verified']:
            raise ValueError('No applied operation to restore')
        for name,key in [('original-tail.bin','original_tail_sha256'),('original-header.bin','original_header_sha256')]:
            with (w/name).open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
            if actual!=manifest[key]:raise ValueError('Recovery file changed')
        # Refuse rollback if bytes outside this transaction were altered.
        original=hashlib.sha256((w/'original-header.bin').read_bytes())
        with target.open('rb') as f:
            f.seek(728);remaining=manifest['cut']-728
            while remaining:
                chunk=f.read(min(1024*1024,remaining))
                if not chunk:raise ValueError('Truncated retained prefix; rollback refused')
                original.update(chunk);remaining-=len(chunk)
        original.update((w/'original-tail.bin').read_bytes())
        if original.hexdigest()!=manifest['target']['sha256']:raise ValueError('Retained prefix changed; rollback refused')
        with target.open('r+b') as f:
            f.seek(manifest['cut']);f.write((w/'original-tail.bin').read_bytes());f.truncate(manifest['target']['size'])
            f.seek(0);f.write((w/'original-header.bin').read_bytes());f.flush();os.fsync(f.fileno())
        actual=sha256_file(target)
        if actual!=manifest['target']['sha256']:raise ValueError('Restoration hash mismatch')
        manifest['status']='restored'
        lock.unlink()
    with (w/'manifest.next.json').open('w') as f:json.dump(manifest,f,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(w/'manifest.next.json',w/'manifest.json')
    print(json.dumps({'status':manifest['status'],'target':str(target)}))
