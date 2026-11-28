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
    from desktop import Workbench
    app=Workbench();app.update()
    try:
        for tab in app.tabs.tabs():app.tabs.select(tab);app.update()
        app.tabs.select(app.h_tab);h=app.h_explorer
        h.prepared=prepared;h.display_options=dict(view='all',phase_lines=True,signed_scale='symlog')
        h.show(hview.figure(prepared,**h.display_options));app.update()
        assert h.canvas.get_tk_widget().winfo_width()>400
        h.fig.savefig(DATA/'H_four_panel.pdf',dpi=180);h.fig.savefig(DATA/'H_four_panel.png',dpi=130)
        h.source.set(str(source));h.frame.set('0');h.theta.set(str(ith));h.species.set('1')
        workspace=app.workspace_record();dump(DATA/'workspace.json',workspace)
        h.source.set('');app.restore_workspace(workspace)
        assert h.source.get()==str(source) and h.frame.get()=='0' and h.info is None
        app.geometry('1120x760');app.update()
        assert h.preview.winfo_width()>500
        # Programmatic geometry checks: action buttons remain inside the root.
        for child in app.h_tab.winfo_children():
            assert child.winfo_rooty()+child.winfo_height()<=app.winfo_rooty()+app.winfo_height()+3
        result=dict(native_slice_max_error=float(np.max(abs(d['response'][0]-expected))),
                    native_h=hreader.public_info(info),tabs=[app.tabs.tab(t,'text') for t in app.tabs.tabs()],
                    h_canvas=True,workspace_without_H_read=True,minimum_size=[1120,760],cache_bytes=hreader.CACHE.bytes)
        dump(DATA/'H_gui_passed.json',result);print(json.dumps(result,ensure_ascii=False))
    finally:app.close()

if __name__=='__main__':main()
