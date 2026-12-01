"""HTTPS release feed, streamed verification, side-by-side activation and rollback.

Only the launcher pointer is replaced. Source checkouts, environments, input files
and results are never overwritten. A SHA256 protects transfer integrity; trust in
the publisher comes from the explicitly configured HTTPS feed, not the hash.
"""
from __future__ import annotations
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import socket
import ssl
from urllib.error import HTTPError, URLError
import urllib.request
from urllib.parse import urlparse
import zipfile
from core import DATA, HERE, dump, read
from version import APP_ID, VERSION
from update_connection import UpdateOpener, UpdateConnectionError
DEFAULT_REPOSITORY = 'tdxy-liu/cgyro-linear-tools'

MAX_ARCHIVE = 128 * 1024**2
MAX_EXPANDED = 512 * 1024**2


class UpdateError(RuntimeError):
    """A safe UI message plus structured diagnostics without URL credentials."""
    MESSAGES = {
        'dns': '无法解析更新服务器或代理地址，请检查网络和代理设置。',
        'timeout': '连接更新服务器超时，请稍后重试。',
        'tls': '更新服务器证书校验失败，请检查系统时间和证书配置。',
        'rate_limit': '更新服务器请求过于频繁，请稍后重试。',
        'forbidden': '更新服务器拒绝访问，请检查发布源及网络访问权限。',
        'http': '更新服务器返回错误，请稍后重试。',
        'network': '无法连接更新服务器，请检查网络和代理设置。',
        'proxy': '无法建立更新代理连接，请检查“更新连接”中的地址或 SSH 设置。',
    }

    def __init__(self, code, host, stage, status=None):
        self.code, self.host, self.stage, self.status = code, host, stage, status
        super().__init__(self.MESSAGES[code] + '\n无法联网时，可使用“导入更新包”。')


def network_call(fn, url, stage):
    try:
        return fn()
    except (URLError, socket.gaierror, TimeoutError, ssl.SSLError, ConnectionError, UpdateConnectionError) as error:
        reason = error.reason if isinstance(error, URLError) else error
        status = error.code if isinstance(error, HTTPError) else None
        if status:
            limited=status==429 or (status==403 and error.headers and error.headers.get('X-RateLimit-Remaining')=='0')
            code = 'rate_limit' if limited else 'forbidden' if status==403 else 'http'
        elif isinstance(reason, UpdateConnectionError):
            code = 'proxy'
        elif isinstance(reason, socket.gaierror):
            code = 'dns'
        elif isinstance(reason, TimeoutError):
            code = 'timeout'
        elif isinstance(reason, ssl.SSLError):
            code = 'tls'
        else:
            code = 'network'
        failure = UpdateError(code, urlparse(url).hostname, stage, status)
        # Do not persist the exception string: proxy failures can contain credentials.
        try:
            dump(DATA/'updates/last_error.json', dict(code=code, host=failure.host,
                                                     stage=stage, http_status=status))
        except OSError:
            pass
        raise failure from None

def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d+\.\d+\.\d+', value):
        raise ValueError('版本必须是 major.minor.patch')
    return tuple(map(int, value.split('.')))

def https(url):
    p = urlparse(url)
    if p.scheme != 'https' or not p.hostname or p.username or p.password:
        raise ValueError('发布源及下载地址必须为 HTTPS，不能在 URL 中携带凭据')
    return url

class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        https(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def opener():
    return UpdateOpener(HTTPSOnly())

def get_json(url):
    req = urllib.request.Request(https(url), headers={'User-Agent':'CGYRO-Linear/'+VERSION, 'Accept':'application/json'})
    def fetch():
        with opener().open(req,timeout=20) as res:
            https(res.geturl())
            return res.read(2*1024**2+1)
    raw=network_call(fetch,url,'manifest')
    if len(raw)>2*1024**2: raise ValueError('发布清单过大')
    return json.loads(raw)

def validate_manifest(m):
    if m.get('app_id') != APP_ID: raise ValueError('此发布包不属于 CGYRO 线性工作台')
    version_tuple(m.get('version'))
    https(m['url'])
    if not re.fullmatch('[0-9a-f]{64}', m.get('sha256','')): raise ValueError('缺少有效 SHA256')
    if not isinstance(m.get('size'), int) or not 0 < m['size'] <= MAX_ARCHIVE: raise ValueError('包尺寸无效或超过 128 MiB')
    minimum = m.get('min_python','3.10')
    if not re.fullmatch(r'\d+\.\d+', minimum): raise ValueError('Python 版本格式无效')
    if sys.version_info[:2] < tuple(map(int, minimum.split('.'))): raise ValueError('此版本需要 Python '+minimum)
    return m

def config():
    path = DATA/'update_source.json'
    return read(path) if path.exists() else {'repository':DEFAULT_REPOSITORY, 'manifest_url':''}

def save_source(repository='', manifest_url=''):
    if repository and not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repository): raise ValueError('仓库填写 owner/repository')
    if manifest_url: https(manifest_url)
    dump(DATA/'update_source.json',dict(repository=repository, manifest_url=manifest_url))

def check(source=None):
    source = source or config()
    url = source.get('manifest_url','')
    if not url:
        repo = source.get('repository','')
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo): raise ValueError('请先配置本工具的发布仓库或 HTTPS 清单地址')
        release = get_json('https://api.github.com/repos/'+repo+'/releases/latest')
        assets = [a for a in release.get('assets',[]) if a['name']=='linear-update.json']
        if len(assets)!=1: raise ValueError('该 release 没有 linear-update.json；不能使用其他工具的安装包')
        url = assets[0]['browser_download_url']
    m = validate_manifest(get_json(url))
    return dict(m, available=version_tuple(m['version'])>version_tuple(VERSION), current=VERSION, feed_url=url)

def download(m, progress=lambda s:None):
    validate_manifest(m)
    root=DATA/'updates'; root.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='download-',suffix='.zip',dir=root);os.close(fd)
    path=Path(name);digest=hashlib.sha256();total=0
    try:
        req=urllib.request.Request(m['url'],headers={'User-Agent':'CGYRO-Linear/'+VERSION})
        def transfer():
            nonlocal total
            with opener().open(req,timeout=30) as res, path.open('wb') as f:
                https(res.geturl())
                while chunk:=res.read(1024**2):
                    total+=len(chunk)
                    if total>m['size']: raise ValueError('下载尺寸超出发布清单')
                    f.write(chunk);digest.update(chunk);progress(f'下载 {total/1024**2:.1f} / {m["size"]/1024**2:.1f} MiB')
        network_call(transfer,m['url'],'download')
        if total!=m['size'] or digest.hexdigest()!=m['sha256']: raise ValueError('下载校验失败')
        return path
    except BaseException:
        path.unlink(missing_ok=True);raise

def stage(archive, m, progress=lambda s:None):
    """Also used for an offline ZIP accompanied by its publisher manifest."""
    validate_manifest(m)
    archive=Path(archive)
    if archive.stat().st_size!=m['size']: raise ValueError('包尺寸与清单不同')
    digest=hashlib.sha256()
    with archive.open('rb') as f:
        while chunk:=f.read(1024**2):digest.update(chunk)
    if digest.hexdigest()!=m['sha256']: raise ValueError('包 SHA256 校验失败')
    root=DATA/'updates';root.mkdir(parents=True,exist_ok=True)
    target=root/'versions'/(m['version']+'-'+m['sha256'][:12]); target.parent.mkdir(exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='staging-',dir=root))
    try:
        with zipfile.ZipFile(archive) as z:
            infos=z.infolist();total=sum(i.file_size for i in infos);seen=set()
            if len(infos)>5000 or total>MAX_EXPANDED:raise ValueError('解压文件数或大小超限')
            for i in infos:
                p=PurePosixPath(i.filename)
                if (not p.parts or p.parts[0]!='cgyro_linear' or p.is_absolute() or '..' in p.parts
                    or '\\' in i.filename or ':' in i.filename or (i.external_attr>>16)&0o170000==0o120000
                    or any(part in ('.venv','__pycache__','.git') for part in p.parts)):
                    raise ValueError('包包含不允许的路径或链接')
                key=i.filename.casefold()
                if key in seen:raise ValueError('包中存在重复路径')
                seen.add(key)
            if target.exists():
                verify_existing(target,z,infos)
                validate_app(target,m)
                record=dict(path=str(target),version=m['version'],sha256=m['sha256'])
                dump(root/'staged.json',record)
                return record
            for i in infos:
                dest=temp.joinpath(*PurePosixPath(i.filename).parts)
                if i.is_dir():dest.mkdir(parents=True,exist_ok=True);continue
                dest.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as src,dest.open('wb') as dst:shutil.copyfileobj(src,dst,1024**2)
        app=temp/'cgyro_linear'
        progress('校验新版本依赖与代码')
        validate_app(app,m)
        app.rename(target)
        record=dict(path=str(target), version=m['version'], sha256=m['sha256'])
        dump(root/'staged.json',record)
        return record
    finally:
        if temp.resolve().is_relative_to(root.resolve()) and temp.name.startswith('staging-'):
            shutil.rmtree(temp)


def verify_existing(target,bundle,infos):
    if target.is_symlink() or target.resolve().parent!=(DATA/'updates/versions').resolve():
        raise ValueError('更新目录无效')
    expected={PurePosixPath(i.filename).relative_to('cgyro_linear').as_posix():i
              for i in infos if not i.is_dir()}
    actual=set()
    for path in target.rglob('*'):
        if path.is_symlink():raise ValueError('已准备的更新包含非法链接')
        if path.is_file() and '__pycache__' not in path.relative_to(target).parts:
            actual.add(path.relative_to(target).as_posix())
    if actual!=set(expected):raise ValueError('已准备的更新文件不完整或已变化')
    for relative,entry in expected.items():
        with (target/relative).open('rb') as local,bundle.open(entry) as source:
            while True:
                block=source.read(1024**2)
                if local.read(len(block) or 1)!=block:
                    raise ValueError('已准备的更新文件不完整或已变化')
                if not block:break


def _parse_numeric_version(raw: str) -> tuple[int, ...]:
    match = re.match(r'^\s*(\d+(?:\.\d+)*)', str(raw))
    if not match:
        return (0,)
    parts = [int(p) for p in match.group(1).split('.')]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _check_declarative_requirements(app: Path):
    req_file = app / 'requirements.txt'
    if not req_file.is_file():
        return
    missing = []
    for raw_line in req_file.read_text(encoding='utf-8').splitlines():
        line = raw_line.split('#', 1)[0].strip()
        if not line or line.startswith('-'):
            continue
        line = line.split(';', 1)[0].strip()
        if not line:
            continue
        m = re.match(r'^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?(.*)$', line)
        if not m:
            continue
        pkg, specs_raw = m.group(1), m.group(2).strip()
        try:
            installed_raw = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            missing.append(f'{line} (未安装)')
            continue
        if not specs_raw:
            continue
        installed = _parse_numeric_version(installed_raw)
        for spec in specs_raw.split(','):
            spec = spec.strip()
            if not spec:
                continue
            sm = re.match(r'^(>=|<=|==|<|>)\s*(.+)$', spec)
            if not sm:
                continue
            op, ver_raw = sm.group(1), sm.group(2)
            target = _parse_numeric_version(ver_raw)
            ok = (
                installed >= target if op == '>=' else
                installed <= target if op == '<=' else
                installed == target if op == '==' else
                installed < target if op == '<' else
                installed > target
            )
            if not ok:
                missing.append(f'{line} (当前: {installed_raw})')
                break
    if missing:
        raise ValueError('新版本依赖检查失败；原版本保持不变\n' + '\n'.join(missing))


def validate_app(app,manifest):
    identity=read(app/'release.json')
    if identity.get('app_id')!=APP_ID or identity.get('version')!=manifest['version']:
        raise ValueError('包内身份/版本与发布清单不一致')
    if not (app/'app.py').is_file() or not (app/'desktop.py').is_file():
        raise ValueError('发布包不完整')
    min_python = manifest.get('min_python') or identity.get('min_python')
    if min_python and sys.version_info[:3] < _parse_numeric_version(str(min_python)):
        raise ValueError(f'需要 Python {min_python} 或更高版本')
    _check_declarative_requirements(app)
    for file in app.rglob('*.py'):
        compile(file.read_bytes(), str(file), 'exec')

def install(m,progress=lambda s:None):
    p=download(m,progress)
    try:return stage(p,m,progress)
    finally:p.unlink(missing_ok=True)

def _validated_path(record):
    p=Path(record['path']).resolve();root=(DATA/'updates/versions').resolve()
    if not p.is_relative_to(root) or not (p/'app.py').is_file():raise ValueError('更新目录无效')
    identity=read(p/'release.json')
    if identity.get('app_id')!=APP_ID or identity.get('version')!=record['version']:raise ValueError('更新版本身份不匹配')
    return p

def activate():
    root=DATA/'updates';record=read(root/'staged.json');_validated_path(record)
    old=read(root/'active.json') if (root/'active.json').exists() else None
    if old and old['path']==record['path']:raise ValueError('此版本已启用，无需重复操作')
    dump(root/'active.json',dict(**record,previous=old))
    return record

def rollback():
    f=DATA/'updates/active.json'
    if not f.exists():raise ValueError('当前启动的是原始安装，没有已激活更新')
    previous=read(f).get('previous')
    if previous:
        _validated_path(previous);dump(f,previous)
    else:f.unlink()
    return previous or {'version':'原始安装'}

def launch_active():
    """Called before importing the GUI. --original always bypasses updates."""
    if '--original' in sys.argv or os.environ.get('CGYRO_UPDATE_HANDOFF'):return
    f=DATA/'updates/active.json'
    if not f.exists():return
    try:p=_validated_path(read(f))
    except Exception as e:
        print('更新不可用，启动原始安装：'+str(e),file=sys.stderr);return
    if p==HERE:return
    env=dict(os.environ,CGYRO_UPDATE_HANDOFF='1',CGYRO_WORKBENCH_HOME=str(DATA))
    code=subprocess.call([sys.executable,str(p/'app.py'),*sys.argv[1:]],env=env)
    if code:
        print('更新启动失败，返回原始安装；可在更新页回退。',file=sys.stderr)
        return
    raise SystemExit(code)
