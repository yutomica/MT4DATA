"""Recheck applied bytes and persist integrity evidence lost by an old finalizer.

Reads FXT files only. Supports an isolated Windows Python for native NTFS I/O.
The original header plus retained body plus saved original tail reconstructs
the original full hash. All appended bytes and the final full hash are checked.
"""
import argparse,hashlib,json,os
from pathlib import Path

def local(path):
    if os.name=='nt' and path.startswith('/mnt/c/'):
        path='C:/'+path[len('/mnt/c/'):]
    return Path(path)

def verify(work):
    m=json.loads((work/'manifest.json').read_text())
    if m['status']!='verified':raise ValueError('Only completed transactions may be audited')
    target=local(m['target']['path']);before=target.stat()
    old_header=(work/'original-header.bin').read_bytes();old_tail=(work/'original-tail.bin').read_bytes()
    updated=(work/'updated-header.bin').read_bytes()
    for data,key in [(old_header,'original_header_sha256'),(old_tail,'original_tail_sha256'),(updated,'updated_header_sha256')]:
        if hashlib.sha256(data).hexdigest()!=m[key]:raise ValueError('Recovery material changed')
    original=hashlib.sha256(old_header);appended=hashlib.sha256();current=hashlib.sha256()
    with target.open('rb') as stream:
        header=stream.read(728);current.update(header)
        allowed={offset+i for offset in (252,272,276,280) for i in range(4)}
        if any(a!=b and i not in allowed for i,(a,b) in enumerate(zip(header,updated))):raise ValueError('Unexpected structural header mutation')
        remaining=m['cut']-728
        while remaining:
            chunk=stream.read(min(8*1024*1024,remaining))
            if not chunk:raise ValueError('Truncated original prefix')
            original.update(chunk);current.update(chunk);remaining-=len(chunk)
        while chunk:=stream.read(8*1024*1024):appended.update(chunk);current.update(chunk)
    original.update(old_tail)
    if original.hexdigest()!=m['target']['sha256']:raise ValueError('Original prefix differs')
    if appended.hexdigest()!=m['append_sha256']:raise ValueError('Appended bytes differ')
    if current.hexdigest()!=m['after_sha256']:raise ValueError('Final full hash differs')
    after=target.stat()
    if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Target changed during audit')
    if before.st_size!=m['cut']+m['append_bytes']:raise ValueError('Unexpected size')
    evidence={'original_reconstructed_sha256':original.hexdigest(),'append_sha256':appended.hexdigest(),'after_sha256':current.hexdigest(),'target_read_only_audit':True}
    (work/'integrity-recheck.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    m.update(retained_prefix_verified=True,append_verified=True,updated_header_verified=True,integrity_rechecked=True)
    temporary=work/'manifest.rechecked.json';temporary.write_text(json.dumps(m,indent=2),encoding='utf-8');os.replace(temporary,work/'manifest.json')
    print(target.name,'integrity rechecked',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--transactions',type=Path,required=True);a=p.parse_args()
    for work in sorted(a.transactions.iterdir()):
        if (work/'manifest.json').is_file():verify(work)
