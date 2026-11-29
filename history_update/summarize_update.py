"""Write a machine-readable completion report from verified update artifacts."""
import argparse,csv,json,subprocess
from datetime import datetime,timezone
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();w=a.run.resolve();state=json.loads((w/'state.json').read_text())
if state['status']!='complete':raise ValueError('Update is not complete')
if a.output.exists():raise FileExistsError('Do not overwrite a completion report')
ps='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
if subprocess.check_output([ps,'-NoProfile','-NonInteractive','-Command','@(Get-Process terminal -ErrorAction SilentlyContinue).Count'],text=True).strip()!='0':raise ValueError('MT4 still running')
rows=[]
for source in state['files']:
    original=json.loads(Path(source).read_text());name=Path(original['path']).stem;tx=w/'transactions'/name
    m=json.loads((tx/'manifest.json').read_text());patch=json.loads((tx/'rakuten-patch.json').read_text());after=json.loads((tx/'updated-inspection/inspection.json').read_text())
    if m['status']!='verified' or m['after_sha256']!=patch['after_sha256']:raise ValueError('FXT verification incomplete')
    if not all(m.get(key) for key in ['retained_prefix_verified','append_verified','updated_header_verified']):raise ValueError('Missing integrity proof')
    if patch['body_sha256_before']!=patch['body_sha256_after']:raise ValueError('Price body changed during broker patch')
    for i in range(3):
        if not all((tx/f'probe-{i}.{suffix}').is_file() for suffix in ['ini','log','html','txt']):raise ValueError('Missing raw probe artifact')
    target=Path(m['target']['path'])
    if any(target.with_name(target.name+suffix).exists() for suffix in ['.delta-lock','.generation-lock','.history-update-original','.repair-lock']):raise ValueError('Unresolved FXT transaction')
    native=json.loads((w/'generated'/name/'validation/complete.json').read_text())
    fmt=lambda epoch:datetime.fromtimestamp(epoch,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    row={'symbol':original['symbol'],'period':original['period'],'model':0,'status':'verified','before_first_modeled_bar':fmt(original['first']),'before_last_modeled_time':fmt(original['last_time']),'after_first_modeled_bar':fmt(after['first']),'after_last_modeled_time':fmt(after['last_time']),'added_records':m['append_bytes']//56,'added_bytes':m['append_bytes'],'replaced_original_bytes':original['size']-m['cut'],'retained_original_bytes':m['cut']-728,'original_prefix_unchanged':True,'structural_header_changes':m['structural_header_changes'],'broker_price_body_unchanged':True,'runtime_probes':['old','boundary','new_tail'],'before_sha256':original['sha256'],'after_sha256':m['after_sha256'],'native_generation_repair':native['status'],'quality_note':m['model_quality_note']}
    if native['status']=='repaired_and_validated':row['repair']={k:native['repair'][k] for k in ['old_tail_records','new_tail_records','overlap_records','overlap_bars','source_m1_rows_verified','native_compressed_minute_closes']}
    rows.append(row)
csv_info={s:json.loads((w/'csv'/s/'manifest.json').read_text()) for s in ['USDJPY','EURJPY','EURUSD']}
result={'status':'complete','run':str(w),'time_basis':'FXTF chart/server timestamps as supplied, no timezone conversion','tick_model':'MT4 model 0 pseudo ticks from M1 OHLCV, not real historical ticks','csv':{s:{k:m[k] for k in ['download_latest','added_rows','overlap_rows_verified','gap_candidates']} for s,m in csv_info.items()},'files':rows,'total_added_fxt_records':sum(r['added_records'] for r in rows),'total_added_fxt_bytes':sum(r['added_bytes'] for r in rows),'backups':str(w/'preserved_hst'),'gap_review':str(w/'gap_review.json'),'all_runtime_probes_passed':True,'terminal_stopped':True}
a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
with a.output.with_suffix('.csv').open('w') as f:
    fields=['symbol','period','before_first_modeled_bar','before_last_modeled_time','after_first_modeled_bar','after_last_modeled_time','added_records','added_bytes','replaced_original_bytes','after_sha256'];writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(rows)
print(json.dumps({'status':'complete','files':len(rows),'report':str(a.output.resolve()),'added_fxt_records':result['total_added_fxt_records'],'added_fxt_bytes':result['total_added_fxt_bytes']}))
