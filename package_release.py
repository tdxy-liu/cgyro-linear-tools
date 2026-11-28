"""Build a portable source distribution without user results or environments."""
from pathlib import Path
import hashlib,json,tarfile,zipfile,io
from version import APP_ID,VERSION,MIN_PYTHON

HERE=Path(__file__).resolve().parent
def build(destination,release_url=None):
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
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
    identity=json.loads((HERE/'release.json').read_text())
    assert identity==dict(app_id=APP_ID,version=VERSION,min_python=MIN_PYTHON)
    feed=dict(app_id=APP_ID,version=VERSION,min_python=MIN_PYTHON,size=zippath.stat().st_size,
              sha256=hashlib.sha256(zippath.read_bytes()).hexdigest(),
              url=(release_url or 'https://github.com/OWNER/REPOSITORY/releases/download/v'+VERSION).rstrip('/')+'/'+zippath.name,
              notes='参考 CGYRO_TGLF_scan 1.24.73 重做扫描参数：KY 列表/线性/对数范围，0–3 个独立参数轴、同轴联动、范围/原值倍数/沿用输入，可搜索的固定参数、组合预览及配置保存。启动和读取数据均不自动勾选绘图项。')
    (destination/('linear-update.json' if release_url else 'linear-update.template.json')).write_text(json.dumps(feed,ensure_ascii=False,indent=2),encoding='utf-8')
    with tarfile.open(tarpath) as tar:
        assert len(tar.getmembers())==len(files)
        for m in manifest:assert hashlib.sha256(tar.extractfile(m['file']).read()).hexdigest()==m['sha256']
    print(json.dumps(dict(files=len(files),archives=[dict(path=str(p),bytes=p.stat().st_size) for p in (tarpath,zippath)]),indent=2))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--destination',default=str(HERE.parents[1]/'outputs/cgyro_linear/release'));p.add_argument('--release-url',help='HTTPS release download base URL, including tag')
    args=p.parse_args()
    if args.release_url:
        from updates import https
        https(args.release_url)
    build(args.destination,args.release_url)
