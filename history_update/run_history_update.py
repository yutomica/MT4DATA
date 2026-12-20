"""MT4DATA CSV -> native MT4 HST import -> tail FXT -> Rakuten patch/probe.
Preparation and application use a fresh workspace. Only applied FXTs persist.
"""
import argparse,hashlib,json,shutil,subprocess,sys,os
from datetime import datetime,timedelta,timezone
from pathlib import Path
sys.dont_write_bytecode=True
from file_hash import sha256_file
from mt4_tester import ROOT, launcher_command, terminal_running
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--downloads',type=Path,required=True,help='JSON list: symbol, path, sha256')
p.add_argument('--baseline-dir',type=Path,help='Optional existing normalized M1 baseline; defaults to standard M1 HST')
p.add_argument('--spec-csv',type=Path,required=True)
p.add_argument('--apply',action='store_true')
p.add_argument('--approved-gaps',help='Digest printed by preparation after reviewing the reported gaps')
a=p.parse_args()
scripts=Path(__file__).resolve().parent
root=ROOT
os.environ['PYTHONDONTWRITEBYTECODE']='1'
fallback=root/'history/default';fxthistory=root/'tester/history'
servers=set()
for symbol in ['USDJPY','EURJPY','EURUSD']:
 for period in [15,30,60]:
    with (fxthistory/f'{symbol}{period}_0.fxt').open('rb') as f:header=f.read(728)
    servers.add(header[68:196].split(b'\0')[0].decode('ascii'))
if servers!={'RakutenSecurities-Demo'}:raise ValueError('Unverified native history server; inspect actual terminal routing')
history=root/'history'/next(iter(servers))
if not history.is_dir():raise FileNotFoundError('Native history directory')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
if terminal_running():raise RuntimeError('Another MT4 is running')
if a.apply:
    if any(next(fxthistory.glob(pattern), None) is not None for pattern in
           ('*.generation-lock','*.history-update-original','*.delta-lock')):
        raise RuntimeError('An earlier FXT operation has not been restored')
    subprocess.run(launcher_command(preflight=True),check=True)
    subprocess.run(launcher_command(root/'tester/mt4data-preflight.ini',preflight=True),check=True)
w=Path(__file__).resolve().parents[1]/'.mt4data-update-work'
w.mkdir(exist_ok=False)
statepath=w/'state.json'
state={'status':'preparing','files':[]}
def update():
    downloads=json.loads(a.downloads.read_text())
    if sorted(r['symbol'] for r in downloads)!=['EURJPY','EURUSD','USDJPY']:raise ValueError('Exactly three download files required')
    if not a.spec_csv.is_file():raise FileNotFoundError('Rakuten specification CSV')
    for item in downloads:
        source=Path(item['path'])
        with source.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        if digest!=item['sha256']:raise ValueError('Downloaded input changed')
        out=w/'csv'/item['symbol']
        if (out/'manifest.json').is_file() and json.loads((out/'manifest.json').read_text())['inputs'][1]['sha256']!=item['sha256']:
            raise ValueError('Run contains a different downloaded source; use a new run directory')
        if not (out/'manifest.json').is_file():
            import struct
            tails=[]
            for period in [15,30,60]:
                with (fxthistory/f"{item['symbol']}{period}_0.fxt").open('rb') as f:
                    f.seek(-56,2)
                    tails.append(struct.unpack('<q',f.read(8))[0])
            earliest=min(tails)
            if a.baseline_dir:
                baseline=a.baseline_dir/(item['symbol']+'_M1_cleaned.csv')
                if not baseline.is_file():baseline=a.baseline_dir/item['symbol']/baseline.name
            else:
                from m1_baseline import export_m1
                hst=history/f"{item['symbol']}1.hst"
                if not hst.is_file():hst=fallback/hst.name
                baseline=w/f"{item['symbol']}-baseline.csv"
                earliest=min(earliest,export_m1(hst,item['symbol'],baseline))
            boundary=datetime.fromtimestamp(earliest,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            subprocess.run([sys.executable,str(scripts/'update_csv.py'),'--existing',str(baseline),'--download',str(source),'--symbol',item['symbol'],'--boundary',boundary,'--out-dir',str(out)],check=True)
    if not (w/'imports/plan.json').exists():
        subprocess.run([sys.executable,str(scripts/'prepare_import.py'),'--csv-root',str(w/'csv'),'--history',str(history),'--fallback-history',str(fallback),'--out-dir',str(w/'imports')],check=True)
    plan=json.loads((w/'imports/plan.json').read_text())
    # Validate all original FXTs before any terminal mutation. Invalid timestamps are never silently repaired.
    state['files']=[]
    for symbol in ['EURJPY','EURUSD','USDJPY']:
     for period in [15,30,60]:
        target=fxthistory/f'{symbol}{period}_0.fxt';inspection=(w/'inspections')/target.stem
        if not (inspection/'inspection.json').exists():
            result=subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'inspect','--target',str(target),'--work',str(inspection)],capture_output=True,text=True)
            if result.returncode:
                state['status']='blocked_invalid_fxt';state['failed_file']=str(target);state['error']=result.stderr
                statepath.write_text(json.dumps(state,indent=2))
                raise RuntimeError('FXT validation failed before any update; see '+str(statepath))
        inspected=json.loads((inspection/'inspection.json').read_text())
        if str(target.resolve())!=inspected['path'] or target.stat().st_size!=inspected['size']:raise ValueError('Inspection does not match current target')
        if 'mtime_ns' in inspected and target.stat().st_mtime_ns!=inspected['mtime_ns']:raise ValueError('FXT changed after inspection')
        latest=json.loads((w/'csv'/symbol/'manifest.json').read_text())['download_latest']
        latest_epoch=int(datetime.fromisoformat(latest).replace(tzinfo=timezone.utc).timestamp())
        if inspected['last_time']//60*60 < latest_epoch:state['files'].append(str(inspection/'inspection.json'))
    if not state['files']:
        state['status']='no_change';statepath.write_text(json.dumps(state,indent=2));print(json.dumps(state));raise SystemExit(0)
    state['status']='prepared';statepath.write_text(json.dumps(state,indent=2))
    gap_reports={path.parent.name:path.read_text() for path in sorted((w/'csv').glob('*/gap_candidates.csv'))}
    review_inputs={path.parent.name:json.loads(path.read_text())['inputs'] for path in sorted((w/'csv').glob('*/manifest.json'))}
    gap_digest=hashlib.sha256(json.dumps([gap_reports,review_inputs],sort_keys=True).encode()).hexdigest()
    if not a.apply or a.approved_gaps!=gap_digest:
        print(json.dumps({'status':'prepared','approved_gaps':gap_digest,'gaps':gap_reports}))
        if a.apply:raise ValueError('Review the reported gaps and pass their digest with --approved-gaps')
        raise SystemExit(0)
    backup=w/'preserved_hst';backup.mkdir(exist_ok=False)
    hstfiles=list((root/'history').glob('*/*.hst'))
    required=sum(f.stat().st_size for f in hstfiles)
    required+=3*sum(f.stat().st_size for f in hstfiles) # Per-symbol replay preservation.
    required+=sum(r['expected_rows']*60+148 for r in plan)
    for item in state['files']:
        info=json.loads(Path(item).read_text())
        addition=next(r['added_rows'] for r in plan if r['symbol']==info['symbol'] and r['period']==info['period'])
        required+=int(info['size']/info['body_bars']*addition*6)
    if shutil.disk_usage(root).free<required*1.2:raise ValueError('Insufficient peak delta/backup capacity')
    (w/'capacity.json').write_text(json.dumps({'free_bytes':shutil.disk_usage(root).free,'conservative_peak_additional_bytes':required,'with_20_percent_margin':required*1.2,'native_hst_bytes':sum(r['expected_rows']*60+148 for r in plan),'hst_backup_bytes':sum(f.stat().st_size for f in hstfiles),'fxt_full_backups':False,'delta_allowance':'Six times added body for independent native generation, repair preservation, staging and target growth; plus three symbol replay snapshots. Refine with measured native pilot.'},indent=2))
    backups=[]
    shared=list((root/'config').glob('*'))+[root/'tester/test_params.txt',root/'tester/lastparameters.ini',root/'tester/ProbeTesterSymbolSpec.ini']
    rootwin=subprocess.check_output(['wslpath','-w',str(root)],text=True).strip()
    attribute_command=f"$r='{rootwin}'; @(Get-ChildItem -LiteralPath ($r+'\\history') -Filter '*.hst' -Recurse; Get-ChildItem -LiteralPath ($r+'\\config') -File; Get-ChildItem -LiteralPath ($r+'\\tester') -File | Where-Object Name -in @('test_params.txt','lastparameters.ini','ProbeTesterSymbolSpec.ini')) | ForEach-Object {{[pscustomobject]@{{path=$_.FullName;attributes=[int]$_.Attributes}}}} | ConvertTo-Json"
    attributes=json.loads(subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command',attribute_command],text=True))
    (backup/'windows_attributes.json').write_text(json.dumps(attributes,indent=2))
    for f in hstfiles+[p for p in shared if p.is_file()]:
        saved=backup/f.relative_to(root);saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,saved)
        with f.open('rb') as src:left=hashlib.file_digest(src,'sha256').hexdigest()
        with saved.open('rb') as src:right=hashlib.file_digest(src,'sha256').hexdigest()
        if left!=right:raise ValueError('HST backup mismatch')
        backups.append({'name':str(f.relative_to(root)),'sha256':left})
    (backup/'manifest.json').write_text(json.dumps(backups,indent=2))
    original_shared={record['name'] for record in backups}
    log_dirs=[root/'logs',root/'tester/logs',root/'MQL4/Logs']
    log_paths={path for folder in log_dirs for path in folder.glob('*.log')}
    for path in log_paths:
        dest=w/'native-logs'/path.relative_to(root)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(path,dest)

    def restore_history_and_settings():
        previous_hst={r['name'] for r in backups if r['name'].endswith('.hst')}
        for current in (root/'history').glob('*/*.hst'):
            relative=str(current.relative_to(root))
            if relative not in previous_hst:
                current.unlink()
        for record in backups:
            dest=root/record['name']
            if not dest.exists() or sha256_file(dest)!=record['sha256']:
                shutil.copy2(backup/record['name'],dest)
            if sha256_file(dest)!=record['sha256']:raise ValueError('HST or setting restoration failed')
        attributes_win=subprocess.check_output(['wslpath','-w',str(backup/'windows_attributes.json')],text=True).strip().replace("'","''")
        restore_attributes=f"$ErrorActionPreference='Stop'; $entries=Get-Content -LiteralPath '{attributes_win}' -Raw | ConvertFrom-Json; foreach ($entry in $entries) {{[IO.File]::SetAttributes($entry.path,[IO.FileAttributes]$entry.attributes); if ([int][IO.File]::GetAttributes($entry.path) -ne $entry.attributes) {{throw 'Attribute restoration failed'}}}}"
        subprocess.run([ps,'-NoProfile','-NonInteractive','-Command',restore_attributes],check=True)
        for path in set((root/'config').glob('*')) | set(shared):
            if path.is_file() and str(path.relative_to(root)) not in original_shared:
                path.unlink()

    def restore_logs():
        for folder in log_dirs:
            for path in folder.glob('*.log'):
                if path not in log_paths:
                    path.unlink()
        for path in log_paths:
            saved=w/'native-logs'/path.relative_to(root)
            if not path.is_file() or sha256_file(path)!=sha256_file(saved):
                shutil.copy2(saved,path)

    state['status']='applying';statepath.write_text(json.dumps(state,indent=2))
    success=False;applied=[];gui=None
    try:
        open_script=subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'open_history.ps1')],text=True).strip()
        gui_path=w/'gui.json';gui_win=subprocess.check_output(['wslpath','-w',str(gui_path)],text=True).strip()
        subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',open_script,'-StatePath',gui_win],check=True)
        gui=json.loads(gui_path.read_text(encoding='utf-8-sig'))
        import_script=subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'import_history.ps1')],text=True).strip()
        plan_win=subprocess.check_output(['wslpath','-w',str(w/'imports/plan.json')],text=True).strip()
        subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',import_script,'-PlanFile',plan_win,'-Commit'],check=True)
        close_script=subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'close_history.ps1')],text=True).strip()
        subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',close_script,'-ProcessId',str(gui['pid']),'-CloseTerminal'],check=True);gui=None
        subprocess.run([sys.executable,str(scripts/'prepare_import.py'),'--csv-root',str(w/'csv'),'--history',str(history),'--fallback-history',str(fallback),'--out-dir',str(w/'import_verification')],check=True)
        if any(r['added_rows'] for r in json.loads((w/'import_verification/plan.json').read_text())):raise ValueError('History import incomplete')
        # Validate the newly available absolute end on a short native generation first.
        # This catches the MT4 final-HST-bar issue without generating months of deltas.
        pilot_info=Path(state['files'][0])
        pilot_target=json.loads(pilot_info.read_text())
        pilot_symbol=pilot_target['symbol']
        pilot_name=Path(pilot_target['path']).name
        pilot_latest=json.loads((w/'csv'/pilot_symbol/'manifest.json').read_text())['download_latest']
        pilot_start=(datetime.fromisoformat(pilot_latest)-timedelta(days=7)).strftime('%Y-%m-%d')
        pilot=w/'pilot'/Path(pilot_name).stem
        subprocess.run([sys.executable,str(scripts/'generate_delta.py'),'--inspection',str(pilot_info),'--latest',pilot_latest,'--from-date',pilot_start,'--work',str(pilot)],check=True)
        subprocess.run([sys.executable,str(scripts/'ensure_generated_fxt.py'),'--candidate',str(pilot/pilot_name),'--csv-root',str(w/'csv'),'--inspection-dir',str(w/'inspections'),'--cache',str(w/'replay-cache'),'--work',str(w/'pilot/validation')],check=True)
        subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'inspect','--target',str(pilot/pilot_name),'--work',str(w/'pilot/inspection')],check=True)
        pilot_result=json.loads((w/'pilot/inspection/inspection.json').read_text())
        if datetime.fromtimestamp(pilot_result['last_time'],timezone.utc).strftime('%Y-%m-%d %H:%M')!=pilot_latest[:16]:raise ValueError('Native pilot does not reach latest CSV minute')
        # Extrapolate measured bytes per M1 with a conservative 2x cross-symbol margin.
        pilot_m1=0
        import csv
        with (w/'csv'/pilot_symbol/f'{pilot_symbol}1.csv').open() as source:
            for row in csv.reader(source):
                if row[0].replace('.','-')>=pilot_start:pilot_m1+=1
        measured_per_m1=pilot_result['size']/pilot_m1
        estimates=[]
        for item in state['files']:
            expected=json.loads(Path(item).read_text());name=Path(expected['path']).stem
            size=(next(r['added_rows'] for r in plan if r['symbol']==expected['symbol'] and r['period']==1)+300*expected['period'])*measured_per_m1*2
            estimates.append({'name':name,'estimated_bytes':size,'storage_factor':6})
        cache_root=w/'replay-cache'
        missing_replays=[symbol for symbol in ['USDJPY','EURJPY','EURUSD'] if not (cache_root/symbol/'complete.json').is_file()]
        remaining_peak=sum(r['estimated_bytes']*r['storage_factor'] for r in estimates)+len(missing_replays)*sum(f.stat().st_size for f in (root/'history').glob('*/*.hst'))
        capacity=json.loads((w/'capacity.json').read_text());capacity.update({'pilot_bytes_per_m1':measured_per_m1,'pilot_m1_rows':pilot_m1,'remaining_peak_bytes':remaining_peak,'remaining_free_bytes':shutil.disk_usage(root).free})
        capacity.update({'per_file_estimates':estimates,'replay_snapshots_remaining':missing_replays})
        (w/'capacity.json').write_text(json.dumps(capacity,indent=2))
        if shutil.disk_usage(root).free<remaining_peak*1.2:raise ValueError('Insufficient capacity after measured pilot estimate')
        for item in state['files']:
            info=json.loads(Path(item).read_text());target=Path(info['path'])
            latest=json.loads((w/'csv'/info['symbol']/'manifest.json').read_text())['download_latest']
            generated=w/'generated'/target.stem
            subprocess.run([sys.executable,str(scripts/'generate_delta.py'),'--inspection',item,'--latest',latest,'--verify-repeat','--work',str(generated)],check=True)
            subprocess.run([sys.executable,str(scripts/'ensure_generated_fxt.py'),'--candidate',str(generated/target.name),'--csv-root',str(w/'csv'),'--inspection-dir',str(w/'inspections'),'--cache',str(w/'replay-cache'),'--work',str(generated/'validation')],check=True)
            transaction=w/'transactions'/target.stem
            subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'prepare','--target',str(target),'--delta',str(generated/target.name),'--target-inspection',item,'--work',str(transaction)],check=True)
            prepared=json.loads((transaction/'manifest.json').read_text())
            if datetime.fromtimestamp(prepared['delta']['last_time'],timezone.utc).strftime('%Y-%m-%d %H:%M')!=latest[:16]:raise ValueError('Native delta does not reach latest CSV minute')
        subprocess.run([sys.executable,str(scripts/'prepare_import.py'),'--csv-root',str(w/'csv'),'--history',str(history),'--fallback-history',str(fallback),'--out-dir',str(w/'final_verification')],check=True)
        if any(r['added_rows'] for r in json.loads((w/'final_verification/plan.json').read_text())):raise ValueError('Final HST verification failed')
        restore_history_and_settings()
        for item in state['files']:
            info=json.loads(Path(item).read_text());target=Path(info['path']);transaction=w/'transactions'/target.stem
            applied.append(transaction)
            subprocess.run([sys.executable,str(scripts/'apply_fxt_update.py'),'--target',str(target),'--delta',str(w/'generated'/target.stem/target.name),'--work',str(transaction),'--spec-csv',str(a.spec_csv)],check=True)
        success=True
    finally:
        if gui is None and (w/'gui.json').exists():
            saved_gui=json.loads((w/'gui.json').read_text(encoding='utf-8-sig'))
            owned_pid=subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command',f"@(Get-Process terminal -ErrorAction SilentlyContinue | Where-Object Id -eq {int(saved_gui['pid'])}).Count"],text=True).strip()
            if owned_pid!='0':gui=saved_gui
        if gui is not None:
            close_script=subprocess.check_output(['wslpath','-w',str(scripts/'windows'/'close_history.ps1')],text=True).strip()
            subprocess.run([ps,'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',close_script,'-ProcessId',str(gui['pid']),'-CloseTerminal'],check=True)
        if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('MT4 is still running; recovery must wait')
        pending=[name for name in ('*.generation-lock','*.history-update-original') for name in fxthistory.glob(name)]
        if pending:raise RuntimeError(f'Original FXT restoration remains pending: {pending}')
        if not success:
            for transaction in reversed(applied):
                info=json.loads((transaction/'manifest.json').read_text())
                if info['status']=='prepared':continue
                targetwin=subprocess.check_output(['wslpath','-w',info['target']['path']],text=True).strip()
                subprocess.run(['/mnt/c/Windows/System32/attrib.exe','-R',targetwin],check=True)
                try:subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'rollback','--work',str(transaction)],check=True)
                finally:subprocess.run(['/mnt/c/Windows/System32/attrib.exe','+R',targetwin],check=True)
        restore_history_and_settings()
        restore_logs()
        state['status']='complete' if success else 'failed_restored';statepath.write_text(json.dumps(state,indent=2))
    summary=[]
    for item in state['files']:
        manifest=json.loads((w/'transactions'/Path(item).parent.name/'manifest.json').read_text())
        summary.append({'file':manifest['target']['path'],'last_before':manifest['target']['last_time'],
                        'last_after':manifest['delta']['last_time'],'added_bytes':manifest['append_bytes']})
    print(json.dumps({'status':state['status'],'updated_fxt':summary}))


try:
    update()
finally:
    # Keep recovery inputs only if the original state could not be confirmed.
    status=json.loads(statepath.read_text())['status'] if statepath.exists() else 'preparing'
    if status=='applying':
        print(f'Recovery incomplete; workspace retained: {w}',file=sys.stderr)
    else:
        shutil.rmtree(w)
