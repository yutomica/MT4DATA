"""Regression checks for consolidated CSV cleanup and delta processing."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

script=(Path(__file__).resolve().parents[1]/'history_update'/'update_csv.py')
with tempfile.TemporaryDirectory(prefix='mt4data-csv-') as tmp:
    root=Path(tmp)
    six='2015.06.30 23:59,1,2,1,2,1\n2026.06.30 23:58,1,2,1,2,3\n2026.06.30 23:58,1,2,1,2,3\n'
    for columns in [6,7]:
        src=root/f'input-{columns}.csv';dst=root/f'clean-{columns}.csv'
        src.write_text(six if columns==6 else six.replace(' 23:',',23:'))
        result=subprocess.run([sys.executable,str(script),'--input',str(src),'-o',str(dst)],capture_output=True,text=True)
        assert result.returncode==0,result.stderr
        assert len(dst.read_text().splitlines())==1
        assert len(dst.read_text().strip().split(','))==columns
        again=subprocess.run([sys.executable,str(script),'--input',str(src),'-o',str(dst)],capture_output=True)
        assert again.returncode!=0
    old=root/'old.csv';old.write_text('2026.06.30 23:58,1,2,1,2,3\n')
    for mode in ['six','canonical','conflict','duplicate_conflict']:
        src=root/(mode+'.csv');out=root/mode
        data='2026.06.30 23:58,1,2,1,2,3\n2026.06.30 23:59,2,3,2,3,5\n'
        if mode=='canonical':data='time,open,high,low,close,volume\n2026-06-30 23:58:00,1,2,1,2,3\n2026-06-30 23:59:00,2,3,2,3,5\n'
        if mode=='conflict':data=data.replace('1,2,1,2,3','1,2,1,2,4')
        if mode=='duplicate_conflict':data+='2026.06.30 23:59,2,3,2,3,6\n'
        src.write_text(data)
        r=subprocess.run([sys.executable,str(script),'--existing',str(old),'--download',str(src),'--symbol','USDJPY','--boundary','2026-06-30 23:58:00','--out-dir',str(out)],capture_output=True,text=True)
        if 'conflict' in mode:
            assert r.returncode!=0
            assert not (out/'USDJPY_M1_cleaned.csv').exists()
        else:
            assert r.returncode==0,r.stderr
            assert json.loads((out/'manifest.json').read_text())['added_rows']==1
            assert (out/'USDJPY60.csv').read_text().strip()=='2026.06.30,23:00,1,3,1,3,8'
        assert old.read_text()=='2026.06.30 23:58,1,2,1,2,3\n'
print('CSV cleanup (6/7 columns), canonical merge, aggregation, conflict and overwrite refusal passed')
