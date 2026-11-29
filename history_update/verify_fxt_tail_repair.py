"""Apply prepared corrupt-final-bar repairs, inspect and probe; rollback on failure."""
import argparse,csv,hashlib,json,os,re,shutil,subprocess,sys,uuid
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True)
p.add_argument('--verification-name',default='verification')
p.add_argument('--reuse-inspections-from',type=Path)
a=p.parse_args();w=a.work.resolve();scripts=Path(__file__).resolve().parent
root=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
launcher=Path('/mnt/c/Users/yutom/Projects/MQL4_exec/utils/Start-Mt4Background.ps1')
specpath=Path('/mnt/c/Users/yutom/Projects/EABuilder/agent_reports/str18_optimization_20261116/input/m15_reference_h1_spec.csv')
assert subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()=='0'
with specpath.open() as f:specs={r['symbol']:r for r in csv.DictReader(f)}
if Path(a.verification_name).name!=a.verification_name:raise ValueError('Verification name must be a directory basename')
verify=w/a.verification_name;verify.mkdir(exist_ok=False)
saved=json.loads((w/'temporary-import/preserved.json').read_text())
applied=[];success=False;results=[]
try:
    for symbol in ['EURJPY','EURUSD']:
        tx=w/f'{symbol}-repair';m=json.loads((tx/'manifest.json').read_text());target=Path(m['target'])
        if m['status'] not in ['prepared','restored']:raise ValueError('Repair was not prepared or exactly restored')
        (verify/f'{symbol}-before.json').write_text(json.dumps(m,indent=2))
        applied.append(tx)
        subprocess.run([sys.executable,str(scripts/'repair_fxt_tail.py'),'apply','--work',str(tx)],check=True)
        prior=a.reuse_inspections_from/f'{symbol}-inspection/inspection.json' if a.reuse_inspections_from else None
        if prior and prior.is_file() and json.loads(prior.read_text())['sha256']==m['expected_sha256']:
            # apply has just proven full byte identity to this already inspected file.
            destination=verify/f'{symbol}-inspection';destination.mkdir()
            shutil.copy2(prior,destination/'inspection.json')
            (destination/'reused-from.json').write_text(json.dumps({'source':str(prior.resolve()),'reason':'Fresh apply full hash equals previously inspected full hash'},indent=2))
        else:
            subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'inspect','--target',str(target),'--work',str(verify/f'{symbol}-inspection')],check=True)
        inspected=json.loads((verify/f'{symbol}-inspection/inspection.json').read_text())
        if inspected['sha256']!=m['expected_sha256']:raise ValueError('Full inspection hash differs from prepared candidate')
        spec=specs[symbol];probes=[]
        for label,start,end in [('old','2021.01.04','2021.01.05'),('tail','2026.06.30','2026.07.01')]:
            name=f'repair_{symbol}_{label}_{uuid.uuid4().hex}.html'
            raw=root/'tester/tmpdir'/name;raw.parent.mkdir(exist_ok=True)
            cfg=verify/f'{symbol}-{label}.ini'
            cfg.write_text(f'TestExpert=ProbeTesterSymbolSpec\nTestSymbol={symbol}\nTestPeriod=M15\nTestModel=0\nTestRecalculate=false\nTestOptimization=false\nTestDateEnable=true\nTestFromDate={start}\nTestToDate={end}\nTestReport=tester\\tmpdir\\{name}\nTestReplaceReport=false\nTestShutdownTerminal=true\n')
            day=subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','Get-Date -Format yyyyMMdd'],text=True).strip()
            log=root/'tester/logs'/f'{day}.log';offset=log.stat().st_size if log.exists() else 0
            subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',subprocess.check_output(['wslpath','-w',str(launcher)],text=True).strip(),'-TerminalPath',r'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe','-ConfigPath',subprocess.check_output(['wslpath','-w',str(cfg)],text=True).strip()],check=True)
            if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('Probe terminal did not stop')
            if not raw.is_file() or not raw.stat().st_size:raise ValueError('Probe report missing')
            shutil.copy2(raw,verify/f'{symbol}-{label}.html')
            with log.open('rb') as f:marker=f.read(2);f.seek(offset);data=f.read()
            text=data.decode('utf-16-le' if marker==b'\xff\xfe' else 'cp932')
            (verify/f'{symbol}-{label}.log').write_text(text)
            lines=[line for line in text.splitlines() if '[ProbeTesterSymbolSpec]' in line and f'symbol={symbol}' in line]
            checks=[f"spreadPoints={float(spec['spread_points']):.2f}",f"minLot={float(spec['min_lot']):.8f}",f"maxLot={float(spec['max_lot']):.8f}",f"lotStep={float(spec['lot_step']):.8f}",f"digits={int(spec['digits'])}",f"point={float(spec['point']):.8f}",f"lotSize={float(spec['lot_size']):.2f}"]
            if not lines or not all(all(c in line for c in checks) for line in lines):raise ValueError('Runtime specification mismatch')
            counts=re.findall(r'(\d+) tick events',text)
            if not counts or int(counts[-1])<=0:raise ValueError('No modeled events processed')
            if re.search(r'unmatched data|cannot open|critical error',text,re.I):raise ValueError('Tester error')
            generator_lines=[line for line in text.splitlines() if 'TestGenerator:' in line]
            if not any('is read-only' in line for line in generator_lines):raise ValueError('Protected existing FXT use not confirmed')
            if any('is read-only' not in line and f'TestGenerator: symbol {symbol} period 15 model 0 from ' not in line for line in generator_lines):raise ValueError('Unexpected tester generation message')
            probes.append({'period':label,'from':start,'to_exclusive':end,'ticks':int(counts[-1]),'spec_lines':lines})
        digest=hashlib.sha256()
        with target.open('rb') as f:
            while chunk:=f.read(8*1024*1024):digest.update(chunk)
        if digest.hexdigest()!=m['expected_sha256']:raise ValueError('FXT changed during probes')
        attrs=subprocess.check_output(['/mnt/c/Windows/System32/attrib.exe',subprocess.check_output(['wslpath','-w',str(target)],text=True).strip()],text=True)
        if 'R' not in attrs[:20]:raise ValueError('Read-only protection lost')
        results.append({'symbol':symbol,'status':'verified','sha256':digest.hexdigest(),'last_time':inspected['last_time'],'probes':probes,'readonly':True})
        (verify/'results.json').write_text(json.dumps(results,indent=2));print(symbol,'full structure and both runtime probes verified',flush=True)
    success=True
finally:
    if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('MT4 active: recovery pending')
    if not success:
        for tx in reversed(applied):
            state=json.loads((tx/'manifest.json').read_text())['status']
            if state in ['applying','applied','verified']:subprocess.run([sys.executable,str(scripts/'repair_fxt_tail.py'),'rollback','--work',str(tx)],check=True)
    restored=[]
    for item in saved:
        target=Path(item['path'])
        with target.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        if digest!=item['sha256']:shutil.copy2(item['backup'],target)
        with target.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==item['sha256']
        restored.append(item['path'])
    (verify/'input-restoration.json').write_text(json.dumps(restored,indent=2))
if success:
    for tx in applied:
        m=json.loads((tx/'manifest.json').read_text());m['status']='verified'
        with (tx/'manifest.json').open('w') as f:json.dump(m,f,indent=2);f.flush();os.fsync(f.fileno())
        target=Path(m['target']);target.with_name(target.name+'.repair-lock').unlink()
    (verify/'complete.json').write_text(json.dumps({'status':'complete','results':results,'input_restoration_verified':True},indent=2))
