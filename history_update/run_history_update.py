"""MT4DATA CSV -> native MT4 HST import -> tail FXT -> Rakuten patch/probe.
Defaults to preparation only. --apply requires a successful prepared run.
"""
import argparse,hashlib,json,shutil,subprocess,sys,os
from datetime import datetime,timedelta,timezone
from pathlib import Path
from file_hash import sha256_file
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--downloads',type=Path,required=True,help='JSON list: symbol, path, sha256')
p.add_argument('--baseline-dir',type=Path,required=True)
p.add_argument('--run-dir',type=Path,required=True)
p.add_argument('--spec-csv',type=Path,required=True)
p.add_argument('--apply',action='store_true')
p.add_argument('--inspection-dir',type=Path,help='Fresh read-only inspections from inspect_all_fxt.py')
p.add_argument('--csv-only',action='store_true',help='Prepare CSV/import plan without starting FXT inspections or applying')
p.add_argument('--replay-cache',type=Path,help='Validated native replay cache (defaults inside this run)')
p.add_argument('--reuse-generated-from',type=Path,help='Reuse independently generated raw candidates from a fully restored failed run')
a=p.parse_args()
if a.csv_only and a.apply:p.error('--csv-only cannot be combined with --apply')
scripts=Path(__file__).resolve().parent
root=Path('/mnt/c/Users/yutom/AppData/Roaming/MetaQuotes/Terminal/22B5A58A650C24CEB4A7175EED132ECE')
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
w=a.run_dir.resolve()
if not w.exists():w.mkdir(parents=True)
statepath=w/'state.json'
state=json.loads(statepath.read_text()) if statepath.exists() else {'status':'preparing','files':[]}
if state['status'] not in ['preparing','prepared']:raise ValueError('Run is not resumable; inspect its recorded state')
if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise RuntimeError('Another MT4 is running')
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
        baseline=a.baseline_dir/(item['symbol']+'_M1_cleaned.csv')
        if not baseline.is_file():baseline=a.baseline_dir/item['symbol']/(item['symbol']+'_M1_cleaned.csv')
        # Start overlap at the earliest final bar; inspect identity again before apply.
        import struct
        tails=[]
        for period in [15,30,60]:
            with (fxthistory/f"{item['symbol']}{period}_0.fxt").open('rb') as f:f.seek(-56,2);tails.append(struct.unpack('<q',f.read(8))[0])
        from datetime import datetime,timezone
        boundary=datetime.fromtimestamp(min(tails),timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        subprocess.run([sys.executable,str(scripts/'update_csv.py'),'--existing',str(baseline),'--download',str(source),'--symbol',item['symbol'],'--boundary',boundary,'--out-dir',str(out)],check=True)
if not (w/'imports/plan.json').exists():
    subprocess.run([sys.executable,str(scripts/'prepare_import.py'),'--csv-root',str(w/'csv'),'--history',str(history),'--fallback-history',str(fallback),'--out-dir',str(w/'imports')],check=True)
plan=json.loads((w/'imports/plan.json').read_text())
if a.csv_only:
    statepath.write_text(json.dumps(state,indent=2))
    print(json.dumps({'status':'csv_prepared','run':str(w),'fxt_validation_pending':True}));raise SystemExit(0)
# Validate all original FXTs before any terminal mutation. Invalid timestamps are never silently repaired.
state['files']=[]
for symbol in ['EURJPY','EURUSD','USDJPY']:
 for period in [15,30,60]:
    target=fxthistory/f'{symbol}{period}_0.fxt';inspection=(a.inspection_dir or w/'inspections')/target.stem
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
    from datetime import datetime,timezone
    latest_epoch=int(datetime.fromisoformat(latest).replace(tzinfo=timezone.utc).timestamp())
    if inspected['last_time']//60*60 < latest_epoch:state['files'].append(str(inspection/'inspection.json'))
if not state['files'] and not any(r['added_rows'] for r in plan):
    state['status']='no_change';statepath.write_text(json.dumps(state,indent=2));print(json.dumps(state));raise SystemExit(0)
state['status']='prepared';statepath.write_text(json.dumps(state,indent=2))
if not a.apply:
    print(json.dumps({'status':'prepared','run':str(w),'next':'Review gap_candidates.csv, then rerun with --apply'}));raise SystemExit(0)
# The operator must resolve gap candidates using the source/provider calendar before applying.
review=w/'gap_review.json'
if not review.exists() or json.loads(review.read_text()).get('status')!='accepted':raise ValueError('Gap review required; write justified gap_review.json before apply')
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
    pilot_info=next(Path(item) for item in state['files'] if Path(item).parent.name=='EURJPY15_0')
    pilot_latest=json.loads((w/'csv/EURJPY/manifest.json').read_text())['download_latest']
    pilot_start=(datetime.fromisoformat(pilot_latest)-timedelta(days=7)).strftime('%Y-%m-%d')
    pilot=w/'pilot/EURJPY15_0'
    subprocess.run([sys.executable,str(scripts/'generate_delta.py'),'--inspection',str(pilot_info),'--latest',pilot_latest,'--from-date',pilot_start,'--work',str(pilot)],check=True)
    subprocess.run([sys.executable,str(scripts/'ensure_generated_fxt.py'),'--candidate',str(pilot/'EURJPY15_0.fxt'),'--csv-root',str(w/'csv'),'--inspection-dir',str(a.inspection_dir or w/'inspections'),'--cache',str(a.replay_cache or w/'replay-cache'),'--work',str(w/'pilot/validation')],check=True)
    subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'inspect','--target',str(pilot/'EURJPY15_0.fxt'),'--work',str(w/'pilot/inspection')],check=True)
    pilot_result=json.loads((w/'pilot/inspection/inspection.json').read_text())
    if datetime.fromtimestamp(pilot_result['last_time'],timezone.utc).strftime('%Y-%m-%d %H:%M')!=pilot_latest[:16]:raise ValueError('Native pilot does not reach latest CSV minute')
    # Extrapolate measured bytes per M1 with a conservative 2x cross-symbol margin.
    pilot_m1=0
    import csv
    with (w/'csv/EURJPY/EURJPY1.csv').open() as source:
        for row in csv.reader(source):
            if row[0].replace('.','-')>=pilot_start:pilot_m1+=1
    measured_per_m1=pilot_result['size']/pilot_m1
    estimates=[]
    for item in state['files']:
        expected=json.loads(Path(item).read_text());name=Path(expected['path']).stem
        size=(next(r['added_rows'] for r in plan if r['symbol']==expected['symbol'] and r['period']==1)+300*expected['period'])*measured_per_m1*2
        reused=bool(a.reuse_generated_from and (a.reuse_generated_from/'generated'/name/'generation.json').is_file())
        estimates.append({'name':name,'estimated_bytes':size,'storage_factor':4 if reused else 6})
    cache_root=a.replay_cache or w/'replay-cache'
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
        prior=a.reuse_generated_from/'generated'/target.stem if a.reuse_generated_from else None
        if prior and (prior/'generation.json').is_file():
            if json.loads((a.reuse_generated_from/'state.json').read_text())['status']!='failed_restored':raise ValueError('Reuse source is not a restored failed run')
            prior_original=json.loads((prior/'original.json').read_text());proof=json.loads((prior/'generation.json').read_text())
            if prior_original['sha256']!=info['sha256'] or not proof['independent_repeat'] or len(proof['results'])!=2 or proof['results'][0]['sha256']!=proof['results'][1]['sha256']:raise ValueError('Independent generation/original identity not proven')
            source_csv=w/'csv'/info['symbol']/f"{info['symbol']}1.csv";prior_csv=a.reuse_generated_from/'csv'/info['symbol']/source_csv.name
            if sha256_file(source_csv)!=sha256_file(prior_csv):raise ValueError('Generation reuse source CSV differs')
            raw=prior/'validation/original-native.fxt'
            if not raw.is_file():raw=prior/target.name
            if sha256_file(raw)!=proof['results'][0]['sha256'] or sha256_file(prior/'independent-repeat.fxt')!=proof['results'][1]['sha256']:raise ValueError('Reused native generation changed')
            generated.mkdir(parents=True,exist_ok=False);os.link(raw,generated/target.name);os.link(prior/'independent-repeat.fxt',generated/'independent-repeat.fxt')
            for artifact in prior.iterdir():
                if artifact.is_file() and artifact.suffix in ['.json','.ini','.html','.log']:shutil.copy2(artifact,generated/artifact.name)
            (generated/'reuse.json').write_text(json.dumps({'source':str(prior.resolve()),'raw_source':str(raw.resolve()),'source_csv_sha256':sha256_file(source_csv),'independent_native_sha256':proof['results'][0]['sha256']},indent=2))
            print(target.stem,'verified independent native candidate reused',flush=True)
        else:
            subprocess.run([sys.executable,str(scripts/'generate_delta.py'),'--inspection',item,'--latest',latest,'--verify-repeat','--work',str(generated)],check=True)
        subprocess.run([sys.executable,str(scripts/'ensure_generated_fxt.py'),'--candidate',str(generated/target.name),'--csv-root',str(w/'csv'),'--inspection-dir',str(a.inspection_dir or w/'inspections'),'--cache',str(a.replay_cache or w/'replay-cache'),'--work',str(generated/'validation')],check=True)
        transaction=w/'transactions'/target.stem
        subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'prepare','--target',str(target),'--delta',str(generated/target.name),'--target-inspection',item,'--work',str(transaction)],check=True)
        prepared=json.loads((transaction/'manifest.json').read_text())
        if datetime.fromtimestamp(prepared['delta']['last_time'],timezone.utc).strftime('%Y-%m-%d %H:%M')!=latest[:16]:raise ValueError('Native delta does not reach latest CSV minute')
    for item in state['files']:
        info=json.loads(Path(item).read_text());target=Path(info['path']);transaction=w/'transactions'/target.stem
        applied.append(transaction)
        subprocess.run([sys.executable,str(scripts/'apply_fxt_update.py'),'--target',str(target),'--delta',str(w/'generated'/target.stem/target.name),'--work',str(transaction),'--spec-csv',str(a.spec_csv)],check=True)
    subprocess.run([sys.executable,str(scripts/'prepare_import.py'),'--csv-root',str(w/'csv'),'--history',str(history),'--fallback-history',str(fallback),'--out-dir',str(w/'final_verification')],check=True)
    if any(r['added_rows'] for r in json.loads((w/'final_verification/plan.json').read_text())):raise ValueError('Final HST verification failed')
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
    if not success:
        for transaction in reversed(applied):
            info=json.loads((transaction/'manifest.json').read_text())
            if info['status']=='prepared':continue
            targetwin=subprocess.check_output(['wslpath','-w',info['target']['path']],text=True).strip()
            subprocess.run(['/mnt/c/Windows/System32/attrib.exe','-R',targetwin],check=True)
            try:subprocess.run([sys.executable,str(scripts/'fxt_delta.py'),'rollback','--work',str(transaction)],check=True)
            finally:subprocess.run(['/mnt/c/Windows/System32/attrib.exe','+R',targetwin],check=True)
    targets={str((history/Path(r['hst']).name).relative_to(root)) for r in plan}
    previous_hst={r['name'] for r in backups if r['name'].endswith('.hst')}
    archived=[]
    for current in (root/'history').glob('*/*.hst'):
        relative=str(current.relative_to(root))
        if relative not in previous_hst and (not success or relative not in targets):
            dest=w/'preserved_new_hst'/relative;dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.exists():raise FileExistsError('Restoration archive already exists')
            os.rename(current,dest);archived.append(str(dest))
    (w/'archived_new_hst.json').write_text(json.dumps(archived,indent=2))
    for record in backups:
        if not success or record['name'] not in targets:
            dest=root/record['name']
            if not dest.exists():shutil.copy2(backup/record['name'],dest)
            with dest.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
            if digest!=record['sha256']:shutil.copy2(backup/record['name'],dest)
            with dest.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
            if digest!=record['sha256']:raise ValueError('HST restoration failed')
    attributes_win=subprocess.check_output(['wslpath','-w',str(backup/'windows_attributes.json')],text=True).strip().replace("'","''")
    restore_attributes=f"$ErrorActionPreference='Stop'; $entries=Get-Content -LiteralPath '{attributes_win}' -Raw | ConvertFrom-Json; foreach ($entry in $entries) {{[IO.File]::SetAttributes($entry.path,[IO.FileAttributes]$entry.attributes); if ([int][IO.File]::GetAttributes($entry.path) -ne $entry.attributes) {{throw 'Attribute restoration failed'}}}}"
    subprocess.run([ps,'-NoProfile','-NonInteractive','-Command',restore_attributes],check=True)
    state['status']='complete' if success else 'failed_restored';statepath.write_text(json.dumps(state,indent=2))
print(json.dumps({'status':state['status'],'run':str(w)}))
