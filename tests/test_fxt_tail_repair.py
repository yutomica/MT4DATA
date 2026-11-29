"""Final-bar replacement regression: rejection, recovery, byte scope and length."""
import hashlib,json,struct,subprocess,sys,tempfile
from pathlib import Path
w=Path(tempfile.mkdtemp(prefix='fxt-time-repair-'));engine=(Path(__file__).resolve().parents[1]/'history_update'/'repair_fxt_tail.py')
header=bytearray(728);struct.pack_into('<i',header,0,405);header[196:202]=b'EURJPY';struct.pack_into('<5i',header,208,15,0,2,1800,2700)
previous=struct.pack('<qddddqIi',1800,1.,1.,1.,1.,1,1800,1)
bad=struct.pack('<qddddqIi',2700,1.,1.,1.,1.,1,100,1)
good=struct.pack('<qddddqIi',2700,1.,1.,1.,1.,1,2700,1)
original=bytes(header)+previous+bad;fixed=bytes(header)+previous+good
for scenario in ['repair','shorter','verified_rollback','bad_price','bad_time','bad_overlap','interrupt']:
    case=w/scenario;case.mkdir();target=case/'original.fxt';target.write_bytes(original)
    case_original=original
    if scenario=='shorter':
        case_original=original+bad;target.write_bytes(case_original)
    candidate=bytearray(fixed)
    if scenario=='bad_price':struct.pack_into('<d',candidate,728+56+8,1.1)
    if scenario=='bad_time':struct.pack_into('<I',candidate,728+56+48,10)
    if scenario=='bad_overlap':struct.pack_into('<q',candidate,728+40,2)
    (case/'candidate.fxt').write_bytes(candidate)
    info={'path':str(target),'header':bytes(header).hex(),'symbol':'EURJPY','period':15,'last':2700,'size':len(case_original),'sha256':hashlib.sha256(case_original).hexdigest()}
    (case/'info.json').write_text(json.dumps(info));tx=case/'tx'
    r=subprocess.run([sys.executable,str(engine),'prepare','--original-info',str(case/'info.json'),'--candidate',str(case/'candidate.fxt'),'--work',str(tx)],capture_output=True,text=True)
    if scenario.startswith('bad_'):
        assert r.returncode!=0 and target.read_bytes()==original
        print(scenario,'rejected without mutation');continue
    assert r.returncode==0,r.stderr
    if scenario=='interrupt':
        m=json.loads((tx/'manifest.json').read_text());m['status']='applying';(tx/'manifest.json').write_text(json.dumps(m))
        target.with_name(target.name+'.repair-lock').write_text(str(tx.resolve()))
        with target.open('r+b') as f:f.seek(728+56);f.write(good[:50])
    else:
        r=subprocess.run([sys.executable,str(engine),'apply','--work',str(tx)],capture_output=True,text=True)
        assert r.returncode==0,r.stderr
        assert target.read_bytes()==fixed
        changed=[i for i,(x,y) in enumerate(zip(original,fixed)) if x!=y]
        assert all(728+56+48<=i<728+56+52 for i in changed)
        r=subprocess.run([sys.executable,str(engine),'apply','--work',str(tx)],capture_output=True,text=True)
        assert r.returncode!=0 and target.read_bytes()==fixed
        if scenario=='verified_rollback':
            m=json.loads((tx/'manifest.json').read_text());m['status']='verified';(tx/'manifest.json').write_text(json.dumps(m))
            target.with_name(target.name+'.repair-lock').unlink()
    r=subprocess.run([sys.executable,str(engine),'rollback','--work',str(tx)],capture_output=True,text=True)
    assert r.returncode==0,r.stderr
    assert target.read_bytes()==case_original
    if scenario=='repair':
        r=subprocess.run([sys.executable,str(engine),'apply','--work',str(tx)],capture_output=True,text=True)
        assert r.returncode==0 and target.read_bytes()==fixed,r.stderr
        r=subprocess.run([sys.executable,str(engine),'rollback','--work',str(tx)],capture_output=True,text=True)
        assert r.returncode==0 and target.read_bytes()==case_original,r.stderr
        print('restored transaction safely reapplied and rolled back')
    print(scenario,'exact restoration passed')
print(w)
