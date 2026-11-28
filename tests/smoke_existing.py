"""End-to-end native/NPZ and PDF check using existing local runs, no remote calls."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1';os.environ['OMP_NUM_THREADS']='1'
import sys,json
from pathlib import Path
from zipfile import ZipFile
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core
from diagnostics import load_result
from plots import report

def main():
    campaign=core.REPO/'analysis/JET_T_EM8_KY03_NUEE_TRAP_4GRID_H_20261127'
    core.import_results(str(campaign/'data'))
    rows=[r for r in core.inventory() if 'SCALE_TRAP_1__' in r['source'] and Path(r['source']).parent==campaign/'data']
    assert len(rows)==4
    result=report(rows,dict(kinds=['frequency','time','velocity'],axis='KY',start=20))
    print('REPORT',json.dumps(result,ensure_ascii=False),flush=True)
    dest=core.DATA/'qa_native_baseline';dest.mkdir(exist_ok=True)
    prefix='SCALE_TRAP_1/NE08_NXI16/'
    with ZipFile(campaign/'native_final_midplanes.zip') as z:
        for name in z.namelist():
            if name.startswith(prefix): (dest/name[len(prefix):]).write_bytes(z.read(name))
    with ZipFile(campaign/'dmd/potential_histories.zip') as z:
        (dest/'bin.cgyro.phib').write_bytes(z.read(prefix+'bin.cgyro.phib'))
    native=load_result(dest/'out.cgyro.freq');old=load_result(campaign/'data/SCALE_TRAP_1__NE08_NXI16.npz')
    np.testing.assert_allclose(native['response'],old['response'],rtol=2e-12,atol=1e-12)
    from diagnostics import summarize
    row=summarize(native);row.update(source=str(dest/'out.cgyro.freq'),id='qa_native_baseline')
    result2=report([row],dict(kinds=['dmd'],rank=2,start=200,train_fraction=.75))
    print('DMD',json.dumps(result2,ensure_ascii=False),flush=True)
    core.dump(core.DATA/'qa_smoke.json',dict(native_response_matches=True,report=result,dmd_report=result2))

if __name__=='__main__':main()
