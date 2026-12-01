"""Stdlib-only remote operations. PAYLOAD is prepended by the local transport."""
import base64, hashlib, json, os, re, shlex, struct, subprocess, sys, zipfile
from pathlib import Path
import datetime
import getpass
import time
CHUNK = 1024 ** 2
MAX_DOWNLOAD = 2 * 1024 ** 3

def config(path):
    return {k: float(v.replace('D', 'e').replace('d', 'e')) for v, k in (line.split() for line in path.read_text().splitlines() if line.strip())}

def output(obj):
    print(json.dumps(obj))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def saved(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, indent=2))
    tmp.replace(path)

def load_environment(script):
    """Keep the working interpreter when module purge removes Python from PATH."""
    python = str(Path(sys.executable).absolute())
    command = 'if ! type module >/dev/null 2>&1; then\n    for init in /etc/profile.d/add_modulefiles.sh /etc/profile.d/modules.sh /usr/share/Modules/init/bash; do\n        if [ -r "$init" ]; then source "$init"; break; fi\n    done\nfi\nsource ' + shlex.quote(script) + ' || exit $?\n' + shlex.quote(python) + ' -c ' + shlex.quote('import os,json; print(json.dumps(dict(os.environ)))')
    result = subprocess.run(['bash', '-lc', command], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError('Environment setup failed (exit ' + str(result.returncode) + '):\n' + result.stderr.strip())
    try:
        env = json.loads(result.stdout.strip().splitlines()[-1])
        if not env.get('GACODE_ROOT'):
            raise ValueError('GACODE_ROOT is unset')
    except (ValueError, IndexError, AttributeError) as error:
        raise RuntimeError('Environment setup did not return a valid GACODE_ROOT') from error
    env['PATH'] = str(Path(python).parent) + os.pathsep + env.get('PATH', '')
    return (env, python)

def install_preflight_files(root, p):
    for name, encoded in p['files'].items():
        f = (root / name).resolve()
        if root.resolve() not in f.parents:
            raise RuntimeError('Preflight path escapes the project directory')
        b = base64.b64decode(encoded)
        if f.exists():
            if name == 'manifest.json':
                old = json.loads(f.read_text())
                new = json.loads(b)
                for k in ('cases', 'resources', 'parser_sha256', 'environment', 'auxiliary'):
                    if old.get(k) != new.get(k):
                        raise RuntimeError('Remote plan differs')
            elif f.read_bytes() != b:
                allowed = p.get('replace_scripts', {}).get(name, [])
                if not (name == 'submit.sbatch' and sha(f) in allowed):
                    raise RuntimeError('Remote file differs: ' + name)
                if any(((root / n).exists() for n in ('receipt.json', 'submit_intent.json'))):
                    raise RuntimeError('Cannot replace a submitted launch script')
                backup = root / 'script-backups' / ('submit-' + sha(f) + '.sbatch')
                backup.parent.mkdir(exist_ok=True)
                backup.write_bytes(f.read_bytes())
                tmp = f.with_suffix('.tmp')
                tmp.write_bytes(b)
                tmp.replace(f)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b)

def latest_run(root, job, case):
    candidates = [(0, root / 'runs' / job / case)]
    for p in (root / 'runs').glob(job + '-r*'):
        suffix = p.name[len(job) + 2:]
        if suffix.isdigit() and (p / case).is_dir():
            candidates.append((int(suffix), p / case))
    return max(candidates, key=lambda x: x[0])[1]

def recover_receipt(root, manifest, slurm):
    """Match both unique project job name and working directory; never resubmit."""
    intent_path = root / 'submit_intent.json'
    if not intent_path.exists():
        return {}
    intent = json.loads(intent_path.read_text())
    started = intent.get('started_at', time.time() - 7 * 86400)
    since = datetime.datetime.fromtimestamp(started - 300).strftime('%Y-%m-%dT%H:%M:%S')
    name = 'CGYRO-' + manifest['id']
    commands = [[str(slurm / 'squeue'), '--noheader', '--user', getpass.getuser(), '--name', name, '--format=%i|%j|%Z'], [str(slurm / 'sacct'), '-X', '--noheader', '--parsable2', '--user', getpass.getuser(), '--name', name, '--starttime', since, '--format=JobID,JobName%100,WorkDir%4096']]
    matches = set()
    errors = []
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        if result.returncode:
            errors.append(result.stderr.strip())
            continue
        for line in result.stdout.splitlines():
            parts = line.split('|')
            if len(parts) < 3 or parts[1].strip() != name:
                continue
            job = re.fullmatch('([0-9]+)(?:_[0-9\\[\\],%\\-]+)?', parts[0].strip())
            if job and Path(parts[2].strip()).resolve() == root.resolve():
                matches.add(job[1])
    if len(matches) == 1:
        receipt = dict(job_id=matches.pop(), root=str(root), case_count=len(manifest['cases']))
        saved(root / 'receipt.json', receipt)
        return receipt
    saved(root / 'reconciliation.json', dict(candidates=sorted(matches), errors=errors, checked_at=time.time()))
    return {}

def diagnostic_entries(run, prefix):
    cfg = config(run / 'input.cgyro.gen')
    ne, nx, ns, nr, nth = [int(cfg[k]) for k in ('N_ENERGY', 'N_XI', 'N_SPECIES', 'N_RADIAL', 'N_THETA')]
    if min(ne, nx, ns, nr, nth) <= 0 or not (cfg['N_TOROIDAL'] == 1 and cfg['THETA_PLOT'] == nth and (cfg['HIPREC_FLAG'] == 1) and (cfg['VELOCITY_ORDER'] == 1)):
        raise ValueError('Unsupported diagnostic layout')
    with (run / 'out.cgyro.time').open() as stream:
        nt = sum((bool(line.strip()) for line in stream))
    if nt < 1 or 'EXIT: (CGYRO) Linear' not in (run / 'out.cgyro.info').read_text():
        raise ValueError('Diagnostic output is not complete')
    entries = []
    for name in ('bin.cgyro.phib', 'bin.cgyro.aparb', 'bin.cgyro.bparb', 'bin.cgyro.kxky_phi'):
        file = run / name
        if not file.exists():
            continue
        frame = nr * nth * 16
        if file.stat().st_size != nt * frame:
            raise ValueError(name + ': field/time frame count mismatch')
        entries.append((file, prefix + name + '.final', frame, file.stat().st_size - frame, 0))
        if name != 'bin.cgyro.kxky_phi':
            if file.stat().st_size > 256 * CHUNK:
                raise ValueError('Potential history >256MiB; download separately')
            entries.append((file, prefix + name, file.stat().st_size, 0, 0))
    file = run / 'bin.cgyro.hb'
    if file.exists():
        frame = ne * nx * ns * nr * nth * 8
        if file.stat().st_size != nt * frame:
            raise ValueError('H/time frame count mismatch')
        with (run / 'bin.cgyro.geo').open('rb') as stream:
            theta = struct.unpack('<' + 'd' * nth, stream.read(nth * 8))
        ith = min(range(nth), key=lambda j: abs(theta[j]))
        entries.append((file, prefix + 'hb_midplane_final.c8', ne * nx * ns * nr * 8, file.stat().st_size - frame + ith * 8, nth * 8))
    return entries

def download_plan(root, manifest, job, diagnostics, limit=MAX_DOWNLOAD):
    entries, errors = ([], [])
    scalar_names = ('input.cgyro', 'input.cgyro.gen', 'out.cgyro.time', 'out.cgyro.freq', 'out.cgyro.info', 'out.cgyro.grids', 'out.cgyro.egrid', 'out.cgyro.equilibrium', 'out.cgyro.units', 'out.cgyro.version', 'bin.cgyro.geo', 'bin.cgyro.ky_flux', 'out.cgyro.ky_flux', 'hashes.txt')
    for case in manifest['cases']:
        run = latest_run(root, job, case['id'])
        if not (run / 'out.cgyro.freq').exists():
            errors.append(dict(case=case['id'], error='频率输出尚不存在'))
            continue
        prefix = case['id'] + '/'
        for name in scalar_names:
            file = run / name
            if file.exists():
                entries.append((file, prefix + name, file.stat().st_size, 0, 0))
        if diagnostics:
            try:
                entries.extend(diagnostic_entries(run, prefix))
            except (OSError, ValueError, KeyError, struct.error) as error:
                errors.append(dict(case=case['id'], error=str(error)))
    total = sum((entry[2] for entry in entries))
    if total > limit or len(entries) > 40000:
        raise ValueError('Download exceeds the 2 GiB batch limit; select fewer cases or disable diagnostics')
    return (entries, dict(job=job, diagnostic_errors=errors, expanded_bytes=total))

def write_entry(archive, entry):
    file, name, size, offset, stride = entry
    with file.open('rb') as src, archive.open(name, 'w', force_zip64=True) as dst:
        src.seek(offset)
        if stride:
            remaining = size // 8
            while remaining:
                count = min(remaining, max(1, CHUNK // stride))
                raw = src.read((count - 1) * stride + 8)
                if len(raw) != (count - 1) * stride + 8:
                    raise ValueError('H snapshot changed during download')
                dst.write(b''.join((raw[j:j + 8] for j in range(0, len(raw), stride))))
                src.seek(stride - 8, 1)
                remaining -= count
        else:
            remaining = size
            while remaining:
                block = src.read(min(CHUNK, remaining))
                if not block:
                    raise ValueError('Output changed during download: ' + name)
                dst.write(block)
                remaining -= len(block)

def stream_download(root, manifest, job, diagnostics):
    entries, audit = download_plan(root, manifest, job, diagnostics)
    with zipfile.ZipFile(sys.stdout.buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for entry in entries:
            write_entry(archive, entry)
        archive.writestr('download_audit.json', json.dumps(audit))

def update_resources(root, m, p, slurm):
    if not (m['status'] in ('prepared', 'validated') and (not m.get('job_id'))):
        raise RuntimeError('Cannot change submitted project resources')
    if not root.exists():
        output(dict(updated=True))
        return
    if any(((root / n).exists() for n in ('receipt.json', 'submit_intent.json'))):
        raise RuntimeError('Cannot change submitted project resources')
    current = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    if not (current.get('status') != 'submitted' and (not current.get('job_id'))):
        raise RuntimeError('Cannot change submitted project resources')
    for key in ('cases', 'parser_sha256', 'environment', 'auxiliary'):
        if current.get(key) != m.get(key):
            raise RuntimeError('Remote plan differs')
    if current['resources'] not in (m['resources'], p['resources']):
        raise RuntimeError('Remote resources changed; refresh the project')
    script = root / 'submit.sbatch'
    new = p['script'].encode('utf-8')
    if sha(script) not in (p['previous_script_sha256'], hashlib.sha256(new).hexdigest()):
        raise RuntimeError('Remote file differs: submit.sbatch')
    backup = root / 'resource-backups' / p['previous_script_sha256']
    backup.mkdir(parents=True, exist_ok=True)
    for name in ('manifest.json', 'submit.sbatch'):
        if not (backup / name).exists():
            (backup / name).write_bytes((root / name).read_bytes())
    for name in ('preflight.json', 'preflight_python', 'preflight_error.json'):
        (root / name).unlink(missing_ok=True)
    current.update(resources=p['resources'], status='prepared')
    saved(root / 'manifest.json', current)
    temp = script.with_suffix('.tmp')
    temp.write_bytes(new)
    temp.replace(script)
    output(dict(updated=True))

def submission_environment():
    # Parent desktop sessions can export sbatch overrides. The resource form
    # must have the same meaning for test-only and the actual submission.
    return {k:v for k,v in os.environ.items() if k not in ('SBATCH_MEM_PER_CPU','SBATCH_MEM_PER_NODE','SBATCH_MEM_PER_GPU')}


def preflight(root, m, p, slurm):
    root.mkdir(parents=True, exist_ok=True)
    install_preflight_files(root, p)
    env, python = load_environment(m['environment'])
    gacode = Path(env['GACODE_ROOT'])
    if sha(gacode / 'cgyro/bin/cgyro_parse.py') != m['parser_sha256']:
        raise RuntimeError('Installed parser differs from reviewed local parser')
    checked = []
    for c in m['cases']:
        d = root / c['id']
        if sha(d / 'input.cgyro') != c['input_sha256']:
            raise RuntimeError('Input checksum mismatch: '+c['id'])
        r = subprocess.run([python, str(gacode / 'cgyro/bin/cgyro_parse.py')], cwd=str(d), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        if r.returncode:
            raise RuntimeError(r.stdout + r.stderr)
        if config(d / 'input.cgyro.gen') != c['config']:
            raise RuntimeError('Parsed configuration mismatch: ' + c['id'])
        checked.append(c['id'])
    subprocess.run(['bash', '-n', str(root / 'submit.sbatch')], check=True)
    test = subprocess.run([str(slurm / 'sbatch'), '--test-only', 'submit.sbatch'], env=submission_environment(), cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if test.returncode:
        raise RuntimeError(test.stdout + test.stderr)
    result = dict(passed=True, checked=len(checked), exe_sha256=sha(gacode / 'cgyro/src/cgyro'), python_executable=python, scheduler_test=test.stdout + test.stderr)
    (root / 'preflight_python').write_text(python + '\n')
    saved(root / 'preflight.json', result)
    (root / 'preflight_error.json').unlink(missing_ok=True)
    output(result)

def submit(root, m, p, slurm):
    if (root / 'receipt.json').exists():
        output(json.loads((root / 'receipt.json').read_text()))
        return
    if not (root / 'preflight.json').exists():
        raise RuntimeError('Run preflight first')
    if not (root / 'preflight_python').exists():
        raise RuntimeError('Run preflight again to validate the Python interpreter')
    if (root / 'submit_intent.json').exists():
        raise RuntimeError('Submission state is uncertain; check job status before retrying')
    with (root / 'submit_intent.json').open('x') as f:
        json.dump(dict(plan=m['id'], started_at=time.time()), f)
    result = subprocess.run([str(slurm / 'sbatch'), '--parsable', 'submit.sbatch'], env=submission_environment(), cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if result.returncode:
        saved(root / 'submission_error.json', dict(stdout=result.stdout, stderr=result.stderr))
        raise RuntimeError('Submission failed; intent retained for inspection: ' + result.stderr)
    job = result.stdout.strip().split(';')[0]
    if not job.isdigit():
        raise RuntimeError('Scheduler returned an invalid job ID; check job status')
    receipt = dict(job_id=job, root=str(root), case_count=len(m['cases']))
    saved(root / 'receipt.json', receipt)
    output(receipt)

def check_or_download(root, m, p, slurm):
    action = p['action']
    receipt = json.loads((root / 'receipt.json').read_text()) if (root / 'receipt.json').exists() else {}
    if not receipt and action == 'status':
        receipt = recover_receipt(root, m, slurm)
    job = receipt.get('job_id')
    if job and (not re.fullmatch('[0-9]+', str(job))):
        raise ValueError('Invalid scheduler receipt')
    if not job:
        if action == 'download':
            raise RuntimeError('Check job status before downloading')
        output(dict(receipt=receipt, unknown_submission=(root / 'submit_intent.json').exists(), message='没有提交回执；若有提交意图记录，请核对队列，勿重复提交。'))
        return
    if action == 'status':
        r = subprocess.run([str(slurm / 'sacct'), '-j', job, '--parsable2', '--noheader', '--format=JobID,State,ExitCode,Elapsed'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        q = subprocess.run([str(slurm / 'squeue'), '--array', '--noheader', '-j', job, '--format=%i|%T|%M|%R'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        rows = []
        for c in m['cases']:
            run = latest_run(root, job, c['id'])
            info = (run / 'out.cgyro.info').read_text(errors='replace') if (run / 'out.cgyro.info').exists() else ''
            lines = [s.strip() for s in info.splitlines() if s.strip().startswith('EXIT:')]
            rows.append(dict(case=c['id'], run=str(run), exit=lines[-1] if lines else '未结束 / 未开始'))
        output(dict(receipt=receipt, scheduler=r.stdout, queue=q.stdout if q.returncode == 0 else '', stderr=r.stderr, cases=rows))
    else:
        if p.get('case_ids') is not None:
            ids=p['case_ids'];available={case['id'] for case in m['cases']}
            if not ids or len(ids)!=len(set(ids)) or not set(ids)<=available:
                raise ValueError('Invalid download case selection')
            m=dict(m,cases=[case for case in m['cases'] if case['id'] in ids])
        stream_download(root, m, job, p['diagnostics'])

def main(p):
    root = Path(p['root'])
    m = p['manifest']
    action = p['action']
    if not re.fullmatch('[a-f0-9]{12}', m['id']):
        raise RuntimeError('Invalid project ID or remote root')
    base = m.get('connection', {}).get('remote_base', '/data/share/jinyue_liu/CGYRO/linear_workbench')
    if not (root == Path(base) / m['id'] and root.is_absolute() and ('..' not in root.parts)):
        raise RuntimeError('Invalid project ID or remote root')
    slurm = Path(m.get('slurm_bin', '/opt/gridview/slurm/bin'))
    handlers = {'resources': update_resources, 'preflight': preflight, 'submit': submit, 'status': check_or_download, 'download': check_or_download}
    if action not in handlers:
        raise ValueError('Unknown action')
    handlers[action](root, m, p, slurm)
if 'PAYLOAD' in globals():
    try:
        main(PAYLOAD)
    except Exception as error:
        message = str(error) or type(error).__name__
        if PAYLOAD.get('action') == 'preflight':
            path = Path(PAYLOAD['root'])
            if path.is_dir():
                saved(path / 'preflight_error.json', dict(error=message))
        print(message, file=sys.stderr)
        sys.exit(1)
