"""Preserve offline terminal inputs and generate short native FXTs for tail diagnosis.
Does not repair production FXT data. generate_delta restores each original file.
"""
import argparse, hashlib, json, os, shutil, struct, subprocess, sys
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--work',type=Path,required=True)
a=p.parse_args()
w=a.work.resolve();w.mkdir(parents=True,exist_ok=False)
root=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0'
assert shutil.disk_usage(root).free>10_000_000_000
saved=[]
paths=list((root/'history').glob('*/*.hst'))+list((root/'config').glob('*'))+[root/'tester/test_params.txt']
for path in paths:
    if not path.is_file():continue
    rel=path.relative_to(root);backup=w/'preserved'/rel;backup.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(path,backup)
    with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    with backup.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==digest
    saved.append({'path':str(path),'backup':str(backup),'sha256':digest})
(w/'preserved.json').write_text(json.dumps(saved,indent=2))
metadata=[]
for symbol in ['EURJPY','EURUSD']:
    target=root/'tester/history'/f'{symbol}15_0.fxt'
    with target.open('rb') as f:
        header=f.read(728);f.seek(-56,2);tail=f.read(56)
    period,model,bars,first,last=struct.unpack_from('<5i',header,208)
    with target.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    info={'path':str(target),'size':target.stat().st_size,'sha256':digest,'header':header.hex(),'symbol':symbol,'period':period,'bars':bars,'first':first,'last':last,'last_time':struct.unpack_from('<I',tail,48)[0],'purpose':'diagnosis of corrupt final modeled times, NOT a valid inspection'}
    ip=w/f'{symbol}-original.json';ip.write_text(json.dumps(info,indent=2));metadata.append(str(ip))
    print(symbol,'original fingerprint saved',flush=True)
(w/'originals.json').write_text(json.dumps(metadata,indent=2))
try:
    for ip in metadata:
        symbol=json.loads(Path(ip).read_text())['symbol']
        subprocess.run([sys.executable,str(Path(__file__).with_name('generate_delta.py')),'--inspection',ip,'--latest','2026-06-30 23:54:00','--work',str(w/f'{symbol}-generated')],check=True)
finally:
    assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0','Terminal still active; do not restore inputs'
    verified=[]
    for item in saved:
        path=Path(item['path'])
        with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        changed=digest!=item['sha256']
        if changed:shutil.copy2(item['backup'],path)
        with path.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==item['sha256']
        verified.append({'path':str(path),'restored':changed,'sha256':item['sha256']})
    (w/'inputs-restored.json').write_text(json.dumps(verified,indent=2))
