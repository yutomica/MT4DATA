"""Replay inputs retain observed prices and use only real excluded context."""
import csv,json,subprocess,sys,tempfile
from pathlib import Path
from datetime import datetime,timedelta
w=Path(tempfile.mkdtemp(prefix='replay-csv-'));source=w/'EURJPY1.csv';rows=[]
for n in range(26):
    d=datetime(2026,10,5)+timedelta(days=n)
    if d.weekday()>=5:continue
    for hour,minute in [(0,0),(23,49)]:rows.append([d.strftime('%Y.%m.%d'),f'{hour:02}:{minute:02}',100+n,102+n,99+n,101+n,10+n])
with source.open('w') as f:csv.writer(f).writerows(rows)
cmd=[sys.executable,str((Path(__file__).resolve().parents[1]/'history_update'/'update_csv.py')),'--replay-source',str(source),'--symbol','EURJPY','--out-dir',str(w/'output')]
r=subprocess.run(cmd,capture_output=True,text=True);assert r.returncode==0,r.stderr
m=json.loads((w/'output/replay.json').read_text());assert m['original_latest']=='2026-10-30 23:49:00' and m['replay_latest']=='2026-10-23 23:49:00'
with (w/'output/EURJPY1.csv').open() as f:actual=list(csv.reader(f))
with source.open() as f:original=list(csv.reader(f))
bydate={r[0]+r[1]:r[2:] for r in original}
for row in actual:
    d=datetime.strptime(row[0]+' '+row[1],'%Y.%m.%d %H:%M')
    if d<=datetime.fromisoformat(m['replay_latest']):d+=timedelta(days=7)
    assert row[2:]==bydate[d.strftime('%Y.%m.%d%H:%M')]
print('Replay prices/volume, inverse date mapping, excluded real context and latest bound passed')
