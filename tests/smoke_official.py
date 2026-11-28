"""Run genuine bundled GACODE tools on read-only local scientific outputs."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
import sys,json,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core import REPO,DATA,dump
from official import execute

def fingerprints(path):
    return {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in path.iterdir() if f.is_file()}

def main():
    source=REPO/'analysis/omfit_velocity_scan_nth32_20260929/reader_snapshot'
    before=fingerprints(source)
    results=[]
    for types,utility in [(['freq','ky_freq','ball','geo','error','flux'],None),([], 'mpi'),([], 'read_data'),([], 'parse'),([], 'flux_dump'),([], 'ky_flux_dump'),([], 'cgyro_json')]:
        r=execute(source,types,{},utility);results.append(r)
        print(json.dumps(dict(tool=utility or types,pages=r['pages'],warnings=r['warnings'],exports=r['exports'],output=r['output']),ensure_ascii=False),flush=True)
    assert fingerprints(source)==before,'Official tool altered source run'
    hsource=REPO/'tmp/shenma_jet12x36_20261125/last_frames/8'
    hb=fingerprints(hsource)
    r=execute(hsource,['ball','hball','hb','hbcut','geo'],{'norm':'elec','ie':3});results.append(r)
    print(json.dumps(dict(tool='H',pages=r['pages'],warnings=r['warnings'],output=r['output']),ensure_ascii=False),flush=True)
    assert fingerprints(hsource)==hb
    nonlinear=REPO/'analysis/jet96482_fast_fuel_rotation_20261123/nonlinear_review_20261128/raw/0.5'
    r=execute(nonlinear,['ky_flux','ky_phi','kx_phi','kxky_phi','poly_phi','phi'],{});results.append(r)
    print(json.dumps(dict(tool='spectra',pages=r['pages'],warnings=r['warnings'],output=r['output']),ensure_ascii=False),flush=True)
    unavailable=execute(source,['ky_flux'],{})
    assert unavailable['pages']==0 and 'single mode' in unavailable['warnings'][0]
    dump(DATA/'qa_official.json',results)
    assert not any(r['warnings'] for r in results), 'Inspect qa_official.json'

if __name__=='__main__':main()
