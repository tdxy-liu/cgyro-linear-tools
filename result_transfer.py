"""Bounded disk-based extraction of computation results."""
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import uuid
import zipfile

MAX_EXPANDED = 2 * 1024**3
RESERVE = 64 * 1024**2


def require_space(folder, needed):
    if shutil.disk_usage(folder).free < needed + RESERVE:
        raise OSError('下载目录空间不足，请释放空间后重试。')


def extract_results(archive, downloads):
    downloads = Path(downloads)
    downloads.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        size = sum(item.file_size for item in entries)
        if size > MAX_EXPANDED or len(entries) > 40001:
            raise ValueError('下载结果超过批次大小限制。')
        seen = set()
        for item in entries:
            path = PurePosixPath(item.filename)
            if (not path.parts or path.is_absolute() or '..' in path.parts
                    or '\\' in item.filename or ':' in item.filename
                    or (item.external_attr >> 16) & 0o170000 == 0o120000
                    or item.filename.casefold() in seen):
                raise ValueError('下载压缩包含非法路径')
            seen.add(item.filename.casefold())
        require_space(downloads, size)
        with tempfile.TemporaryDirectory(prefix='extract-', dir=downloads) as temporary:
            stage = Path(temporary) / 'results'
            stage.mkdir()
            for item in entries:
                target = stage.joinpath(*PurePosixPath(item.filename).parts)
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(item) as src, target.open('wb') as dst:
                    shutil.copyfileobj(src, dst, length=1024**2)
            destination = downloads / uuid.uuid4().hex[:12]
            stage.rename(destination)
    return destination
