"""Read-only validation of all nine update targets, before terminal mutation."""
import argparse,json,subprocess,sys
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve();w.mkdir(parents=True,exist_ok=False)
root=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0'
rows=[]
for s in ['USDJPY','EURJPY','EURUSD']:
 for t in [60,30,15]:
    f=root/'tester/history'/f'{s}{t}_0.fxt'
    for suffix in ['.generation-lock','.delta-lock','.repair-lock','.history-update-original']:assert not f.with_name(f.name+suffix).exists()
    before=f.stat()
    result=subprocess.run([sys.executable,str(Path(__file__).with_name('fxt_delta.py')),'inspect','--target',str(f),'--work',str(w/f.stem)],capture_output=True,text=True)
    (w/f'{f.stem}.log').write_text(result.stdout+result.stderr)
    if result.returncode:raise RuntimeError(f'Original FXT failed: {f}; see saved log')
    assert (f.stat().st_size,f.stat().st_mtime_ns)==(before.st_size,before.st_mtime_ns)
    item=json.loads((w/f.stem/'inspection.json').read_text());item['mtime_ns']=before.st_mtime_ns
    (w/f.stem/'inspection.json').write_text(json.dumps(item,indent=2))
    rows.append({k:v for k,v in item.items() if k!='header'});print(s,t,'full inspection passed',flush=True)
assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0'
(w/'all.json').write_text(json.dumps(rows,indent=2))
