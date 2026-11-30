"""Stdlib-only remote operations. PAYLOAD is prepended by the local transport."""
import base64, hashlib, io, json, os, re, shlex, struct, subprocess, sys, zipfile
from pathlib import Path

def config(path):
    return {k:float(v.replace('D','e').replace('d','e')) for v,k in
            (line.split() for line in path.read_text().splitlines() if line.strip())}

def output(obj):
    print(json.dumps(obj))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def saved(path,obj):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,indent=2)); tmp.replace(path)

def load_environment(script):
    """Keep the working interpreter when module purge removes Python from PATH."""
    python=str(Path(sys.executable).absolute())
    command='''if ! type module >/dev/null 2>&1; then
    for init in /etc/profile.d/add_modulefiles.sh /etc/profile.d/modules.sh /usr/share/Modules/init/bash; do
        if [ -r "$init" ]; then source "$init"; break; fi
    done
fi
source '''+shlex.quote(script)+''' || exit $?
'''+shlex.quote(python)+' -c '+shlex.quote('import os,json; print(json.dumps(dict(os.environ)))')
    result=subprocess.run(['bash','-lc',command],capture_output=True,text=True,timeout=60)
    if result.returncode:
        raise RuntimeError('Environment setup failed (exit '+str(result.returncode)+'):\n'+result.stderr.strip())
    try:
        env=json.loads(result.stdout.strip().splitlines()[-1])
        if not env.get('GACODE_ROOT'):raise ValueError('GACODE_ROOT is unset')
    except (ValueError,IndexError,AttributeError) as error:
        # Never include the environment snapshot (which can contain credentials).
        raise RuntimeError('Environment setup did not return a valid GACODE_ROOT') from error
    env['PATH']=str(Path(python).parent)+os.pathsep+env.get('PATH','')
    return env,python

def install_preflight_files(root,p):
    for name,encoded in p['files'].items():
        f=(root/name).resolve(); assert root.resolve() in f.parents
        b=base64.b64decode(encoded)
        if f.exists():
            if name=='manifest.json':
                old=json.loads(f.read_text()); new=json.loads(b)
                for k in ('cases','resources','parser_sha256','environment','auxiliary'): assert old.get(k)==new.get(k), 'Remote plan differs'
            elif f.read_bytes()!=b:
                # Repair only an unsubmitted launch script, with a matching old hash.
                allowed=p.get('replace_scripts',{}).get(name,[])
                assert name=='submit.sbatch' and sha(f) in allowed, 'Remote file differs: '+name
                assert not any((root/n).exists() for n in ('receipt.json','submit_intent.json')), 'Cannot replace a submitted launch script'
                backup=root/'script-backups'/('submit-'+sha(f)+'.sbatch')
                backup.parent.mkdir(exist_ok=True);backup.write_bytes(f.read_bytes())
                tmp=f.with_suffix('.tmp');tmp.write_bytes(b);tmp.replace(f)
        else:
            f.parent.mkdir(parents=True,exist_ok=True); f.write_bytes(b)

def latest_run(root,job,case):
    candidates=[(0,root/'runs'/job/case)]
    for p in (root/'runs').glob(job+'-r*'):
        suffix=p.name[len(job)+2:]
        if suffix.isdigit() and (p/case).is_dir():candidates.append((int(suffix),p/case))
    return max(candidates,key=lambda x:x[0])[1]

def main(p):
    root=Path(p['root']); m=p['manifest']; action=p['action']
    assert re.fullmatch(r'[a-f0-9]{12}',m['id'])
    base=m.get('connection',{}).get('remote_base','/data/share/jinyue_liu/CGYRO/linear_workbench')
    assert root==Path(base)/m['id'] and root.is_absolute() and '..' not in root.parts
    slurm=Path(m.get('slurm_bin','/opt/gridview/slurm/bin'))
    if action=='resources':
        assert m['status'] in ('prepared','validated') and not m.get('job_id'), 'Cannot change submitted project resources'
        if not root.exists():output(dict(updated=True));return
        assert not any((root/n).exists() for n in ('receipt.json','submit_intent.json')), 'Cannot change submitted project resources'
        current=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
        assert current.get('status')!='submitted' and not current.get('job_id'), 'Cannot change submitted project resources'
        for key in ('cases','parser_sha256','environment','auxiliary'):assert current.get(key)==m.get(key), 'Remote plan differs'
        assert current['resources'] in (m['resources'],p['resources']), 'Remote resources changed; refresh the project'
        script=root/'submit.sbatch';new=p['script'].encode('utf-8')
        assert sha(script) in (p['previous_script_sha256'],hashlib.sha256(new).hexdigest()), 'Remote file differs: submit.sbatch'
        backup=root/'resource-backups'/p['previous_script_sha256'];backup.mkdir(parents=True,exist_ok=True)
        for name in ('manifest.json','submit.sbatch'):
            if not (backup/name).exists():(backup/name).write_bytes((root/name).read_bytes())
        for name in ('preflight.json','preflight_python','preflight_error.json'):(root/name).unlink(missing_ok=True)
        current.update(resources=p['resources'],status='prepared');saved(root/'manifest.json',current)
        temp=script.with_suffix('.tmp');temp.write_bytes(new);temp.replace(script)
        output(dict(updated=True))
    elif action=='preflight':
        root.mkdir(parents=True,exist_ok=True)
        install_preflight_files(root,p)
        env,python=load_environment(m['environment']); gacode=Path(env['GACODE_ROOT'])
        assert sha(gacode/'cgyro/bin/cgyro_parse.py')==m['parser_sha256'], 'Installed parser differs from reviewed local parser'
        checked=[]
        for c in m['cases']:
            d=root/c['id']; assert sha(d/'input.cgyro')==c['input_sha256']
            r=subprocess.run([python,str(gacode/'cgyro/bin/cgyro_parse.py')],cwd=str(d),env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True)
            if r.returncode: raise RuntimeError(r.stdout+r.stderr)
            assert config(d/'input.cgyro.gen')==c['config'], 'Parsed configuration mismatch: '+c['id']
            checked.append(c['id'])
        subprocess.run(['bash','-n',str(root/'submit.sbatch')],check=True)
        test=subprocess.run([str(slurm/'sbatch'),'--test-only','submit.sbatch'],cwd=str(root),stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True)
        if test.returncode: raise RuntimeError(test.stdout+test.stderr)
        result=dict(passed=True,checked=len(checked),exe_sha256=sha(gacode/'cgyro/src/cgyro'),python_executable=python,scheduler_test=test.stdout+test.stderr)
        (root/'preflight_python').write_text(python+'\n')
        saved(root/'preflight.json',result); (root/'preflight_error.json').unlink(missing_ok=True); output(result)
    elif action=='submit':
        if (root/'receipt.json').exists(): output(json.loads((root/'receipt.json').read_text())); return
        assert (root/'preflight.json').exists(), 'Run preflight first'
        assert (root/'preflight_python').exists(), 'Run preflight again to validate the Python interpreter'
        # Exclusive intent survives network loss. An uncertain submission is never retried automatically.
        with (root/'submit_intent.json').open('x') as f: json.dump(dict(plan=m['id']),f)
        result=subprocess.run([str(slurm/'sbatch'),'--parsable','submit.sbatch'],cwd=str(root),stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True)
        if result.returncode:
            saved(root/'submission_error.json',dict(stdout=result.stdout,stderr=result.stderr))
            raise RuntimeError('Submission failed; intent retained for inspection: '+result.stderr)
        job=result.stdout.strip().split(';')[0]; assert job.isdigit()
        receipt=dict(job_id=job,root=str(root),case_count=len(m['cases']))
        saved(root/'receipt.json',receipt); output(receipt)
    elif action in ('status','download'):
        receipt=json.loads((root/'receipt.json').read_text()) if (root/'receipt.json').exists() else {}
        job=receipt.get('job_id')
        if not job:
            output(dict(receipt=receipt,unknown_submission=(root/'submit_intent.json').exists(),message='没有提交回执；若有提交意图记录，请核对队列，勿重复提交。')); return
        if action=='status':
            r=subprocess.run([str(slurm/'sacct'),'-j',job,'--parsable2','--noheader','--format=JobID,State,ExitCode,Elapsed'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True)
            q=subprocess.run([str(slurm/'squeue'),'--array','--noheader','-j',job,'--format=%i|%T|%M|%R'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True)
            rows=[]
            for c in m['cases']:
                run=latest_run(root,job,c['id']); info=(run/'out.cgyro.info').read_text(errors='replace') if (run/'out.cgyro.info').exists() else ''
                lines=[s.strip() for s in info.splitlines() if s.strip().startswith('EXIT:')]
                rows.append(dict(case=c['id'],run=str(run),exit=lines[-1] if lines else '未结束 / 未开始'))
            output(dict(receipt=receipt,scheduler=r.stdout,queue=q.stdout if q.returncode==0 else '',stderr=r.stderr,cases=rows))
        else:
            buf=io.BytesIO(); errors=[]
            with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
                for c in m['cases']:
                    run=latest_run(root,job,c['id'])
                    if not (run/'out.cgyro.freq').exists(): errors.append(dict(case=c['id'],error='频率输出尚不存在')); continue
                    prefix=c['id']+'/'
                    for n in ('input.cgyro','input.cgyro.gen','out.cgyro.time','out.cgyro.freq','out.cgyro.info','out.cgyro.grids','out.cgyro.egrid','out.cgyro.equilibrium','out.cgyro.units','out.cgyro.version','bin.cgyro.geo','bin.cgyro.ky_flux','out.cgyro.ky_flux','hashes.txt'):
                        if (run/n).exists(): z.writestr(prefix+n,(run/n).read_bytes())
                    if not p['diagnostics']: continue
                    try:
                        cfg=config(run/'input.cgyro.gen')
                        ne,nx,ns,nr,nth=[int(cfg[k]) for k in ('N_ENERGY','N_XI','N_SPECIES','N_RADIAL','N_THETA')]
                        assert cfg['N_TOROIDAL']==1 and cfg['THETA_PLOT']==nth and cfg['HIPREC_FLAG']==1 and cfg['VELOCITY_ORDER']==1
                        nt=len((run/'out.cgyro.time').read_text().splitlines())
                        # Only completed cases are downloaded as diagnostic snapshots.
                        info=(run/'out.cgyro.info').read_text(); assert 'EXIT: (CGYRO) Linear' in info
                        for n in ('bin.cgyro.phib','bin.cgyro.aparb','bin.cgyro.bparb','bin.cgyro.kxky_phi'):
                            f=run/n
                            if f.exists():
                                frame=nr*nth*16; assert f.stat().st_size==nt*frame
                                with f.open('rb') as h: h.seek(-frame,2); z.writestr(prefix+n+'.final',h.read(frame))
                                if n in ('bin.cgyro.phib','bin.cgyro.aparb','bin.cgyro.bparb'):
                                    if f.stat().st_size>256*1024*1024: raise ValueError('Potential history >256MiB; download separately')
                                    z.writestr(prefix+n,f.read_bytes())
                        if (run/'bin.cgyro.hb').exists():
                            f=run/'bin.cgyro.hb'; frame=ne*nx*ns*nr*nth*8; assert f.stat().st_size==nt*frame
                            theta=struct.unpack('<'+'d'*nth,(run/'bin.cgyro.geo').read_bytes()[:nth*8]); ith=min(range(nth),key=lambda j:abs(theta[j]))
                            with f.open('rb') as h: h.seek(-frame,2); raw=h.read(frame)
                            z.writestr(prefix+'hb_midplane_final.c8',b''.join(raw[j:j+8] for j in range(ith*8,frame,nth*8)))
                    except Exception as e: errors.append(dict(case=c['id'],error=str(e) or '原生诊断布局不支持 / 文件未完整'))
                z.writestr('download_audit.json',json.dumps(dict(job=job,diagnostic_errors=errors),indent=2))
            sys.stdout.buffer.write(buf.getvalue())
    else: raise ValueError('Unknown action')

if 'PAYLOAD' in globals():
    try: main(PAYLOAD)
    except Exception as error:
        message=str(error) or type(error).__name__
        if PAYLOAD.get('action')=='preflight':
            path=Path(PAYLOAD['root'])
            if path.is_dir(): saved(path/'preflight_error.json',dict(error=message))
        print(message,file=sys.stderr)
        sys.exit(1)
