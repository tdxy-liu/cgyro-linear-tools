"""Record release dependency versions without exposing local paths or settings."""
import importlib.metadata
import platform
from pathlib import Path


def dependency_inventory():
    locked={}
    for line in (Path(__file__).parent/'constraints.txt').read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            name,version=line.split('==',1)
            locked[name]=version
    packages=[]
    for name,expected in locked.items():
        try:installed=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:installed=None
        packages.append(dict(name=name,locked=expected,installed=installed,matches=installed==expected))
    return dict(python=platform.python_version(),platform=platform.system(),
                lock_matches=all(p['matches'] for p in packages),packages=packages)
