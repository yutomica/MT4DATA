"""Download FXTF chart ZIPs through an already authenticated local Edge (WSL)."""
import argparse
import hashlib
import json
import subprocess
import time
import zipfile
from pathlib import Path
from datetime import datetime, timezone

parser = argparse.ArgumentParser()
parser.add_argument('--target-id', required=True)
parser.add_argument('--out-dir', type=Path, required=True)
parser.add_argument('--port', type=int, default=19324)
parser.add_argument('--symbols', nargs='+', choices=['USDJPY','EURJPY','EURUSD'], default=['USDJPY','EURJPY','EURUSD'])
args = parser.parse_args()
root = args.out_dir.resolve()
root.mkdir(parents=True, exist_ok=False)
bridge = Path(__file__).resolve().parent/'windows'/'edge_cdp.ps1'
ps = '/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
bridge_win = subprocess.check_output(['wslpath', '-w', str(bridge)], text=True).strip()
root_win = subprocess.check_output(['wslpath', '-w', str(root)], text=True).strip()
request = root / 'request.json'
request_win = subprocess.check_output(['wslpath', '-w', str(request)], text=True).strip()
command = [ps, '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', bridge_win, '-Action', 'command', '-Port', str(args.port), '-TargetId', args.target_id, '-RequestFile', request_win]
manifest = {'status':'in_progress', 'source':'https://my.fxtrade.co.jp/portal/link/currency', 'started':datetime.now(timezone.utc).isoformat(), 'files':[]}
(root/'manifest.json').write_text(json.dumps(manifest, indent=2))
for step in ['verify', *args.symbols]:
    if step == 'verify':
        expression = "JSON.stringify({path:location.pathname,counts:['USDJPY','EURJPY','EURUSD'].map(s=>Array.from(document.querySelectorAll('a')).filter(a=>a.textContent.trim()===s).length)})"
        payload = {'method':'Runtime.evaluate','params':{'expression':expression,'returnByValue':True}}
    else:
        before = {p.name for p in root.iterdir()}
        payload = {'method':'FXTF.download','params':{'symbol':step,'downloadPath':root_win}}
        print(step+': downloading', flush=True)
    request.write_text(json.dumps(payload))
    result = json.loads(subprocess.check_output(command, text=True, encoding='utf-8'))
    if result.get('exceptionDetails'):
        raise RuntimeError('FXTF page operation failed; inspect the page, no automatic retry')
    if step == 'verify':
        state = json.loads(result['result']['value'])
        if state != {'path':'/portal/link/currency','counts':[1,1,1]}:
            raise RuntimeError('Login or chart-page navigation required')
    if step == 'verify':
        continue
    print(step+': downloading', flush=True)
    deadline = time.monotonic()+900
    last_progress = 0
    while time.monotonic() < deadline:
        files = [p for p in root.iterdir() if p.name not in before]
        pending = [p for p in files if p.suffix in ('.crdownload','.tmp')]
        completed = [p for p in files if p.suffix.lower() in ('.zip','.csv')]
        if len(completed)==1 and not pending and completed[0].stat().st_size >= result['bytes'] > 0:
            path = completed[0]
            size = path.stat().st_size
            time.sleep(2)
            if path.stat().st_size == size and (path.suffix.lower() != '.zip' or zipfile.is_zipfile(path)):
                break
        if time.monotonic()-last_progress>30:
            print(step+': waiting for browser download', flush=True)
            last_progress=time.monotonic()
        time.sleep(1)
    else:
        raise TimeoutError(step+': download not completed; no automatic retry')
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as archive:
            if archive.testzip() is not None:
                raise ValueError('ZIP CRC failure')
            members=archive.namelist()
            if not members or not any(n.lower().endswith('.csv') for n in members):
                raise ValueError('ZIP contains no CSV')
            for member in members:
                if Path(member).is_absolute() or '..' in Path(member.replace('\\','/')).parts or ':' in member:
                    raise ValueError('Unsafe ZIP member')
    else:
        with path.open('rb') as source:
            sample=source.read(1024).lower()
        if b'<html' in sample or b'<!doctype' in sample:
            raise ValueError('HTML received instead of CSV')
    with path.open('rb') as source:
        digest=hashlib.file_digest(source,'sha256').hexdigest()
    manifest['files'].append({'symbol':step,'name':path.name,'bytes':path.stat().st_size,'sha256':digest,'downloaded':datetime.now(timezone.utc).isoformat()})
    (root/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(step+': downloaded and verified',flush=True)
manifest['status']='complete'
(root/'manifest.json').write_text(json.dumps(manifest,indent=2))
print(json.dumps(manifest),flush=True)
