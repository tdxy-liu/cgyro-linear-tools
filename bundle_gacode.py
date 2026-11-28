"""Bundle repository GACODE Python tools unchanged, with provenance and license."""
from pathlib import Path
import hashlib
import json
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]

def main():
    dest=HERE/'vendor/gacode';files=[]
    files += list((ROOT/'cgyro/bin').glob('*'))
    files += list((ROOT/'f2py/pygacode').glob('*.py'))
    files += list((ROOT/'f2py/pygacode/cgyro').glob('*.py'))
    files += [p for p in (ROOT/'cgyro/tools/input').rglob('*') if p.is_file() and p.name.startswith('input.')]
    files += [ROOT/'LICENSE']
    manifest=[]
    for source in files:
        if not source.is_file() or source.suffix=='.pyc':continue
        relative=source.relative_to(ROOT);target=dest/relative;target.parent.mkdir(parents=True,exist_ok=True)
        raw=source.read_bytes();target.write_bytes(raw)
        manifest.append(dict(file=relative.as_posix(),sha256=hashlib.sha256(raw).hexdigest()))
    (dest/'provenance.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(f'Bundled {len(manifest)} source files from the current GACODE checkout; repository extensions are retained.')

if __name__=='__main__':main()
