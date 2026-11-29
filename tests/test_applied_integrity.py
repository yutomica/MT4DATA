"""Recovery of finalizer evidence must still reject changed production bytes."""
import hashlib,json,struct,subprocess,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'history_update'))
from verify_applied_fxt import verify

with tempfile.TemporaryDirectory() as directory:
    root=Path(directory);script=(Path(__file__).resolve().parents[1]/'history_update'/'fxt_delta.py');base=1782774000
    for name,count in [('old',2),('new',3)]:
        header=bytearray(728);struct.pack_into('<i',header,0,405);header[196:202]=b'USDJPY'
        struct.pack_into('<5i',header,208,60,0,count,base,base+(count-1)*3600)
        body=b''.join(struct.pack('<qddddqii',base+i*3600,1.,1.,1.,1.,1,base+i*3600+1,1) for i in range(count))
        (root/(name+'.fxt')).write_bytes(header+body)
    work=root/'work';target=root/'old.fxt'
    subprocess.run([sys.executable,str(script),'prepare','--target',str(target),'--delta',str(root/'new.fxt'),'--work',str(work)],check=True,capture_output=True)
    subprocess.run([sys.executable,str(script),'apply','--work',str(work)],check=True,capture_output=True)
    manifest=work/'manifest.json';m=json.loads(manifest.read_text());m['status']='verified';m['after_sha256']=hashlib.sha256(target.read_bytes()).hexdigest()
    for key in ['retained_prefix_verified','append_verified','updated_header_verified']:m.pop(key)
    manifest.write_text(json.dumps(m));before=target.read_bytes();verify(work)
    assert target.read_bytes()==before
    restored=json.loads(manifest.read_text());assert all(restored[k] for k in ['retained_prefix_verified','append_verified','updated_header_verified'])
    for offset in [728+8,len(before)-40,220]:
        corrupt=bytearray(before);corrupt[offset]^=1;target.write_bytes(corrupt);saved=manifest.read_bytes()
        try:verify(work)
        except ValueError:pass
        else:raise AssertionError('Corruption accepted')
        assert manifest.read_bytes()==saved and target.read_bytes()==corrupt
    print('Reconstructed original/append/header/full hashes verified; altered bytes rejected without mutation')
