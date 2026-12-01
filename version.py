"""Release identity: deliberately different from the nonlinear and OMFIT tools."""
import json
from pathlib import Path

APP_ID = 'org.cgyro.linear-workbench'
_release = json.loads(Path(__file__).with_name('release.json').read_text(encoding='utf-8'))
if _release['app_id'] != APP_ID:
    raise ValueError('Release application identity mismatch')
VERSION = _release['version']
MIN_PYTHON = _release['min_python']
