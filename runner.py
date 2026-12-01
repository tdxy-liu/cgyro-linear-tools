"""Executed once per Slurm array task; never reuses an existing run directory."""
import hashlib, json, os, subprocess
from pathlib import Path
root = Path(os.environ['SLURM_SUBMIT_DIR'])
m = json.loads((root / 'manifest.json').read_text())
case = m['cases'][int(os.environ['SLURM_ARRAY_TASK_ID'])]
job = os.environ['SLURM_ARRAY_JOB_ID']
restart = int(os.environ.get('SLURM_RESTART_COUNT', '0'))
if restart:
    job += '-r' + str(restart)
run = root / 'runs' / job / case['id']
run.parent.mkdir(parents=True, exist_ok=True)
run.mkdir()
inp = (root / case['id'] / 'input.cgyro').read_bytes()
if not hashlib.sha256(inp).hexdigest() == case['input_sha256']:
    raise RuntimeError('Input or parser checksum mismatch; rerun preflight')
(run / 'input.cgyro').write_bytes(inp)
for item in m.get('auxiliary', []):
    content = (root / 'auxiliary' / item['name']).read_bytes()
    if not hashlib.sha256(content).hexdigest() == item['sha256']:
        raise RuntimeError('Input or parser checksum mismatch; rerun preflight')
    (run / item['name']).write_bytes(content)
gacode = Path(os.environ['GACODE_ROOT'])
exe = gacode / 'cgyro/src/cgyro'
exe_sha = hashlib.sha256(exe.read_bytes()).hexdigest()
audit = json.loads((root / 'preflight.json').read_text())
if not exe_sha == audit['exe_sha256']:
    raise RuntimeError('CGYRO executable changed after preflight')
if not hashlib.sha256((gacode / 'cgyro/bin/cgyro_parse.py').read_bytes()).hexdigest() == m['parser_sha256']:
    raise RuntimeError('Input or parser checksum mismatch; rerun preflight')
(run / 'hashes.txt').write_text(case['input_sha256'] + '  input.cgyro\n' + exe_sha + '  cgyro\n')
status = subprocess.run([str(gacode / 'cgyro/bin/cgyro'), '-e', '.', '-n', '1', '-nomp', os.environ['OMP_NUM_THREADS']], cwd=str(run))
if status.returncode:
    raise SystemExit(status.returncode)
info = (run / 'out.cgyro.info').read_text()
if 'EXIT: (CGYRO) Linear converged' not in info and 'EXIT: (CGYRO) Linear terminated at max time' not in info:
    raise SystemExit('CGYRO did not report a normal linear exit')
if not (run / 'out.cgyro.freq').stat().st_size:
    raise SystemExit('Missing frequencies')
