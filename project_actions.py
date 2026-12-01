"""Bridge submitted cases to plotting and immutable retry projects."""
from pathlib import Path
import re
import tempfile
import uuid

import core
from job_status import case_rows

RETRY_STATES = {'FAILED','CANCELLED','TIMEOUT','OUT_OF_MEMORY','NODE_FAIL','PREEMPTED','BOOT_FAIL','DEADLINE'}


def selected_cases(manifest, ids=None):
    available={case['id']:case for case in manifest['cases']}
    chosen=list(available) if ids is None else list(ids)
    if not chosen or len(chosen)!=len(set(chosen)) or any(cid not in available for cid in chosen):
        raise ValueError('请选择当前项目中的算例。')
    return [case for case in manifest['cases'] if case['id'] in chosen]


def retry_selection(pid, ids=None):
    result=core.remote(pid,'status')
    manifest=core.read(core.project(pid)/'manifest.json')
    chosen=selected_cases(manifest,ids)
    states={row['case']:row['state'] for row in case_rows(manifest,result)}
    if ids is None:chosen=[case for case in chosen if states[case['id']] in RETRY_STATES]
    if not chosen:raise ValueError('没有可重算的失败算例，请先检查作业状态。')
    if any(states[case['id']] not in RETRY_STATES for case in chosen):
        raise ValueError('请选择已失败或已取消的算例；运行中和状态待查的算例不能重算。')
    return manifest,chosen


def create_retry(pid, inputs, resources):
    parent,cases=retry_selection(pid,list(inputs))
    resources=core.validate_resources(resources)
    original=core.project(pid)
    new_id=uuid.uuid4().hex[:12]
    staging=core.DATA/'staging';staging.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='retry-',dir=staging) as temporary:
        folder=Path(temporary)/new_id;folder.mkdir()
        records=[]
        for index,case in enumerate(cases):
            text=inputs[case['id']];core.parse_input(text)
            case_dir=folder/case['id'];case_dir.mkdir()
            (case_dir/'input.cgyro').write_text(text,encoding='utf-8',newline='\n')
            cfg=core.parse_native(case_dir)
            records.append(dict(id=case['id'],index=index,config=cfg,updates={},
                                input_sha256=core.sha(case_dir/'input.cgyro'),
                                retry_of=dict(project=pid,case=case['id'],job_id=parent.get('job_id'))))
        for item in parent.get('auxiliary',[]):
            name=item['name'];source=original/'auxiliary'/name
            if not re.fullmatch(r'input\.[A-Za-z0-9_.-]+',name) or core.sha(source)!=item['sha256']:
                raise ValueError('附属输入已变化，请检查原项目。')
            target=folder/'auxiliary'/name;target.parent.mkdir(exist_ok=True);target.write_bytes(source.read_bytes())
        axes={key:list(dict.fromkeys(case['config'][key] for case in records))
              for key in records[0]['config']
              if key in ('KY','N_ENERGY','N_XI') or len({case['config'][key] for case in records})>1}
        manifest=dict(id=new_id,name=(parent['name'][:80]+' / 重算'),parent_project=pid,
                      parent_job_id=parent.get('job_id'),cases=records,axes=axes,resources=resources,
                      diagnostics='input',parser_sha256=core.sha(core.parser_path()),
                      connection=parent.get('connection',core.connection()),
                      remote_root=str(Path(parent['remote_root']).parent/new_id),
                      environment=parent['environment'],slurm_bin=parent['slurm_bin'],
                      auxiliary=parent.get('auxiliary',[]),status='prepared')
        core.dump(folder/'manifest.json',manifest)
        (folder/'submit.sbatch').write_text(core.sbatch(manifest),encoding='utf-8',newline='\n')
        (folder/'runner.py').write_bytes((core.HERE/'runner.py').read_bytes())
        destination=core.project(new_id);destination.parent.mkdir(parents=True,exist_ok=True)
        folder.rename(destination)
    return manifest


def result_sources(pid, ids=None, diagnostics=True):
    manifest=core.read(core.project(pid)/'manifest.json')
    chosen=selected_cases(manifest,ids)
    if manifest.get('connection',core.connection())['mode']!='local':
        result=core.remote(pid,'download',diagnostics,case_ids=[case['id'] for case in chosen])
        return dict(result,sources=list(dict.fromkeys(str(Path(row['source']).parent) for row in result['rows'])))
    state=core.remote(pid,'status')
    paths={row['case']:row['run'] for row in case_rows(manifest,state)}
    sources=[];rows=[];skipped=[]
    for case in chosen:
        path=paths.get(case['id'],'')
        if not path or not Path(path).is_dir():
            skipped.append(dict(case=case['id'],reason='尚无可读取的结果'));continue
        imported=core.import_results(path)
        if imported['rows']:
            sources.append(path);rows.extend(imported['rows'])
        else:skipped.append(dict(case=case['id'],reason='尚无可读取的频率输出'))
    return dict(sources=sources,rows=rows,imported=len(sources),skipped=skipped)
