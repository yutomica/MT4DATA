"""Apply a validated overlapping FXT delta, patch Rakuten specs, then probe in MT4.
Input delta must already have been generated from the prepared CSV/HST by MT4.
"""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
import shutil
import uuid
import re
from datetime import datetime
from pathlib import Path
from file_hash import sha256_file
from native_patcher import patch_command

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--target',type=Path,required=True)
p.add_argument('--delta',type=Path,required=True)
p.add_argument('--spec-csv',type=Path,required=True)
p.add_argument('--work',type=Path,required=True)
p.add_argument('--replace-tail',action='store_true')
p.add_argument('--exec-root',type=Path,default=Path('/mnt/c/Users/yutom/Projects/MQL4_exec'))
p.add_argument('--terminal',default=r'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe')
a=p.parse_args()
root=a.target.resolve().parents[2]
expected=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
if root!=expected or a.target.parent.name!='history' or a.target.parent.parent.name!='tester':raise ValueError('Wrong terminal data directory')
if a.terminal!=r'C:\Program Files (x86)\Rakuten MetaTrader 4 BackTest\terminal.exe':raise ValueError('Wrong terminal executable')
if not (root/'MQL4/Experts/ProbeTesterSymbolSpec.ex4').is_file():raise FileNotFoundError('ProbeTesterSymbolSpec.ex4')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
active=subprocess.check_output([ps,'-NoLogo','-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()
if active!='0':raise RuntimeError('MT4 is running')
engine=Path(__file__).with_name('fxt_delta.py')
cmd=[sys.executable,str(engine),'prepare','--target',str(a.target),'--delta',str(a.delta),'--work',str(a.work)]
if a.replace_tail:cmd.append('--replace-tail')
if not a.work.exists():subprocess.run(cmd,check=True)
else:
    prepared=json.loads((a.work/'manifest.json').read_text())
    if prepared['status']!='prepared' or Path(prepared['target']['path'])!=a.target.resolve() or Path(prepared['delta']['path'])!=a.delta.resolve():raise ValueError('Prepared work does not match inputs')
w=a.work.resolve();manifest=json.loads((w/'manifest.json').read_text());info=manifest['target']
symbol=info['symbol'];period=info['period']
with a.spec_csv.open(encoding='utf-8-sig',newline='') as f:
    specs=[r for r in csv.DictReader(f) if r['symbol']==symbol]
if len(specs)!=1:raise ValueError('Ambiguous symbol specification')
spec=specs[0]
target_win=subprocess.check_output(['wslpath','-w',str(a.target.resolve())],text=True).strip()
attrs=subprocess.check_output(['/mnt/c/Windows/System32/attrib.exe',target_win],text=True)
(w/'original-attributes.txt').write_text(attrs)
# This workflow is for the protected production tester files only.
if 'R' not in attrs[:20]:raise ValueError('Expected read-only FXT before mutation')
subprocess.run(['/mnt/c/Windows/System32/attrib.exe','-R',target_win],check=True)
try:
    subprocess.run([sys.executable,str(engine),'apply','--work',str(w)],check=True)
    subprocess.run([sys.executable,str(engine),'inspect','--target',str(a.target),'--work',str(w/'updated-inspection')],check=True)
    subprocess.run(patch_command(a.exec_root,a.target,a.spec_csv,symbol,period,w/'rakuten-patch.json'),check=True)
finally:
    subprocess.run(['/mnt/c/Windows/System32/attrib.exe','+R',target_win],check=True)
patch=json.loads((w/'rakuten-patch.json').read_text())
if patch['body_sha256_before']!=patch['body_sha256_after']:raise ValueError('Patcher changed price body')
# Probe old history, the join, and the new end. Retain raw reports and probe logs.
for index,timestamp in enumerate([info['first'],manifest['boundary'],manifest['delta']['last']]):
    from datetime import timedelta,timezone
    begin=datetime.fromtimestamp(timestamp,timezone.utc).replace(hour=0,minute=0,second=0)
    end=begin+timedelta(days=2)
    report=w/f'probe-{index}.html'
    report_name='delta_probe_'+uuid.uuid4().hex+'.html'
    native_report=root/'tester/tmpdir'/report_name;native_report.parent.mkdir(exist_ok=True)
    report_win='tester\\tmpdir\\'+report_name
    cfg=w/f'probe-{index}.ini'
    cfg.write_text(f'TestExpert=ProbeTesterSymbolSpec\nTestSymbol={symbol}\nTestPeriod=M{period}\nTestModel=0\nTestRecalculate=false\nTestOptimization=false\nTestDateEnable=true\nTestFromDate={begin:%Y.%m.%d}\nTestToDate={end:%Y.%m.%d}\nTestReport={report_win}\nTestReplaceReport=false\nTestShutdownTerminal=true\n')
    if period==60:cfg.write_text(cfg.read_text().replace('TestPeriod=M60','TestPeriod=H1'))
    cfg_win=subprocess.check_output(['wslpath','-w',str(cfg)],text=True).strip()
    date=subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command',"Get-Date -Format yyyyMMdd"],text=True).strip()
    log=root/'tester/logs'/f'{date}.log';offset=log.stat().st_size if log.exists() else 0
    launcher=subprocess.check_output(['wslpath','-w',str(a.exec_root/'utils/Start-Mt4Background.ps1')],text=True).strip()
    subprocess.run([ps,'-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',launcher,'-TerminalPath',a.terminal,'-ConfigPath',cfg_win],check=True)
    if native_report.is_file():shutil.copy2(native_report,report)
    if not report.is_file() or not report.stat().st_size:raise ValueError('Probe report missing')
    with log.open('rb') as f:
        marker=f.read(2);f.seek(offset);data=f.read()
    text=data.decode('utf-16-le' if marker==b'\xff\xfe' else 'cp932')
    (w/f'probe-{index}.log').write_text(text)
    lines=[line for line in text.splitlines() if '[ProbeTesterSymbolSpec]' in line and f'symbol={symbol}' in line]
    checks=[f"spreadPoints={float(spec['spread_points']):.2f}",f"minLot={float(spec['min_lot']):.8f}",f"maxLot={float(spec['max_lot']):.8f}",f"lotStep={float(spec['lot_step']):.8f}",f"digits={int(spec['digits'])}",f"point={float(spec['point']):.8f}",f"lotSize={float(spec['lot_size']):.2f}"]
    if not lines or not all(all(c in line for c in checks) for line in lines):raise ValueError('Runtime specification mismatch')
    counts=re.findall(r'(\d+) tick events',text)
    if not counts or int(counts[-1])<=0:raise ValueError('Probe did not process modeled ticks')
    if re.search(r'unmatched data|cannot open|critical error',text,re.I):raise ValueError('Tester error')
    generator_lines=[line for line in text.splitlines() if 'TestGenerator:' in line]
    if any('is read-only' not in line and f'TestGenerator: symbol {symbol} period {period} model 0 from ' not in line for line in generator_lines):raise ValueError('Unexpected tester generation message')
    (w/f'probe-{index}.txt').write_text('\n'.join(lines))
    digest=sha256_file(a.target)
    if digest!=patch['after_sha256']:raise ValueError('FXT changed during probe')
manifest=json.loads((w/'manifest.json').read_text())
if manifest['status']!='applied_unverified' or not all(manifest.get(key) for key in ['retained_prefix_verified','append_verified','updated_header_verified']):raise ValueError('Post-apply integrity record missing')
manifest['status']='verified';manifest['after_sha256']=patch['after_sha256']
(w/'manifest.json').write_text(json.dumps(manifest,indent=2))
a.target.with_name(a.target.name+'.delta-lock').unlink()
print(json.dumps({'status':'verified','symbol':symbol,'period':period,'work':str(w)}))
