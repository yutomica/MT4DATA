import struct,subprocess,tempfile,hashlib,json,sys
from pathlib import Path
python=sys.executable
script=Path(__file__).resolve().parents[1]/'history_update'/'fxt_delta.py'
root=Path(tempfile.mkdtemp(prefix='fxt-delta-fixture-'))
base=1782774000
for mode in ['append','replace','warmup_bias','interrupted','bad_time','bad_overlap','no_change','cached','cache_changed']:
    d=root/mode;d.mkdir()
    for kind,bars in [('old',[base,base+3600]),('new',[base,base+3600,base+7200])]:
        if mode=='no_change':bars=[base,base+3600]
        header=bytearray(728);struct.pack_into('<i',header,0,405);header[196:202]=b'USDJPY'
        struct.pack_into('<5i',header,208,60,0,len(bars),bars[0],bars[-1]);struct.pack_into('<i',header,476,bars[-1]+3600)
        records=[]
        if mode=='warmup_bias':
            struct.pack_into('<i',header,216,len(bars)+2)
            records.append(struct.pack('<qddddqii',base-3600,1,1,1,1,1,base-7200,0))
        for t in bars:
            price=2.0 if mode=='bad_overlap' and kind=='new' and t==base+3600 else 1.0
            tm=t-60 if mode=='bad_time' and kind=='old' else t+60
            records.append(struct.pack('<qddddqii',t,price,price,price,price,1,tm,1))
        (d/(kind+'.fxt')).write_bytes(header+b''.join(records))
    before=(d/'old.fxt').read_bytes()
    cmd=[python,str(script),'prepare','--target',str(d/'old.fxt'),'--delta',str(d/'new.fxt'),'--work',str(d/'work')]
    if mode in ['cached','cache_changed']:
        subprocess.run([python,str(script),'inspect','--target',str(d/'old.fxt'),'--work',str(d/'inspection')],check=True,capture_output=True)
        cmd+=['--target-inspection',str(d/'inspection/inspection.json')]
        if mode=='cache_changed':
            changed=bytearray(before);struct.pack_into('<d',changed,728+8,2.)
            (d/'old.fxt').write_bytes(changed);before=bytes(changed)
    if mode=='replace':cmd+=['--replace-tail']
    r=subprocess.run(cmd,capture_output=True,text=True)
    if mode.startswith('bad') or mode in ['no_change','cache_changed']:
        assert r.returncode!=0,(mode,r.stdout)
        assert (d/'old.fxt').read_bytes()==before
        print(mode,'rejected without mutation');continue
    assert r.returncode==0,r.stderr
    if mode=='interrupted':
        manifest_path=d/'work/manifest.json'
        manifest=json.loads(manifest_path.read_text());manifest['status']='applying'
        manifest_path.write_text(json.dumps(manifest))
        (d/'old.fxt.delta-lock').write_text(str((d/'work').resolve()))
        with (d/'old.fxt').open('r+b') as f:
            f.seek(manifest['cut']);f.write((d/'work/append.bin').read_bytes()[:23])
        subprocess.run([python,str(script),'rollback','--work',str(d/'work')],check=True,capture_output=True)
        assert (d/'old.fxt').read_bytes()==before
        print(mode,'partial append exact rollback passed');continue
    subprocess.run([python,str(script),'apply','--work',str(d/'work')],check=True,capture_output=True)
    after=(d/'old.fxt').read_bytes()
    assert after[728:]==(d/'new.fxt').read_bytes()[728:]
    assert struct.unpack_from('<i',after,216)[0]==(5 if mode=='warmup_bias' else 3)
    r=subprocess.run([python,str(script),'apply','--work',str(d/'work')],capture_output=True)
    assert r.returncode!=0
    subprocess.run([python,str(script),'rollback','--work',str(d/'work')],check=True,capture_output=True)
    assert (d/'old.fxt').read_bytes()==before
    print(mode,'apply, double-apply refusal, exact rollback passed')
print(root)
