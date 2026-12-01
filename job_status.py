"""Present scheduler records as one row per CGYRO case."""
import re
from collections import Counter

STATES = {'PENDING':'排队中','RUNNING':'运行中','COMPLETING':'正在结束',
          'COMPLETED':'已完成','FAILED':'失败','CANCELLED':'已取消','TIMEOUT':'调度超时',
          'OUT_OF_MEMORY':'内存不足','NODE_FAIL':'节点故障','PREEMPTED':'被抢占',
          'SUSPENDED':'已暂停','REQUEUED':'重新排队','UNKNOWN':'待查询',
          'prepared':'未提交','validated':'预检通过','submitted':'已提交','submission_unknown':'提交待核实'}
ACTIVE = {'PENDING','RUNNING','COMPLETING','SUSPENDED','REQUEUED','UNKNOWN','submitted','submission_unknown'}
REASONS = {'Resources':'等待资源','Priority':'等待调度','Dependency':'等待依赖作业',
           'None':'','(null)':''}

def records(text, job, queue=False):
    found={}
    for line in text.splitlines():
        cols=line.strip().split('|')
        if len(cols)<4:continue
        match=re.fullmatch(re.escape(str(job))+r'_(\d+)',cols[0])
        if not match:continue  # .batch/.extern and parent records are not cases.
        state=cols[1].split()[0].rstrip('+')
        found[int(match[1])]=dict(state=state,elapsed=cols[2] if queue else cols[3],
                                 code='' if queue else cols[2],reason=cols[3] if queue else '')
    return found

def case_rows(manifest, result=None):
    result=result or {};job=result.get('receipt',{}).get('job_id',manifest.get('job_id',''))
    states=records(result.get('scheduler',''),job)
    states.update(records(result.get('queue',''),job,queue=True))
    native={c['case']:c for c in result.get('cases',[])}
    rows=[]
    for i,case in enumerate(manifest['cases']):
        rec=states.get(case.get('index',i),{})
        state=rec.get('state',manifest['status'] if not job else 'UNKNOWN')
        reason=REASONS.get(rec.get('reason',''),rec.get('reason','')) if state in ('PENDING','REQUEUED') else ''
        info=native.get(case['id'],{});stop=info.get('exit','')
        if 'Linear converged' in stop:reason='频率收敛'
        elif 'Linear terminated at max time' in stop:reason='达到模拟时限'
        elif stop.startswith('EXIT:'):reason=stop
        if not reason and state not in ACTIVE and rec.get('code') not in (None,'','0:0'):
            reason='退出码 '+rec['code']
        if not reason and result.get('unknown_submission'):reason='提交状态待核实'
        cfg=case['config']
        rows.append(dict(case=case['id'],ky=cfg.get('KY'),ne=cfg.get('N_ENERGY'),nxi=cfg.get('N_XI'),
                         state=state,label=STATES.get(state,state),elapsed=rec.get('elapsed','—'),
                         reason=reason or '—',run=info.get('run','')))
    return rows

def summary(rows):
    counts=Counter(row['state'] for row in rows)
    pending=sum(counts[s] for s in ('PENDING','REQUEUED','SUSPENDED'))
    running=sum(counts[s] for s in ('RUNNING','COMPLETING'))
    completed=counts['COMPLETED']
    other=sum(counts[s] for s in ('UNKNOWN','prepared','validated','submitted','submission_unknown'))
    failed=len(rows)-pending-running-completed-other
    return f'排队 {pending} / 运行 {running} / 完成 {completed} / 异常 {failed} / 待查 {other}'

def project_state(manifest, result=None):
    if not result:return STATES.get(manifest['status'],manifest['status'])
    rows=case_rows(manifest,result);labels={r['label'] for r in rows}
    if len(labels)==1:return rows[0]['label']
    return f"完成 {sum(r['state']=='COMPLETED' for r in rows)}/{len(rows)}"

def error_summary(error):
    text=str(error).strip()
    if 'Submission state is uncertain' in text or 'Submission failed; intent retained' in text:
        return '提交状态待核实，请检查作业状态。'
    if 'DefMemPerCPU' in text or 'too much memory' in text:
        return '内存申请超过分区的每核限额，请修改资源后重新预检。'
    if 'Environment setup failed' in text:return '计算环境加载失败，请检查环境脚本。'
    if 'timed out' in text.lower() or 'timeout' in text.lower():return '连接超时，请检查服务器连接后重试。'
    if 'Permission denied' in text:return '服务器认证失败，请检查连接凭据。'
    if 'Remote plan differs' in text or 'Remote file differs' in text:return '服务器文件与当前项目不一致，请查看操作日志。'
    if 'submitted' in text.lower() and ('resource' in text.lower() or 'launch script' in text.lower()):
        return '项目已提交，不能修改资源。'
    if '\n' not in text and len(text)<160:return text
    return '操作未完成，请查看操作日志。'
