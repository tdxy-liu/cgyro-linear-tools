"""Build a portable source distribution without user results or environments."""
from pathlib import Path
import hashlib,json,tarfile,zipfile,io
from version import APP_ID,VERSION,MIN_PYTHON
from dependency_report import dependency_inventory

HERE=Path(__file__).resolve().parent
def build(destination,release_url=None):
    identity=json.loads((HERE/'release.json').read_text(encoding='utf-8'))
    if identity!=dict(app_id=APP_ID,version=VERSION,min_python=MIN_PYTHON):
        raise RuntimeError('Release identity mismatch')
    changelog=(HERE/'CHANGELOG.md').read_text(encoding='utf-8')
    heading='## '+VERSION+' — '
    if heading not in changelog:
        raise RuntimeError('Missing changelog entry for '+VERSION)
    notes=changelog.split(heading,1)[1].split('\n',1)[1].split('\n## ',1)[0].strip()
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
    dependencies=dependency_inventory()
    (destination/'dependencies.json').write_text(json.dumps(dependencies,indent=2),encoding='utf-8')
    if not dependencies['lock_matches']:
        raise RuntimeError('Release dependencies differ from constraints.txt; build in the locked environment')
    files=[p for p in HERE.rglob('*') if p.is_file() and not any(part in ('__pycache__','.venv','.runtime','offline-wheels','.pytest_cache','.git','dist','outputs') for part in p.relative_to(HERE).parts) and p.suffix not in ('.pyc','.pyo') and not p.is_relative_to(destination.resolve())]
    manifest=[]
    tarpath=destination/'CGYRO_Linear_Workbench_Linux.tar.gz'
    zippath=destination/'CGYRO_Linear_Workbench_Linux.zip'
    with tarfile.open(tarpath,'w:gz') as tar,zipfile.ZipFile(zippath,'w',zipfile.ZIP_DEFLATED) as zip:
        for p in sorted(files):
            name='cgyro_linear/'+p.relative_to(HERE).as_posix();raw=p.read_bytes()
            # Portable LF in our shell launchers; vendored sources remain byte-identical.
            if p.suffix=='.sh' and 'vendor' not in p.relative_to(HERE).parts:raw=raw.replace(b'\r\n',b'\n')
            info=tarfile.TarInfo(name);info.size=len(raw);info.mode=0o755 if p.suffix=='.sh' else 0o644
            tar.addfile(info,io.BytesIO(raw));zip.writestr(name,raw)
            manifest.append(dict(file=name,size=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
    (destination/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (destination/'SHA256SUMS').write_text('\n'.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name for p in (tarpath,zippath))+'\n')
    feed=dict(app_id=APP_ID,version=VERSION,min_python=MIN_PYTHON,size=zippath.stat().st_size,
              sha256=hashlib.sha256(zippath.read_bytes()).hexdigest(),
              url=(release_url or 'https://github.com/OWNER/REPOSITORY/releases/download/v'+VERSION).rstrip('/')+'/'+zippath.name,
              notes=notes)
    (destination/('linear-update.json' if release_url else 'linear-update.template.json')).write_text(json.dumps(feed,ensure_ascii=False,indent=2),encoding='utf-8')
    with tarfile.open(tarpath) as tar:
        if len(tar.getmembers())!=len(files):raise RuntimeError('Archive member count mismatch')
        for m in manifest:
            if hashlib.sha256(tar.extractfile(m['file']).read()).hexdigest()!=m['sha256']:
                raise RuntimeError('Archive checksum mismatch: '+m['file'])
    print(json.dumps(dict(files=len(files),archives=[dict(path=str(p),bytes=p.stat().st_size) for p in (tarpath,zippath)]),indent=2))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--destination',default=str(HERE.parents[1]/'outputs/cgyro_linear/release'));p.add_argument('--release-url',help='HTTPS release download base URL, including tag')
    args=p.parse_args()
    if args.release_url:
        from updates import https
        https(args.release_url)
    build(args.destination,args.release_url)
