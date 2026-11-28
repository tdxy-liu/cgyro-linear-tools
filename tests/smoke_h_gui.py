"""Real H stream / cached NPZ, canvas, workspace, and export integration QA."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from core import REPO,DATA,dump
import hreader,hview

def main():
    DATA.mkdir(parents=True,exist_ok=True)
    source=REPO/'tmp/shenma_jet12x36_20261125/last_frames/8'
    d=hreader.read_slice(source,-1,None,[1]);info=hreader.inspect(source)
    ne,nx,ns,nr,nth=info['shape'];ith=d['meta']['theta_index']
    # Independent eager calculation of this small one-frame fixture only.
    raw=np.fromfile(source/'bin.cgyro.hb','<c8').reshape(ne,nx,ns,nr,nth)
    phi=np.fromfile(source/'bin.cgyro.phib','<c16').reshape(nr,nth)*info['undo'][:,None]
    expected=np.einsum('exp,p->ex',raw[:,:,1,:,ith],info['undo'])/phi[:,ith].sum()
    np.testing.assert_allclose(d['response'][0],expected,rtol=2e-12,atol=1e-12)
    # Older downloads retain final midplane only; both representations still work.
    npz=REPO/'analysis/JET_T_EM8_KY03_NUEE_TRAP_4GRID_H_20261127/data/SCALE_TRAP_1__NE08_NXI16.npz'
    hview.describe(npz);single=hview.prepare(npz,0,0,1,256)
    hreader.export_slice(DATA/'cached_slice.npz',single['data']);hview.describe(DATA/'cached_slice.npz')
    prepared=hview.prepare(source,0,ith,1,512)
    font_path=os.environ.get('CGYRO_QA_FONT')
    if font_path:
        import matplotlib.font_manager as fm
        fm.fontManager.addfont(font_path)
        import plots
        plots.plt.rcParams['font.sans-serif']=['Noto Sans CJK JP','DejaVu Sans']
    from audit_workflow import main as audit
    sys.argv=[sys.argv[0],'--fixture',str(DATA/'cached_slice.npz'),'--output',str(DATA/'workflow-gui-qa'),'--screenshots']
    audit()

if __name__=='__main__':main()
