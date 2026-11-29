"""Unknown corruption must not trigger a native replay or alter the input."""
import hashlib,json,struct,subprocess,sys,tempfile
from pathlib import Path
w=Path(tempfile.mkdtemp(prefix='ensure-fxt-'));base=1782774000
header=bytearray(728);struct.pack_into('<i',header,0,405);header[196:202]=b'USDJPY';struct.pack_into('<5i',header,208,60,0,2,base,base+3600)
for mode in ['valid','bad-prefix','mixed-tail']:
    first_time=base-1 if mode=='bad-prefix' else base+60
    body=struct.pack('<qddddqIi',base,1.,1.,1.,1.,1,first_time,1)+struct.pack('<qddddqIi',base+3600,1.,1.,1.,1.,1,base+3660,1)
    if mode=='mixed-tail':body+=struct.pack('<qddddqIi',base+3600,1.,1.,1.,1.,2,1234,1)
    target=w/(mode+'.fxt');target.write_bytes(header+body);before=hashlib.sha256(target.read_bytes()).hexdigest()
    cmd=[sys.executable,str((Path(__file__).resolve().parents[1]/'history_update'/'ensure_generated_fxt.py')),'--candidate',str(target),'--csv-root',str(w/'unused'),'--inspection-dir',str(w/'unused'),'--cache',str(w/'must-not-create'),'--work',str(w/mode)]
    r=subprocess.run(cmd,capture_output=True,text=True)
    if mode=='valid':assert r.returncode==0 and json.loads((w/mode/'complete.json').read_text())['status']=='valid_native',r.stderr
    else:assert r.returncode!=0 and 'Failure is not confined to final bar' in r.stderr,r.stderr
    assert not (w/'must-not-create').exists() and hashlib.sha256(target.read_bytes()).hexdigest()==before
print('Valid staging accepted; earlier/mixed corruption rejected before native replay; inputs unchanged')
