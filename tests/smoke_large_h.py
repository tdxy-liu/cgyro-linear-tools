"""Linux sparse-file regression: 9 GiB logical H, selected frame only.

Uses a private temporary directory on Linux /tmp; no large test data is shipped.
"""
import sys,os,json,shutil,tempfile,resource
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import REPO,DATA,dump
import hreader

def main():
    if os.name!='posix':raise SystemExit('Linux-only sparse-file test')
    source=REPO/'tmp/shenma_jet12x36_20261125/last_frames/8'
    ref=hreader.read_slice(source,species=[1]);count=2048
    with tempfile.TemporaryDirectory(prefix='cgyro-h-sparse-') as name:
        folder=Path(name)
        for p in source.iterdir():
            if p.name not in ('bin.cgyro.hb','bin.cgyro.phib','bin.cgyro.kxky_phi','out.cgyro.time') and p.is_file():shutil.copyfile(p,folder/p.name)
        np.savetxt(folder/'out.cgyro.time',np.arange(count)[:,None])
        for filename in ('bin.cgyro.hb','bin.cgyro.phib','bin.cgyro.kxky_phi'):
            raw=(source/filename).read_bytes()
            with (folder/filename).open('wb') as f:
                f.truncate(len(raw)*count);f.seek(len(raw)*(count-1));f.write(raw)
        hreader.CACHE.clear();before=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        got=hreader.read_slice(folder,frame=count-1,species=[1]);after=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        np.testing.assert_allclose(got['response'],ref['response'],rtol=0,atol=0)
        delta=(after-before)*1024;logical=(folder/'bin.cgyro.hb').stat().st_size
        assert logical>=8*1024**3 and delta<64*1024**2
        result=dict(logical_H_bytes=logical,peak_RSS_increase_bytes=delta,frames=count,
                    selected_frame=count-1,logical_slice_bytes=got['meta']['logical_slice_bytes'],max_error=0.)
        DATA.mkdir(parents=True,exist_ok=True);dump(DATA/'large_H_passed.json',result);print(json.dumps(result))

if __name__=='__main__':main()
