"""Exercise native-replay repair invariants without MT4 or production data."""
import hashlib,json,struct,subprocess,sys,tempfile
from datetime import datetime,timezone
from pathlib import Path

w=Path(tempfile.mkdtemp(prefix='fxt-replay-test-'));script=(Path(__file__).resolve().parents[1]/'history_update'/'validate_replay_tail.py')
first=1790000100//900*900;count=500;last=first+(count-1)*900;shift=604800
header=bytearray(728);struct.pack_into('<i',header,0,405);header[196:202]=b'EURJPY';struct.pack_into('<5i',header,208,15,0,count,first,last)
records=[]
for i in range(count):
    bar=first+i*900
    records.extend([struct.pack('<qddddqIi',bar,100.,100.,100.,100.,1,bar,1),struct.pack('<qddddqIi',bar,100.,100.,100.,100.,2,bar+840,2),struct.pack('<qddddqIi',bar,100.,102.,100.,102.,5,bar+842,3),struct.pack('<qddddqIi',bar,100.,102.,99.,99.,7,bar+845,3),struct.pack('<qddddqIi',bar,100.,102.,99.,101.,10,bar+850,1)])
valid=b''.join(records);broken=bytearray(valid)
for offset in range(len(broken)-5*56,len(broken),56):struct.pack_into('<I',broken,offset+48,1234)
reference=w/'reference.fxt';reference.write_bytes(header+broken)
replay_header=bytearray(header);struct.pack_into('<2i',replay_header,220,first-shift,last-shift)
replayed=bytearray(valid)
for offset in range(0,len(replayed),56):
    struct.pack_into('<q',replayed,offset,struct.unpack_from('<q',replayed,offset)[0]-shift)
    struct.pack_into('<I',replayed,offset+48,struct.unpack_from('<I',replayed,offset+48)[0]-shift)
replay=w/'replay.fxt';replay.write_bytes(replay_header+replayed)
mapping=w/'mapping.json';mapping.write_text(json.dumps({'shift_seconds':shift,'original_latest':datetime.fromtimestamp(last+840,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}))
expected=w/'expected.csv';expected.write_text(datetime.fromtimestamp(last,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,102,99,101,10\n')
m1=w/'m1.csv';m1.write_text(datetime.fromtimestamp(last,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,100,100,100,1\n'+datetime.fromtimestamp(last+840,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,102,99,101,9\n')
cmd=[sys.executable,str(script),'--reference',str(reference),'--replay',str(replay),'--mapping',str(mapping),'--expected-bars',str(expected),'--expected-m1',str(m1)]
before=hashlib.sha256(reference.read_bytes()).hexdigest()
r=subprocess.run(cmd+['--work',str(w/'valid')],capture_output=True,text=True);assert r.returncode==0,r.stderr
assert (w/'valid/reference.fxt').read_bytes()==header+valid
assert hashlib.sha256(reference.read_bytes()).hexdigest()==before
altered=bytearray(replay.read_bytes());struct.pack_into('<d',altered,len(altered)-56*6+32,100.5);replay.write_bytes(altered)
r=subprocess.run(cmd+['--work',str(w/'bad-overlap')],capture_output=True,text=True);assert r.returncode!=0 and 'compatibility not proven' in r.stderr
replay.write_bytes(replay_header+replayed);expected.write_text(expected.read_text().replace(',101,10',',101,11'))
r=subprocess.run(cmd+['--work',str(w/'bad-source')],capture_output=True,text=True);assert r.returncode!=0 and 'differs from source' in r.stderr
assert hashlib.sha256(reference.read_bytes()).hexdigest()==before
print('Replay translation, exact retained prefix, native overlap, source OHLCV and mutation refusal passed')
context=last-shift+86400;raw_header=bytearray(replay_header);struct.pack_into('<i',raw_header,216,count+1);struct.pack_into('<i',raw_header,224,context)
raw=w/'raw.fxt';raw.write_bytes(raw_header+replayed+struct.pack('<qddddqIi',context,100.,102.,99.,101.,10,1234,1))
trim=[sys.executable,str(script.with_name('trim_native_replay.py')),'--input',str(raw),'--latest',datetime.fromtimestamp(last-shift+840,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')]
r=subprocess.run(trim+['--work',str(w/'trimmed')],capture_output=True,text=True);assert r.returncode==0,r.stderr
assert (w/'trimmed/raw.fxt').read_bytes()[728:]==replayed
broken_context=bytearray(raw.read_bytes());struct.pack_into('<I',broken_context,728+48,1);raw.write_bytes(broken_context)
r=subprocess.run(trim+['--work',str(w/'bad-retained')],capture_output=True,text=True);assert r.returncode!=0 and 'inconsistent modeled time' in r.stderr
print('Native context exclusion preserves retained bytes and refuses corruption within retained data')
expected.write_text(datetime.fromtimestamp(last,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,102,99,101,10\n')
m1.write_text(datetime.fromtimestamp(last,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,100,100,100,2\n'+datetime.fromtimestamp(last+840,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,102,99,101,8\n')
compressed=bytearray(replay_header+replayed);struct.pack_into('<q',compressed,len(compressed)-4*56+40,3);replay.write_bytes(compressed)
r=subprocess.run(cmd+['--work',str(w/'compressed-close')],capture_output=True,text=True);assert r.returncode==0,r.stderr
assert json.loads((w/'compressed-close/repair.json').read_text())['native_compressed_minute_closes']==1
struct.pack_into('<q',compressed,len(compressed)-4*56+40,5);replay.write_bytes(compressed)
r=subprocess.run(cmd+['--work',str(w/'bad-volume-bridge')],capture_output=True,text=True);assert r.returncode!=0
print('Observed native minute-close compression accepted only with exact next-open/volume bridge')
m1.write_text(datetime.fromtimestamp(last,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,100,99,99,2\n'+datetime.fromtimestamp(last+840,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',99,102,99,101,8\n')
compressed=bytearray(replay_header+replayed);offset=len(compressed)-4*56;struct.pack_into('<d',compressed,offset+24,99.);struct.pack_into('<d',compressed,offset+32,99.);struct.pack_into('<q',compressed,offset+40,3);replay.write_bytes(compressed)
r=subprocess.run(cmd+['--work',str(w/'compressed-extreme')],capture_output=True,text=True);assert r.returncode==0,r.stderr
m1.write_text(datetime.fromtimestamp(last,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,100,100,100,1\n'+datetime.fromtimestamp(last+840,timezone.utc).strftime('%Y.%m.%d,%H:%M')+',100,102,99,101,9\n')
compressed=bytearray(replay_header+replayed);struct.pack_into('<q',compressed,len(compressed)-4*56+40,3);struct.pack_into('<i',compressed,len(compressed)-4*56+52,3);replay.write_bytes(compressed)
r=subprocess.run(cmd+['--work',str(w/'duplicate-open')],capture_output=True,text=True);assert r.returncode==0,r.stderr
print('Compressed closing extreme and duplicated minute open match the observed native representation')
struct.pack_into('<i',compressed,len(compressed)-4*56+52,2);replay.write_bytes(compressed)
r=subprocess.run(cmd+['--work',str(w/'duplicate-open-control')],capture_output=True,text=True);assert r.returncode==0,r.stderr
struct.pack_into('<i',compressed,len(compressed)-4*56+52,1);replay.write_bytes(compressed)
r=subprocess.run(cmd+['--work',str(w/'bad-duplicate-open-flag')],capture_output=True,text=True);assert r.returncode!=0
print('Native control/interpolation flags support a coalesced opening; unexplained skipped volume is rejected')
