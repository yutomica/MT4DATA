"""Generate M15 repair candidates with one real subsequent day of temporary HST.
Uses native MT4 import; restores all preserved HST and settings in finally.
"""
import argparse,csv,hashlib,json,shutil,struct,subprocess,sys,zipfile,io
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve();stage=w/'temporary-import';stage.mkdir(exist_ok=False)
root=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
scripts=Path(__file__).resolve().parent
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0'
plans=[]
for symbol in ['EURJPY','EURUSD']:
    info=json.loads((w/f'{symbol}-original.json').read_text())
    server=bytes.fromhex(info['header'])[68:196].split(b'\0')[0].decode('ascii')
    if server!='RakutenSecurities-Demo':raise ValueError('Unverified native import server')
    manifest=json.loads((Path('artifacts/mt4-history-update/20261128_csv_preview')/symbol/'manifest.json').read_text())
    source_info=manifest['inputs'][1]
    with Path(source_info['path']).open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==source_info['sha256']
    with zipfile.ZipFile(source_info['path']) as z:
        assert z.testzip() is None
        with z.open(symbol+'_M1.csv') as raw:
            downloaded={r[0]:list(map(float,r[1:])) for r in csv.reader(io.TextIOWrapper(raw,encoding='utf-8-sig')) if r[0].startswith('2026.07.01 ')}
    for period in [1,15]:
        source=Path('artifacts/mt4-history-update/20261128_csv_preview')/symbol/f'{symbol}{period}.csv'
        selected=[]
        with source.open() as f:
            for line in f:
                if line.startswith('2026.07.01,'):selected.append(line)
        assert selected
        if period==1:
            actual={r[0]+' '+r[1]:list(map(float,r[2:])) for r in csv.reader(selected)}
            assert actual==downloaded,'Temporary M1 differs from verified download'
        dest=stage/f'{symbol}{period}.csv';dest.write_text(''.join(selected))
        target=root/'history/default'/dest.with_suffix('.hst').name
        native=root/'history'/server/target.name
        if native.exists():raise FileExistsError('Expected default history fallback; native history already exists')
        with target.open('rb') as f:
            header=f.read(148);f.seek(-60,2);last=struct.unpack('<qddddqiq',f.read(60))
        assert struct.unpack_from('<i',header)[0]==401 and last[0]<1782864000
        before=(target.stat().st_size-148)//60
        plans.append({'symbol':symbol,'period':period,'csv_windows':subprocess.check_output(['wslpath','-w',str(dest)],text=True).strip(),'csv_sha256':hashlib.sha256(dest.read_bytes()).hexdigest(),'before_rows':before,'added_rows':len(selected),'expected_rows':before+len(selected),'hst':str(target),'native_hst':str(native)})
(stage/'plan.json').write_text(json.dumps(plans,indent=2))
saved=json.loads((w/'preserved.json').read_text())
# Include the tester settings touched by native import or probe runs.
for path in [root/'tester/lastparameters.ini',root/'tester/ProbeTesterSymbolSpec.ini']:
    if path.exists():
        dest=stage/path.name;shutil.copy2(path,dest)
        saved.append({'path':str(path),'backup':str(dest),'sha256':hashlib.sha256(dest.read_bytes()).hexdigest()})
(stage/'preserved.json').write_text(json.dumps(saved,indent=2))
gui=None
try:
    args=[ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'open_history.ps1')],text=True).strip(),'-StatePath',subprocess.check_output(['wslpath','-w',str(stage/'gui.json')],text=True).strip()]
    subprocess.run(args,check=True)
    gui=json.loads((stage/'gui.json').read_text(encoding='utf-8-sig'))
    subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'import_history.ps1')],text=True).strip(),'-PlanFile',subprocess.check_output(['wslpath','-w',str(stage/'plan.json')],text=True).strip(),'-Commit'],check=True)
    subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'close_history.ps1')],text=True).strip(),'-ProcessId',str(gui['pid']),'-CloseTerminal'],check=True);gui=None
    checks=[]
    for plan in plans:
        target=Path(plan['native_hst']);backup=w/'preserved'/Path(plan['hst']).relative_to(root)
        with target.open('rb') as new,backup.open('rb') as old:
            new.seek(148);old.seek(148)
            while chunk:=old.read(8*1024*1024):assert new.read(len(chunk))==chunk,'Historical HST changed'
            tail=new.read()
        rows=np.frombuffer(tail,dtype=np.dtype([('time','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('spread','<i4'),('real','<i8')]))
        assert len(rows)==plan['added_rows'],(target,len(rows),plan['added_rows'])
        from datetime import datetime,timezone
        with (stage/f"{plan['symbol']}{plan['period']}.csv").open() as f:
            for actual,expected in zip(rows,csv.reader(f)):
                assert actual['time']==int(datetime.strptime(expected[0]+' '+expected[1],'%Y.%m.%d %H:%M').replace(tzinfo=timezone.utc).timestamp())
                for key,value in zip(['open','high','low','close','volume'],expected[2:]):assert abs(float(actual[key])-float(value))<1e-10
        checks.append({'symbol':plan['symbol'],'period':plan['period'],'historical_body_unchanged':True,'verified_added_rows':len(rows)})
    (stage/'import-verified.json').write_text(json.dumps(checks,indent=2));print('Temporary native import verified',flush=True)
    for symbol in ['EURJPY','EURUSD']:
        subprocess.run([sys.executable,str(scripts/'generate_delta.py'),'--inspection',str(w/f'{symbol}-original.json'),'--latest','2026-06-30 23:54:00','--work',str(w/f'{symbol}-repair-generated')],check=True)
        subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'inspect','--target',str(w/f'{symbol}-repair-generated'/f'{symbol}15_0.fxt'),'--work',str(w/f'{symbol}-repair-inspection')],check=True)
finally:
    if gui is None and (stage/'gui.json').exists():
        # If opening the GUI failed after creating its state, still own its PID.
        state=json.loads((stage/'gui.json').read_text(encoding='utf-8-sig'))
        active=subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command',f'@(Get-Process -Id {state["pid"]} -ErrorAction SilentlyContinue).Count'],text=True).strip()
        if active!='0':gui=state
    if gui:
        subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'close_history.ps1')],text=True).strip(),'-ProcessId',str(gui['pid']),'-CloseTerminal'],check=True)
    assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0','MT4 still active; recovery pending'
    native_archives=[]
    for plan in plans:
        native=Path(plan['native_hst'])
        if native.exists():
            archive=stage/'native-hst'/native.name;archive.parent.mkdir(exist_ok=True)
            if archive.exists():raise FileExistsError(archive)
            native.rename(archive)
            with archive.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
            native_archives.append({'path':str(native),'archive':str(archive),'sha256':digest})
    (stage/'native-archives.json').write_text(json.dumps(native_archives,indent=2))
    restored=[]
    for item in saved:
        target=Path(item['path'])
        with target.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        if digest!=item['sha256']:shutil.copy2(item['backup'],target)
        with target.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==item['sha256']
        restored.append({'path':str(target),'sha256':item['sha256']})
    (stage/'restoration-verified.json').write_text(json.dumps(restored,indent=2));print('Original HST/settings restored and hashes verified',flush=True)
