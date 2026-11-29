"""Generate only an overlapping tail FXT using the existing offline MT4 tester.
The original FXT is moved aside on the same volume and restored in finally.
"""
import argparse,hashlib,json,os,subprocess,uuid,shutil
from datetime import datetime,timedelta,timezone
from pathlib import Path
from file_hash import sha256_file
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--inspection',type=Path,required=True)
p.add_argument('--latest',required=True)
p.add_argument('--from-date',help='Explicit short diagnostic generation start (YYYY-MM-DD)')
p.add_argument('--end-date-exclusive',help='Native context boundary (YYYY-MM-DD); output must still be checked against latest')
p.add_argument('--verify-repeat',action='store_true',help='Independently regenerate and require identical native FXT bytes')
p.add_argument('--work',type=Path,required=True)
p.add_argument('--exec-root',type=Path,default=Path('/mnt/c/Users/yutom/Projects/MQL4_exec'))
a=p.parse_args()
info=json.loads(a.inspection.read_text());target=Path(info['path'])
root=target.parents[2]
if root!=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE'):raise ValueError('Wrong terminal directory')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('MT4 already running')
digest=sha256_file(target)
if digest!=info['sha256']:raise ValueError('Original FXT changed')
if not (root/'MQL4/Experts/ProbeTesterSymbolSpec.ex4').is_file():raise FileNotFoundError('ProbeTesterSymbolSpec.ex4')
w=a.work.resolve();w.mkdir(parents=True,exist_ok=False)
latest=datetime.fromisoformat(a.latest)
begin=datetime.fromtimestamp(info['last'],timezone.utc).replace(tzinfo=None)-timedelta(minutes=info['period']*300)
if a.from_date:
    begin=datetime.strptime(a.from_date,'%Y-%m-%d')
    if begin>=latest or begin<datetime.fromtimestamp(info['first'],timezone.utc).replace(tzinfo=None):raise ValueError('Diagnostic generation range outside available history')
end=latest.replace(hour=0,minute=0,second=0)+timedelta(days=1)
if a.end_date_exclusive:
    end=datetime.strptime(a.end_date_exclusive,'%Y-%m-%d')
    if end<=latest:raise ValueError('Exclusive end must follow latest input minute')
period='H1' if info['period']==60 else 'M'+str(info['period'])
report=w/'generation.html'
# MT4 TestReport is relative to its data directory, not an arbitrary absolute path.
reportname='history_delta_'+uuid.uuid4().hex+'.html'
rawreport=root/'tester/tmpdir'/reportname
rawreport.parent.mkdir(exist_ok=True)
reportwin='tester\\tmpdir\\'+reportname
config=w/'generate.ini'
config.write_text(f"TestExpert=ProbeTesterSymbolSpec\nTestSymbol={info['symbol']}\nTestPeriod={period}\nTestModel=0\nTestRecalculate=true\nTestOptimization=false\nTestDateEnable=true\nTestFromDate={begin:%Y.%m.%d}\nTestToDate={end:%Y.%m.%d}\nTestReport={reportwin}\nTestReplaceReport=false\nTestShutdownTerminal=true\n")
configwin=subprocess.check_output(['wslpath','-w',str(config)],text=True).strip()
launcher=subprocess.check_output(['wslpath','-w',str(a.exec_root/'utils/Start-Mt4Background.ps1')],text=True).strip()
original=target.with_name(target.name+'.history-update-original')
lock=target.with_name(target.name+'.generation-lock')
if original.exists() or lock.exists():raise FileExistsError('Unresolved prior generation')
with lock.open('x') as f:f.write(str(w));f.flush();os.fsync(f.fileno())
(w/'original.json').write_text(json.dumps(info,indent=2))
targetwin=subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()
subprocess.run(['/mnt/c/Windows/System32/attrib.exe','-R',targetwin],check=True)
os.rename(target,original)
try:
    results=[]
    for repeat in range(2 if a.verify_repeat else 1):
        if repeat:
            reportname='history_delta_'+uuid.uuid4().hex+'.html'
            rawreport=root/'tester/tmpdir'/reportname
            config.write_text(config.read_text().replace(reportwin,'tester\\tmpdir\\'+reportname))
            report=w/'generation-repeat.html'
        date=subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','Get-Date -Format yyyyMMdd'],text=True).strip()
        log=root/'tester/logs'/f'{date}.log';offset=log.stat().st_size if log.exists() else 0
        subprocess.run([ps,'-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',launcher,'-TerminalPath',r'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe','-ConfigPath',configwin],check=True)
        if log.exists():
            with log.open('rb') as f:marker=f.read(2);f.seek(offset);raw=f.read()
            (w/f'generation-{repeat}.log').write_text(raw.decode('utf-16-le' if marker==b'\xff\xfe' else 'cp1252',errors='replace'))
        if rawreport.is_file():shutil.copy2(rawreport,report)
        if not target.is_file() or target.stat().st_size<=728:raise ValueError('No generated FXT')
        if not report.is_file() or report.stat().st_size==0:raise ValueError('No generation report')
        saved=w/(target.name if repeat==0 else 'independent-repeat.fxt')
        os.rename(target,saved)
        generated_hash=sha256_file(saved)
        results.append({'path':str(saved),'size':saved.stat().st_size,'sha256':generated_hash})
    (w/'generation.json').write_text(json.dumps({'results':results,'independent_repeat':a.verify_repeat},indent=2))
    if len(results)==2 and results[0]['sha256']!=results[1]['sha256']:raise ValueError('Independent native generation differs')
finally:
    running=subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()
    if running!='0':raise RuntimeError('MT4 still running; stop it before recovering original FXT at '+str(original))
    if target.exists():os.rename(target,w/'failed-generated.fxt')
    os.rename(original,target)
    subprocess.run(['/mnt/c/Windows/System32/attrib.exe','+R',targetwin],check=True)
    digest=sha256_file(target)
    if digest!=info['sha256']:raise ValueError('Original FXT restoration failed')
    (w/'original-restored.json').write_text(json.dumps({'path':str(target),'sha256':digest,'size':target.stat().st_size,'readonly_restored':True},indent=2))
    lock.unlink()
print(json.dumps({'status':'generated','delta':str(w/target.name),'original_restored':True}))
