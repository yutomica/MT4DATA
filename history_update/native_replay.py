"""Create isolated native tail references; restore all real HST/settings in finally.

Replay CSVs translate observed prices back by whole weeks and append actual,
unshifted historical context. Trimming excludes that context. No replay HST is
retained in the terminal. Production FXTs are protected by generate_delta.
"""
import argparse,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--symbol',choices=['USDJPY','EURJPY','EURUSD'],required=True)
p.add_argument('--periods',nargs='+',type=int,choices=[15,30,60],default=[15,30,60])
p.add_argument('--csv-root',type=Path,required=True)
p.add_argument('--inspection-dir',type=Path,required=True)
p.add_argument('--shift-days',type=int,default=7)
p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve();w.mkdir(parents=True,exist_ok=False)
scripts=Path(__file__).resolve().parent
root=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('Another MT4 is running')
subprocess.run([sys.executable,str(scripts/'update_csv.py'),'--replay-source',str(a.csv_root/a.symbol/f'{a.symbol}1.csv'),'--symbol',a.symbol,'--shift-days',str(a.shift_days),'--out-dir',str(w/'csv')],check=True)
mapping=json.loads((w/'csv/replay.json').read_text());saved=[];moved=[];gui=None
rootwin=subprocess.check_output(['wslpath','-w',str(root)],text=True).strip()
attrs_command=f"$r='{rootwin}'; @(Get-ChildItem -LiteralPath ($r+'\\history') -Filter '*.hst' -Recurse; Get-ChildItem -LiteralPath ($r+'\\config') -File; Get-ChildItem -LiteralPath ($r+'\\tester') -File | Where-Object Name -in @('test_params.txt','lastparameters.ini','ProbeTesterSymbolSpec.ini')) | ForEach-Object {{[pscustomobject]@{{path=$_.FullName;attributes=[int]$_.Attributes}}}} | ConvertTo-Json"
(w/'attributes.json').write_text(subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command',attrs_command],text=True))
paths=list((root/'history').glob('*/*.hst'))+list((root/'config').glob('*'))+[root/'tester/test_params.txt',root/'tester/lastparameters.ini',root/'tester/ProbeTesterSymbolSpec.ini']
if shutil.disk_usage(root).free<sum(f.stat().st_size for f in paths if f.is_file())*1.2+2_000_000_000:raise ValueError('Insufficient replay preservation capacity')
for f in paths:
    if not f.is_file():continue
    rel=f.relative_to(root);dest=w/'preserved'/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,dest)
    with f.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    with dest.open('rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=digest:raise ValueError('Replay preservation mismatch')
    saved.append({'path':str(f),'backup':str(dest),'sha256':digest})
(w/'preserved.json').write_text(json.dumps(saved,indent=2))
plan=[]
for period in sorted({1,*a.periods}):
    f=w/'csv'/f'{a.symbol}{period}.csv'
    plan.append({'symbol':a.symbol,'period':period,'csv_windows':subprocess.check_output(['wslpath','-w',str(f)],text=True).strip(),'csv_sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'before_rows':0,'added_rows':mapping['counts'][str(period)],'expected_rows':mapping['counts'][str(period)]})
(w/'plan.json').write_text(json.dumps(plan,indent=2))
try:
    for f in (root/'history').glob(f'*/{a.symbol}*.hst'):
        dest=w/'retired'/f.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True)
        moved.append({'path':str(f),'retired':str(dest)})
        (w/'retired.json').write_text(json.dumps(moved,indent=2));os.rename(f,dest)
    subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'open_history.ps1')],text=True).strip(),'-StatePath',subprocess.check_output(['wslpath','-w',str(w/'gui.json')],text=True).strip()],check=True)
    gui=json.loads((w/'gui.json').read_text(encoding='utf-8-sig'))
    subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'import_history.ps1')],text=True).strip(),'-PlanFile',subprocess.check_output(['wslpath','-w',str(w/'plan.json')],text=True).strip(),'-Commit'],check=True)
    subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'close_history.ps1')],text=True).strip(),'-ProcessId',str(gui['pid']),'-CloseTerminal'],check=True);gui=None
    # Compare native HST to the exact temporary CSV before generating anything.
    import numpy as np,csv
    from datetime import datetime,timezone
    dtype=np.dtype([('time','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('spread','<i4'),('real','<i8')])
    for item in plan:
        target=root/'history/RakutenSecurities-Demo'/f"{a.symbol}{item['period']}.hst"
        actual=np.fromfile(target,dtype=dtype,offset=148)
        with (w/'csv'/target.with_suffix('.csv').name).open() as stream:expected=list(csv.reader(stream))
        if len(actual)!=len(expected):raise ValueError('Native replay row count mismatch')
        for row,want in zip(actual,expected):
            if row['time']!=int(datetime.strptime(want[0]+' '+want[1],'%Y.%m.%d %H:%M').replace(tzinfo=timezone.utc).timestamp()):raise ValueError('Native replay timestamp mismatch')
            for key,val in zip(['open','high','low','close','volume'],want[2:]):
                if row[key]!=float(val):raise ValueError('Native replay OHLCV mismatch')
    (w/'native-import-verified.json').write_text(json.dumps({'status':'verified','plans':plan},indent=2))
    for period in a.periods:
        name=f'{a.symbol}{period}_0'
        subprocess.run([sys.executable,str(scripts/'generate_delta.py'),'--inspection',str(a.inspection_dir/name/'inspection.json'),'--from-date',mapping['replay_start'][:10],'--latest',mapping['context_last'],'--verify-repeat','--work',str(w/name)],check=True)
        subprocess.run([sys.executable,str(scripts/'trim_native_replay.py'),'--input',str(w/name/(name+'.fxt')),'--latest',mapping['replay_latest'],'--work',str(w/name/'trimmed')],check=True)
finally:
    if gui is None and (w/'gui.json').exists():
        state=json.loads((w/'gui.json').read_text(encoding='utf-8-sig'))
        if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command',f"@(Get-Process terminal -ErrorAction SilentlyContinue | Where-Object Id -eq {int(state['pid'])}).Count"],text=True).strip()!='0':gui=state
    if gui:
        subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'close_history.ps1')],text=True).strip(),'-ProcessId',str(gui['pid']),'-CloseTerminal'],check=True)
    if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('MT4 active: replay restoration pending')
    original_paths={r['path'] for r in saved}
    moved_paths={r['path'] for r in moved}
    for f in (root/'history').glob('*/*.hst'):
        if str(f) not in original_paths or str(f) in moved_paths:
            dest=w/'native-hst'/f.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);os.rename(f,dest)
    for item in moved:
        retired=Path(item['retired'])
        if retired.exists():os.rename(retired,item['path'])
    for item in saved:
        f=Path(item['path'])
        if not f.exists():shutil.copy2(item['backup'],f)
        with f.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
        if digest!=item['sha256']:shutil.copy2(item['backup'],f)
        with f.open('rb') as stream:
            if hashlib.file_digest(stream,'sha256').hexdigest()!=item['sha256']:raise ValueError('Replay restoration hash mismatch')
    attrswin=subprocess.check_output(['wslpath','-w',str(w/'attributes.json')],text=True).strip()
    subprocess.run([ps,'-NoProfile','-NonInteractive','-Command',f"$ErrorActionPreference='Stop'; $entries=Get-Content -LiteralPath '{attrswin}' -Raw | ConvertFrom-Json; foreach($e in $entries) {{[IO.File]::SetAttributes($e.path,[IO.FileAttributes]$e.attributes); if([int][IO.File]::GetAttributes($e.path) -ne $e.attributes) {{throw 'Attribute restoration failed'}}}}"],check=True)
    (w/'restored.json').write_text(json.dumps({'status':'restored','files':len(saved)},indent=2))
(w/'complete.json').write_text(json.dumps({'status':'native_references_generated','symbol':a.symbol,'periods':a.periods,'shift_days':a.shift_days},indent=2))
