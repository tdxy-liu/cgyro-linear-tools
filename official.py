"""GACODE plotting/utility bridge. Workbench exports are separate from source runs."""
from pathlib import Path
import json
import os
import subprocess
import sys
import uuid
from core import HERE, DATA, connection, dump, read

PLOTS = {
 'freq':('频率随时间','线性'), 'ky_freq':('末帧频谱','线性'),
 'ball':('沿磁力线的复模结构','线性'), 'geo':('磁几何与磁面','基础'),
 'error':('时间积分误差','基础'), 'hball':('指定能量 / 俯仰角的 H 模结构','分布函数'),
 'hb':('H 的 θ–ξ 二维结构','分布函数'), 'hbcut':('H 的一维截面','分布函数'),
 'flux':('各物种粒子 / 能量 / 动量通量','通量'), 'ky_flux':('通量 ky 谱','通量'),
 'ky_phi':('各 ky 场强度随时间','场谱'), 'kx_phi':('平均 kx 场强度谱','场谱'),
 'kxky_phi':('kx–ky 二维场谱','场谱'), 'poly_phi':('Legendre 强度谱','场谱'),
 'phi':('带状流 / 非带状流强度','非线性 / ZF'), 'zf':('带状流测试','非线性 / ZF'),
 'rcorr_phi':('径向相关函数','非线性 / ZF'), 'xflux':('通量径向分布','全局'),
 'low':('长波矩时间演化','全局'), 'corrug':('剖面起伏','全局'),
 'shift':('谱偏移','场谱'), 'kx_shift':('双域 kx 场谱','场谱'),
 'triad':('三波能量转移','本仓库扩展'), 'triad_v2':('自由能平衡','本仓库扩展'),
 'triad_v3':('ZF / NZF 有效增长率','本仓库扩展'), 'fullt':('FULLT 转移图','本仓库扩展'),
}
UTILITIES={
 'mpi': 'MPI 网格分解建议', 'parse':'输入解析与默认值',
 'restart_info':'重启文件头信息', 'read_data':'官方数据读取与导出 NPZ',
 'flux_dump':'通量数值导出', 'ky_flux_dump':'通量谱数值导出',
 'cgyro_json':'导出 JSON / IMAS / TGLF 输入',
 'cgyrodmd':'官方 DMD 自动寻模（需 pydmd）',
 'converge':'官方通量时间窗口统计',
}

def root():
    p=Path(connection().get('gacode_tools',str(HERE/'vendor/gacode'))).expanduser().resolve()
    if not (p/'f2py/pygacode/cgyro/data.py').exists():raise ValueError('GACODE 工具目录须包含 f2py/pygacode/cgyro/data.py')
    return p

def templates():
    return sorted((root()/'cgyro/tools/input').glob('*/input.cgyro'))

def inspect_source(source):
    p=Path(source).expanduser().resolve()
    if not p.is_dir():raise ValueError('官方诊断需要原生 CGYRO 算例目录，不接受响应 NPZ。')
    names={f.name for f in p.iterdir() if f.is_file()}
    return {'directory':str(p),'files':sorted(names),'basic_missing':sorted({'out.cgyro.time','out.cgyro.grids','out.cgyro.equilibrium'}-names),
            'has_H_history':'bin.cgyro.hb' in names or 'out.cgyro.hb' in names,
            'note':'H 结构图需要 bin.cgyro.hb（或 out.cgyro.hb）及 out.cgyro.time、out.cgyro.grids、out.cgyro.equilibrium。请打开原计算目录。'}

def execute(source, types, options, utility=None):
    source=Path(source).expanduser().resolve()
    if not source.is_dir():raise ValueError('请选择原生算例目录。')
    if utility is not None and utility not in UTILITIES:raise ValueError('未知工具')
    if not utility and (not types or not set(types)<=PLOTS.keys()):raise ValueError('请选择官方绘图类型。')
    rid=uuid.uuid4().hex[:12];out=DATA/'reports'/rid;out.mkdir(parents=True)
    spec=dict(id=rid,source=str(source),types=types,options=options,utility=utility,root=str(root()),output=str(out))
    dump(out/'request.json',spec)
    env=dict(os.environ,MPLBACKEND='Agg',PYTHONIOENCODING='utf-8',OPENBLAS_NUM_THREADS='1')
    p=subprocess.run([sys.executable,str(HERE/'official_worker.py'),str(out/'request.json')],env=env,cwd=out,capture_output=True,timeout=900)
    log=p.stdout.decode('utf-8',errors='replace')+p.stderr.decode('utf-8',errors='replace')
    (out/'execution.log').write_text(log,encoding='utf-8')
    if p.returncode or not (out/'result.json').exists():raise RuntimeError('官方工具执行未完成：\n'+log[-7000:]+'\n日志：'+str(out/'execution.log'))
    result=read(out/'result.json');result['output']=str(out)
    return result
