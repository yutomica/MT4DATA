"""Verify native-server HST selection, default fallback, and mismatch refusal."""
import json,struct,subprocess,sys,tempfile
from pathlib import Path
from datetime import datetime,timezone
w=Path(tempfile.mkdtemp(prefix='native-hst-selection-'));active=w/'server';fallback=w/'default';csvroot=w/'csv'
active.mkdir();fallback.mkdir()
for symbol in ['USDJPY','EURJPY','EURUSD']:
    (csvroot/symbol).mkdir(parents=True)
    for period in [1,15,30,60]:
        header=bytearray(148);struct.pack_into('<i',header,0,401);header[68:68+len(symbol)]=symbol.encode();struct.pack_into('<2i',header,80,period,5 if symbol=='EURUSD' else 3)
        body=[];lines=[]
        for index in range(2):
            stamp=1435708800+index*period*60;body.append(struct.pack('<qddddqiq',stamp,1.,2.,.5,1.5,10,0,0));date=datetime.fromtimestamp(stamp,timezone.utc)
            lines.append(f'{date:%Y.%m.%d},{date:%H:%M},1,2,0.5,1.5,10\n')
        (fallback/f'{symbol}{period}.hst').write_bytes(header+body[0])
        (csvroot/symbol/f'{symbol}{period}.csv').write_text(''.join(lines))
        if symbol=='EURJPY' and period==15:(active/f'{symbol}{period}.hst').write_bytes(header+b''.join(body))
cmd=[sys.executable,str((Path(__file__).resolve().parents[1]/'history_update'/'prepare_import.py')),'--csv-root',str(csvroot),'--history',str(active),'--fallback-history',str(fallback)]
r=subprocess.run(cmd+['--out-dir',str(w/'valid')],capture_output=True,text=True);assert r.returncode==0,r.stderr
plan=json.loads((w/'valid/plan.json').read_text());assert len(plan)==12
for row in plan:
    native=row['symbol']=='EURJPY' and row['period']==15
    assert Path(row['hst']).parent==(active if native else fallback)
    assert row['added_rows']==(0 if native else 1)
path=active/'EURJPY15.hst'
with path.open('r+b') as f:f.seek(148+8);f.write(struct.pack('<d',1.1))
r=subprocess.run(cmd+['--out-dir',str(w/'invalid')],capture_output=True,text=True);assert r.returncode!=0 and 'differs' in r.stderr
print('Active server priority, absent-file fallback, exact historical comparison and corrupt-native refusal passed')
