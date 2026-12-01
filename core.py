"""Persistent linear scan plans, native result inventory and Shenma transport."""
from __future__ import annotations
import base64
import hashlib
import importlib.util
import itertools
import json
import math
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import uuid
import tempfile
from models import ResourceConfig, SubmissionReceipt
from transport import execute as transport_execute

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DATA = Path(os.environ.get('CGYRO_WORKBENCH_HOME', str(REPO/'outputs/cgyro_linear' if os.name=='nt' else Path.home()/'CGYRO_Linear_Workbench'))).expanduser().resolve()
BASELINE = HERE/'assets/JET_T_EM_input.cgyro'
PARSER = HERE/'assets/parser/cgyro_parse.py'
KEY = re.compile(r'^[A-Z][A-Z0-9_]*$')
NUMBER = re.compile(r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][+-]?\d+)?$')

def dump(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temp.replace(path)

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec); sys.modules[name] = obj
    spec.loader.exec_module(obj)
    return obj

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def parse_input(text):
    result = {}
    for line in text.splitlines():
        code = line.split('#', 1)[0].strip()
        if not code: continue
        if '=' not in code: raise ValueError('输入行缺少 =：' + code)
        key, value = (s.strip() for s in code.split('=', 1))
        if not KEY.fullmatch(key) or not NUMBER.fullmatch(value):
            raise ValueError('只支持数值型 CGYRO 输入：' + code)
        if key in result: raise ValueError('输入参数重复：' + key)
        result[key] = numeric(value)
    return result

def numeric(value):
    val = float(str(value).replace('D','e').replace('d','e'))
    if not math.isfinite(val): raise ValueError('参数必须是有限数值')
    return int(val) if val.is_integer() else val

def gen_config(path):
    return {k: numeric(v) for v,k in (s.split() for s in Path(path).read_text().splitlines() if s.strip())}

def replace_input(text, updates):
    parse_input(text)
    for key, value in updates.items():
        if not KEY.fullmatch(key): raise ValueError('无效参数名：' + key)
        value = numeric(value)
        pattern = rf'(?m)^(\s*{key}\s*=)[^#\r\n]*'
        if re.search(pattern, text): text = re.sub(pattern, lambda m:f'{m[1]}{value} ', text)
        else: text += f'\n{key}={value}\n'
    return text.strip() + '\n'

def validate(cfg):
    for key in ('N_ENERGY','N_XI','N_THETA','N_RADIAL','N_TOROIDAL','N_SPECIES','N_FIELD','THETA_PLOT','PRINT_STEP'):
        if cfg.get(key,0) < 1 or int(cfg[key]) != cfg[key]: raise ValueError(key+' 必须为正整数')
    if cfg.get('NONLINEAR_FLAG') != 0 or cfg['N_TOROIDAL'] != 1:
        raise ValueError('当前工具支持单 ky 线性算例：NONLINEAR_FLAG=0, N_TOROIDAL=1')
    if cfg['N_XI'] % 2: raise ValueError('N_XI 必须为偶数；它与 N_ENERGY 独立')
    if cfg['N_THETA'] % cfg['THETA_PLOT']: raise ValueError('THETA_PLOT 必须整除 N_THETA')
    for k in ('KY','MAX_TIME','DELTA_T','E_MAX'):
        if cfg[k] <= 0: raise ValueError(k+' 必须大于零')

def parse_native(folder):
    parser = parser_path()
    env = dict(os.environ, PYTHONPATH=str(parser.parent)+os.pathsep+str(HERE/'assets/parser'), PYTHONIOENCODING='utf-8')
    p = subprocess.run([sys.executable, str(parser)], cwd=folder, env=env, capture_output=True, text=True, timeout=30)
    if p.returncode: raise ValueError(p.stdout + p.stderr)
    cfg = gen_config(Path(folder)/'input.cgyro.gen'); validate(cfg)
    return cfg

def connection():
    defaults=dict(mode='local' if os.name!='nt' else 'shenma',ssh_host='shenma',ssh_port=22,
        remote_base='/data/share/jinyue_liu/CGYRO/linear_workbench',
        environment='/public/home/jinyue_liu/bin/My_Gacode_intel2023b_fullt_fullkx_compress.sh',
        parser=str(PARSER),slurm_bin='/opt/gridview/slurm/bin',gacode_tools=str(HERE/'vendor/gacode'))
    if (DATA/'connection.json').exists():defaults.update(read(DATA/'connection.json'))
    return defaults

def save_connection(values):
    if values.get('mode') not in ('local','ssh','shenma'):raise ValueError('连接类型必须为 local / ssh / shenma')
    if not re.fullmatch(r'[A-Za-z0-9_.@-]+',values.get('ssh_host','')) or values.get('ssh_host','').startswith('-'):raise ValueError('SSH 主机名或别名无效')
    values['ssh_port']=int(values['ssh_port'])
    if not 1<=values['ssh_port']<=65535:raise ValueError('SSH 端口无效')
    for k in ('remote_base','environment','slurm_bin'):
        v=values[k]
        if not v.startswith('/') or '..' in v.split('/') or '\n' in v:raise ValueError(k+' 必须是规范的 Linux 绝对路径')
    if not Path(values['parser']).is_file():raise ValueError('本地 cgyro_parse.py 不存在')
    if values.get('gacode_tools') and not (Path(values['gacode_tools'])/'f2py/pygacode/cgyro/data.py').is_file():raise ValueError('GACODE 工具根目录无效')
    dump(DATA/'connection.json',values)

def parser_path():
    return Path(connection()['parser']).expanduser()

def execute_task(config,task,timeout=600,output_path=None):
    if config['mode']=='shenma':
        path=REPO/'analysis/jet96482_fast_fuel_nonlinear_20261119/remote_task.py'
        if not path.exists():raise ValueError('旧 Windows 连接适配器不可用；Linux 桌面请选择本机 Slurm 或 SSH')
        legacy=module(path,'workbench_remote')
        if output_path is not None:
            # Retain the adapter's additional host fingerprint check before streaming.
            legacy.execute('shenma',b'print("ready")',timeout=min(timeout,45))
            return transport_execute(config,task,timeout=timeout,output_path=output_path,
                                     command_args=list(legacy.SSH_SHENMA)+['python3 -B -'])
        return legacy.execute('shenma',task.encode('utf-8'),timeout=timeout)
    return transport_execute(config,task,timeout=timeout,output_path=output_path)

def test_connection():
    cfg=connection()
    script='import json,os,shutil,socket\nfrom pathlib import Path\n'
    script+='print(json.dumps(dict(host=socket.gethostname(),python=__import__("sys").version.split()[0],environment_exists=Path('+repr(cfg['environment'])+').is_file(),slurm_exists=Path('+repr(cfg['slurm_bin']+'/sbatch')+').is_file())))'
    return json.loads(execute_task(cfg,script,timeout=45))

def resource_defaults():
    partition=os.environ.get('CGYRO_DEFAULT_PARTITION','parallel31')
    return dict(partition=partition,threads=8 if partition=='tyhcnormal' else 16,
                memory_gb=None,hours=24,parallel=8)

def validate_resources(values):
    return ResourceConfig.from_mapping(values).to_dict()

def resource_profile():
    cfg=connection()
    return {k:cfg.get(k) for k in ('mode','ssh_host','ssh_port','remote_base','environment')}

def load_resource_preferences():
    profile=resource_profile();key=hashlib.sha256(json.dumps(profile,sort_keys=True).encode()).hexdigest()
    path=DATA/'resource_preferences.json'
    if path.exists():
        try:
            record=read(path);saved=record.get(key)
            if saved:return validate_resources(saved if record.get('_schema')==2 else dict(saved,memory_gb=None))
        except (ValueError,TypeError,AttributeError):pass
    # Migrate an existing installation once, preferring the last submitted configuration.
    candidates=[]
    for path in (DATA/'projects').glob('*/manifest.json'):
        try:
            m=read(path);cfg=m.get('connection',{})
            if any(cfg.get(k)!=profile.get(k) for k in profile):continue
            if (path.parent/'deleted.json').exists():continue
            first=path.parent/m['cases'][0]['id']/'input.cgyro'
            candidates.append((m['status']=='submitted',first.stat().st_mtime,m['resources']))
        except (OSError,ValueError,KeyError,IndexError):continue
    return validate_resources(dict(max(candidates,key=lambda x:x[:2])[2],memory_gb=None)) if candidates else resource_defaults()

def save_resource_preferences(values):
    values=validate_resources(values);path=DATA/'resource_preferences.json'
    try:saved=read(path) if path.exists() else {}
    except (ValueError,TypeError):saved={}
    if not isinstance(saved,dict):saved={}
    key=hashlib.sha256(json.dumps(resource_profile(),sort_keys=True).encode()).hexdigest()
    if saved.get('_schema')!=2:
        saved={k:dict(v,memory_gb=None) for k,v in saved.items() if isinstance(v,dict)}
    saved['_schema']=2;saved[key]=values;dump(path,saved)
    return values

def delete_projects(ids,restore=False):
    folders=[]
    for pid in ids:
        folder=project(pid)
        if folder.resolve().parent!=(DATA/'projects').resolve():raise ValueError('无效项目目录')
        if read(folder/'manifest.json')['id']!=pid:raise ValueError('无效项目 ID')
        folders.append(folder)
    for folder in folders:
        marker=folder/'deleted.json'
        if restore:marker.unlink(missing_ok=True)
        else:dump(marker,dict(deleted_at=time.time()))
    return len(folders)

def project_configuration(pid):
    folder=project(pid);m=read(folder/'manifest.json');source=folder/'source.cgyro'
    if m.get('parent_project'):
        raise ValueError('重算项目使用逐例输入，请从原项目选择失败算例后编辑。')
    text=(source if source.exists() else folder/m['cases'][0]['id']/'input.cgyro').read_text(encoding='utf-8')
    definition=json.loads(json.dumps(m.get('scan_definition',{})))
    if not definition:
        definition=dict(ky=dict(mode='list',values=', '.join(map(str,m['axes'].get('KY',[m['cases'][0]['config']['KY']])))),
                        axes=[dict(name=k,mode='list',values=', '.join(map(str,v))) for k,v in m['axes'].items() if k!='KY'],fixed={})
    elif not source.exists():
        # Old projects did not retain the original input. Restore their exact resolved values.
        definition['ky']=dict(mode='list',values=', '.join(map(str,m['axes']['KY'])))
        for axis in definition['axes']:
            for item in [axis]+axis.get('linked',[]):
                item.update(mode='list',values=', '.join(map(str,m['axes'][item['name']])))
        if definition.get('scale_time_with_ky'):
            first=m['cases'][0]['config'];factor=max(1,first['KY'])
            text=replace_input(text,{k:first[k]*factor for k in ('DELTA_T','MAX_TIME')})
    return dict(name=m['name'],input=text,scan=definition,diagnostics=m['diagnostics'],resources=m['resources'],
                auxiliary={a['name']:str(folder/'auxiliary'/a['name']) for a in m.get('auxiliary',[])})

def update_project_resources(pid,values):
    folder=project(pid);m=read(folder/'manifest.json');values=validate_resources(values)
    if m['status'] not in ('prepared','validated') or m.get('job_id') or (folder/'submit.json').exists():
        raise ValueError('项目已提交，不能修改资源。')
    if values==m['resources']:return m
    updated=dict(m,resources=values,status='prepared');script=sbatch(updated)
    payload=dict(root=m['remote_root'],manifest=m,action='resources',resources=values,
                 script=script,previous_script_sha256=sha(folder/'submit.sbatch'))
    task='PAYLOAD='+repr(payload)+'\n'+(HERE/'remote_agent.py').read_text(encoding='utf-8')
    try:result=json.loads(execute_task(m.get('connection',connection()),task,timeout=60))
    except Exception as error:
        dump(folder/'resources_error.json',dict(error=str(error)));raise
    if not result.get('updated'):raise ValueError('资源更新未完成')
    backup=folder/'resource-backups'/uuid.uuid4().hex[:12];backup.mkdir(parents=True)
    for name in ('manifest.json','submit.sbatch'):(backup/name).write_bytes((folder/name).read_bytes())
    dump(folder/'manifest.json',updated);(folder/'submit.sbatch').write_text(script,encoding='utf-8',newline='\n')
    for name in ('preflight.json','preflight_python','preflight_error.json','resources_error.json'):(folder/name).unlink(missing_ok=True)
    return updated

def plan(spec):
    text = spec['input']; original = parse_input(text)
    opts = spec.get('diagnostics','scalar')
    resolved = None
    if 'scan' in spec:
        from scan_parameters import resolve, parser_defaults
        resolved = resolve(original,parser_defaults(parser_path()),spec['scan'],opts)
    axes = resolved['axes'] if resolved else dict(spec.get('axes', {}))
    for k, values in axes.items():
        if not KEY.fullmatch(k) or not isinstance(values,list) or not values: raise ValueError('扫描轴必须是非空数值列表')
        axes[k] = list(dict.fromkeys(numeric(x) for x in values))
    count = resolved['count'] if resolved else math.prod(len(v) for v in axes.values())
    if count > 2000: raise ValueError('单项目最多 2000 个算例，请拆分扫描')
    resources = resource_defaults()
    resources.update(spec.get('resources',{}))
    resources = validate_resources(resources)
    reserved={'H_PRINT_FLAG','FIELD_PRINT_FLAG','THETA_PLOT','HIPREC_FLAG'}
    if opts!='input' and reserved.intersection(axes):raise ValueError('诊断输出由界面选择统一设置，请勿同时把输出开关作为扫描轴')
    pid = uuid.uuid4().hex[:12]; folder = DATA/'projects'/pid; folder.mkdir(parents=True)
    if opts not in ('input','scalar','field','velocity'): raise ValueError('未知诊断类型')
    modes = {'input':{},'scalar':dict(H_PRINT_FLAG=0,FIELD_PRINT_FLAG=0,THETA_PLOT=1),
             'field':dict(H_PRINT_FLAG=0,FIELD_PRINT_FLAG=1,HIPREC_FLAG=1),
             'velocity':dict(H_PRINT_FLAG=1,FIELD_PRINT_FLAG=1,HIPREC_FLAG=1)}
    cases = []
    try:
        auxiliary=[]
        for name,source in spec.get('auxiliary',{}).items():
            if not re.fullmatch(r'input\.[A-Za-z0-9_.-]+',name) or name in ('input.cgyro','input.cgyro.gen'):raise ValueError('无效的附属输入文件名：'+name)
            src=Path(source)
            if not src.is_file() or src.stat().st_size>64*1024**2:raise ValueError('附属输入不存在或大于 64MiB：'+name)
            target=folder/'auxiliary'/name;target.parent.mkdir(exist_ok=True);target.write_bytes(src.read_bytes())
            auxiliary.append(dict(name=name,sha256=sha(target)))
        point_updates = resolved['points'] if resolved else [dict(zip(axes,v)) for v in itertools.product(*axes.values())]
        for i, values in enumerate(point_updates):
            changes = dict(values); changes.update(modes[opts])
            if opts in ('field','velocity'): changes['THETA_PLOT'] = changes.get('N_THETA',original.get('N_THETA',24))
            inp = replace_input(text,changes)
            cid = f'case_{i:04d}'; case_dir=folder/cid; case_dir.mkdir()
            (case_dir/'input.cgyro').write_text(inp,encoding='utf-8',newline='\n')
            cfg = parse_native(case_dir)
            cases.append(dict(id=cid, index=i, config=cfg, updates=changes,input_sha256=sha(case_dir/'input.cgyro')))
        config=connection()
        m = dict(id=pid,name=str(spec.get('name','线性扫描'))[:100],cases=cases,axes=axes,
                 resources=resources,diagnostics=opts,parser_sha256=sha(parser_path()),connection=config,
                 remote_root=config['remote_base'].rstrip('/')+'/'+pid,
                 environment=config['environment'],slurm_bin=config['slurm_bin'],
                 status='prepared',auxiliary=auxiliary)
        if resolved:
            m['scan_definition']=resolved['definition'];m['scan_reference']=resolved['reference']
            m['fixed_parameters']=resolved['fixed']
        dump(folder/'manifest.json',m)
        (folder/'source.cgyro').write_text(text,encoding='utf-8',newline='\n')
        (folder/'submit.sbatch').write_text(sbatch(m),encoding='utf-8',newline='\n')
        (folder/'runner.py').write_bytes((HERE/'runner.py').read_bytes())
        return m
    except Exception as e:
        dump(folder/'plan_error.json',{'error':str(e)})
        raise

def sbatch(m):
    r=m['resources']
    memory='' if r.get('memory_gb') is None else f"#SBATCH --mem={r['memory_gb']}G\n"
    return f'''#!/usr/bin/env bash
#SBATCH --job-name=CGYRO-{m['id']}
#SBATCH --partition={r['partition']}
#SBATCH --array=0-{len(m['cases'])-1}%{r['parallel']}
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task={r['threads']}
{memory}#SBATCH --time={r['hours']}:00:00
#SBATCH --output=%A_%a.out
#SBATCH --error=%A_%a.err
set -eo pipefail
if ! type module >/dev/null 2>&1; then
    for init in /etc/profile.d/add_modulefiles.sh /etc/profile.d/modules.sh /usr/share/Modules/init/bash; do
        if [[ -f "$init" ]]; then source "$init"; break; fi
    done
fi
source {shlex.quote(m['environment'])}
IFS= read -r CGYRO_PYTHON < "${{SLURM_SUBMIT_DIR:?}}/preflight_python"
[[ "$CGYRO_PYTHON" = /* && -x "$CGYRO_PYTHON" ]] || {{ echo 'Run preflight again: Python interpreter is unavailable' >&2; exit 1; }}
export PATH="${{CGYRO_PYTHON%/*}}:$PATH"
ulimit -s unlimited
export OMP_NUM_THREADS=${{SLURM_CPUS_PER_TASK:?}}
export OMP_DYNAMIC=FALSE OMP_STACKSIZE=512M MKL_NUM_THREADS=1
export I_MPI_PIN=1 I_MPI_PIN_DOMAIN=omp I_MPI_PIN_RESPECT_CPUSET=on
export PATH={shlex.quote(m.get('slurm_bin','/opt/gridview/slurm/bin'))}:"$PATH"
unset I_MPI_HYDRA_BOOTSTRAP_EXEC I_MPI_HYDRA_BOOTSTRAP_EXEC_EXTRA_ARGS
export I_MPI_HYDRA_BOOTSTRAP=fork
"$CGYRO_PYTHON" -B "${{SLURM_SUBMIT_DIR:?}}/runner.py"
'''

def project(pid):
    if not re.fullmatch(r'[a-f0-9]{12}',pid): raise ValueError('无效项目 ID')
    return DATA/'projects'/pid

def remote(pid, action, diagnostics=False, case_ids=None):
    folder=project(pid); m=read(folder/'manifest.json')
    if action=='submit' and m['status']!='validated':
        raise ValueError('请先检查作业状态，确认提交结果。')
    if action=='preflight' and m['status'] not in ('prepared','validated'):
        raise ValueError('项目已提交或提交状态待核实，不能重新预检。')
    payload=dict(root=m['remote_root'],action=action,manifest=m,diagnostics=diagnostics)
    if case_ids is not None:
        from project_actions import selected_cases
        payload['case_ids']=[case['id'] for case in selected_cases(m,case_ids)]
    if action=='preflight':
        if m['status'] in ('prepared','validated'):
            script=folder/'submit.sbatch';updated=sbatch(m).encode('utf-8')
            if script.read_bytes()!=updated:
                backup=folder/'script-backups'/('submit-'+sha(script)+'.sbatch')
                backup.parent.mkdir(exist_ok=True);backup.write_bytes(script.read_bytes())
                script.write_bytes(updated)
            payload['replace_scripts']={'submit.sbatch':[sha(p) for p in (folder/'script-backups').glob('submit-*.sbatch')]}
        files={}
        for name in ['manifest.json','submit.sbatch','runner.py']+[c['id']+'/input.cgyro' for c in m['cases']]+['auxiliary/'+a['name'] for a in m.get('auxiliary',[])]:
            files[name]=base64.b64encode((folder/name).read_bytes()).decode()
        payload['files']=files
    task='PAYLOAD='+repr(payload)+'\n'+(HERE/'remote_agent.py').read_text(encoding='utf-8')
    if action=='submit':
        # Persist uncertainty before handing control to the scheduler.
        m['status']='submission_unknown'
        dump(folder/'manifest.json',m)
    try:
        if action=='download':
            from result_transfer import extract_results,require_space,MAX_EXPANDED
            downloads=folder/'downloads';downloads.mkdir(exist_ok=True)
            require_space(downloads,MAX_EXPANDED+64*1024**2)
            with tempfile.TemporaryDirectory(prefix='transfer-',dir=downloads) as temporary:
                archive=Path(temporary)/'results.zip'
                execute_task(m.get('connection',connection()),task,timeout=600,output_path=archive)
                dest=extract_results(archive,downloads)
            result=import_results(str(dest))
            result['project_id']=pid;result['job_id']=m.get('job_id')
            for row in result['rows']:
                row['case_id']=Path(row['source']).relative_to(dest).parts[0]
            dump(folder/'download.json',result)
            if (dest/'download_audit.json').exists():result['download_audit']=read(dest/'download_audit.json')
            (folder/'download_error.json').unlink(missing_ok=True)
            return result
        data=execute_task(m.get('connection',connection()),task,timeout=600)
        result=json.loads(data)
        if action=='submit':
            receipt=SubmissionReceipt.for_project(result,m)
            m.update(status='submitted',job_id=receipt.job_id)
        elif action=='status':
            if result.get('receipt',{}).get('job_id'):
                receipt=SubmissionReceipt.for_project(result['receipt'],m)
                m.update(status='submitted',job_id=receipt.job_id)
            elif result.get('unknown_submission'):
                m['status']='submission_unknown'
            elif m['status']=='submission_unknown':
                # Absence from the queue/receipt is not proof that submission failed.
                result['unknown_submission']=True
        elif action=='preflight':
            m['status']='validated'
        dump(folder/(action+'.json'),result)
        dump(folder/'manifest.json',m)
    except Exception as error:
        dump(folder/(action+'_error.json'),dict(error=str(error)))
        raise
    (folder/(action+'_error.json')).unlink(missing_ok=True)
    return result

def inventory():
    f=DATA/'inventory.json'; return read(f) if f.exists() else []

def import_results(source):
    from diagnostics import load_result, summarize
    source=Path(source).expanduser().resolve()
    if not source.exists(): raise ValueError('目录或文件不存在')
    paths=[source] if source.is_file() else sorted(source.rglob('out.cgyro.freq'))+[p for p in sorted(source.rglob('bin.cgyro.freq')) if not (p.parent/'out.cgyro.freq').exists()]+sorted(source.rglob('*.npz'))
    entries={x['id']:x for x in inventory()}; added=[]; errors=[]
    for p in paths:
        try:
            result=load_result(p,load_velocity=False); row=summarize(result)
            row['id']=hashlib.sha256(str(p).encode()).hexdigest()[:16]
            row['source']=str(p); entries[row['id']]=row; added.append(row)
        except Exception as e: errors.append(dict(file=str(p),reason=str(e)))
    dump(DATA/'inventory.json',list(entries.values()))
    return dict(imported=len(added),skipped=errors,rows=added)

def selected(ids):
    byid={r['id']:r for r in inventory()}
    if not ids: raise ValueError('请先选择算例')
    if any(i not in byid for i in ids): raise ValueError('算例已不存在，请刷新')
    return [byid[i] for i in ids]
