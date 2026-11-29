"""Validate native History Center output and generate bounded repair candidates.
For the recorded repair run: MT4 saved imported files under its active demo server.
The original default HST files are never altered. New HST files are archived after use.
"""
import argparse,csv,hashlib,json,os,shutil,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
import numpy as np

p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True)
a=p.parse_args();w=a.work.resolve();stage=w/'temporary-import'
root=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe';scripts=Path(__file__).resolve().parent
assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0'
saved=json.loads((stage/'preserved.json').read_text());plans=json.loads((stage/'plan.json').read_text());newfiles=[];checks=[]
for plan in plans:
    target=root/'history/RakutenSecurities-Demo'/Path(plan['hst']).name
    assert str(target) not in {r['path'] for r in saved},'Expected a newly created native HST'
    original=w/'preserved/history/default'/target.name
    with target.open('rb') as new,original.open('rb') as old:
        new.seek(148);old.seek(148)
        while chunk:=old.read(8*1024*1024):assert new.read(len(chunk))==chunk,'Native import changed historical HST data'
        tail=new.read()
    rows=np.frombuffer(tail,dtype=np.dtype([('time','<i8'),('open','<f8'),('high','<f8'),('low','<f8'),('close','<f8'),('volume','<i8'),('spread','<i4'),('real','<i8')]))
    assert len(rows)==plan['added_rows'],(target,len(rows),plan['added_rows'])
    with (stage/f"{plan['symbol']}{plan['period']}.csv").open() as f:
        for actual,expected in zip(rows,csv.reader(f)):
            assert actual['time']==int(datetime.strptime(expected[0]+' '+expected[1],'%Y.%m.%d %H:%M').replace(tzinfo=timezone.utc).timestamp())
            for key,value in zip(['open','high','low','close','volume'],expected[2:]):assert abs(float(actual[key])-float(value))<1e-10
    with target.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    newfiles.append({'path':str(target),'sha256':digest,'archive':str(stage/'native-hst'/target.name)})
    checks.append({'path':str(target),'historical_body_unchanged':True,'verified_added_rows':len(rows)})
(stage/'native-import-verified.json').write_text(json.dumps(checks,indent=2));(stage/'native-files.json').write_text(json.dumps(newfiles,indent=2))
print('All 4 native HST files verified against preserved historical bytes and downloaded additions',flush=True)
try:
    for symbol in ['EURJPY','EURUSD']:
        subprocess.run([sys.executable,str(scripts/'generate_delta.py'),'--inspection',str(w/f'{symbol}-original.json'),'--latest','2026-06-30 23:54:00','--work',str(w/f'{symbol}-repair-generated')],check=True)
        subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'inspect','--target',str(w/f'{symbol}-repair-generated'/f'{symbol}15_0.fxt'),'--work',str(w/f'{symbol}-repair-inspection')],check=True)
finally:
    assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0','MT4 active; restoration pending'
    for item in newfiles:
        path=Path(item['path']);archive=Path(item['archive']);archive.parent.mkdir(exist_ok=True)
        assert not archive.exists()
        os.rename(path,archive)
        with archive.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==item['sha256']
    restored=[]
    for item in saved:
        target=Path(item['path'])
        with target.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        if digest!=item['sha256']:shutil.copy2(item['backup'],target)
        with target.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==item['sha256']
        restored.append({'path':str(target),'sha256':item['sha256']})
    (stage/'complete-restoration.json').write_text(json.dumps({'restored_existing':restored,'archived_native_files':newfiles},indent=2))
    print('Existing inputs restored; newly imported HST files archived off-terminal',flush=True)
