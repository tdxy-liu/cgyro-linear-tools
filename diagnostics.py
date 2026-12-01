"""Native scalar / final velocity readers and a validated exact-DMD adapter."""
import json
from pathlib import Path
import numpy as np
from scipy.interpolate import CubicSpline
from core import HERE, gen_config, module

# Deliberately keep all physical coefficients in the grouping key.
NUMERICAL={'N_ENERGY','N_XI','MAX_TIME','FREQ_TOL','DELTA_T','ERROR_TOL','PRINT_STEP',
           'H_PRINT_FLAG','FIELD_PRINT_FLAG','THETA_PLOT','HIPREC_FLAG','RESTART_STEP',
           'RESTART_PRESERVATION_MODE','SILENT_FLAG','MPIIO_STRIPE_FACTOR','MPIIO_SMALL_STRIPE_FACTOR'}

def physical_key(cfg, excluding=()):
    return tuple(sorted((k,float(v)) for k,v in cfg.items() if k not in NUMERICAL and k not in excluding))

def load_result(source, load_velocity=True):
    path=Path(source); response=None; energy=None; xi=None; meta={}
    if path.suffix=='.npz':
        with np.load(path,allow_pickle=False) as z:
            if not {'t','freq','config'}<=set(z.files): raise ValueError('不是带 config/t/freq 的标准算例 NPZ')
            t=z['t'].copy(); freq=z['freq'].copy(); cfg=json.loads(z['config'].item())
            if 'metadata' in z: meta=json.loads(z['metadata'].item())
            meta['velocity_available']='response' in z.files
            if load_velocity and 'response' in z:
                response=z['response'].copy(); energy=z['energy'].copy(); xi=z['xi'].copy()
        status=meta.get('status','unknown')
    else:
        folder=path if path.is_dir() else path.parent
        cfg=gen_config(folder/'input.cgyro.gen')
        t=np.loadtxt(folder/'out.cgyro.time',ndmin=2)[:,0]
        if (folder/'out.cgyro.freq').exists():freq=np.loadtxt(folder/'out.cgyro.freq',ndmin=2)
        else:freq=np.fromfile(folder/'bin.cgyro.freq',dtype='<f8' if cfg.get('HIPREC_FLAG',0) else '<f4').reshape(-1,2)
        info=(folder/'out.cgyro.info').read_text(errors='replace') if (folder/'out.cgyro.info').exists() else ''
        exits=[s for s in info.splitlines() if s.strip().startswith('EXIT:')]
        last=exits[-1] if exits else ''
        status='freq_stop' if last.strip()=='EXIT: (CGYRO) Linear converged' else 'time_limit' if last.strip()=='EXIT: (CGYRO) Linear terminated at max time' else 'incomplete'
        # Field layout errors are explicit and never silently treated as a velocity result.
        meta['velocity_available']=(folder/'hb_midplane_final.c8').exists() or (folder/'bin.cgyro.hb').exists()
        if load_velocity and meta['velocity_available']:
            try:
                response,energy,xi,meta=velocity(folder,cfg,len(t))
            except Exception as e: meta['velocity_error']=str(e)
    if cfg.get('NONLINEAR_FLAG',0)!=0 or cfg.get('N_TOROIDAL',1)!=1:raise ValueError('本工具只接受单 ky 线性算例')
    if t.ndim!=1 or freq.shape!=(len(t),2) or not len(t) or not np.isfinite(freq).all() or not np.isfinite(t).all() or np.any(np.diff(t)<=0):
        raise ValueError('时间与频率输出不对齐、非有限或时间不递增')
    if response is not None:
        ne,nx,ns=[int(cfg[k]) for k in ('N_ENERGY','N_XI','N_SPECIES')]
        if response.shape!=(ns,ne,nx) or not np.isfinite(response).all(): raise ValueError('复响应尺寸或数据无效')
        if np.any(np.diff(energy)<=0) or np.any(np.diff(xi)<=0): raise ValueError('原生节点必须递增')
    return dict(source=str(path),t=t,freq=freq,cfg=cfg,status=status,meta=meta,response=response,energy=energy,xi=xi)

def summarize(d):
    cfg=d['cfg']; final=d['freq'][-1]; tail=d['freq'][-1:] if d['status']=='freq_stop' else d['freq'][-20:]
    avg=tail.mean(axis=0)
    path=Path(d['source']);folder=path if path.is_dir() else path.parent
    return dict(label=d['meta'].get('case',folder.name),config=cfg,
        ne=int(cfg['N_ENERGY']),nxi=int(cfg['N_XI']),ky=float(cfg['KY']),
        beta=float(cfg['BETAE_UNIT']),nu=float(cfg['NU_EE']),trap=float(cfg.get('SCALE_TRAP',1)),
        emax=float(cfg['E_MAX']),t_end=float(d['t'][-1]),status=d['status'],samples=len(d['t']),
        omega=float(avg[0]),gamma=float(avg[1]),omega_last=float(final[0]),gamma_last=float(final[1]),
        omega_min=float(tail[:,0].min()),omega_max=float(tail[:,0].max()),
        gamma_min=float(tail[:,1].min()),gamma_max=float(tail[:,1].max()),
        statistic='末帧' if d['status']=='freq_stop' else f'末 {len(tail)} 次均值（未频率收敛）',
        velocity=d['response'] is not None or d['meta'].get('velocity_available',False),velocity_error=d['meta'].get('velocity_error'),
        fields=(folder/'bin.cgyro.phib').exists())

def velocity(folder,cfg,nt):
    if (folder/'bin.cgyro.hb').exists() and not (folder/'hb_midplane_final.c8').exists():
        from hreader import read_slice
        d=read_slice(folder)
        if d['meta']['frame_index']!=nt-1:raise ValueError('末时刻 H/场未完整写出；请使用 H 浏览器选择已有完整帧')
        return d['response'],d['energy'],d['xi'],d['meta']
    required=dict(N_TOROIDAL=1,NONLINEAR_FLAG=0,VELOCITY_ORDER=1,HIPREC_FLAG=1,BOX_SIZE=1,PROFILE_MODEL=1,PX0=0)
    if any(cfg.get(k)!=v for k,v in required.items()): raise ValueError('当前原生 H 读取器仅支持单 ky、BOX_SIZE=1、PROFILE_MODEL=1、VELOCITY_ORDER=1、HIPREC=1、PX0=0')
    ne,nx,ns,nr,nth=[int(cfg[k]) for k in ('N_ENERGY','N_XI','N_SPECIES','N_RADIAL','N_THETA')]
    if cfg['THETA_PLOT']!=nth: raise ValueError('速度空间重建要求 THETA_PLOT=N_THETA')
    grid=np.loadtxt(folder/'out.cgyro.grids').ravel(); radial=grid[11:11+nr]
    if tuple(grid[:8])!=(1,ns,cfg['N_FIELD'],nr,nth,ne,nx,1): raise ValueError('grids 头部不匹配')
    geo=np.fromfile(folder/'bin.cgyro.geo','<f8').reshape(-1,nth)
    theta=geo[0]; b=np.abs(geo[2]); ith=int(np.argmin(abs(theta)))
    q=abs(cfg['Q'])*cfg['IPCCW']*cfg['BTCCW']
    if q*cfg['S']<=0: raise ValueError('当前 ballooning 反变换尚未验证 q*S<=0')
    undo=np.exp(2j*np.pi*radial*q)
    def final(name,dtype,shape):
        size=int(np.prod(shape))*np.dtype(dtype).itemsize; path=folder/name
        cached=folder/(name+'.final')
        if cached.exists(): raw=cached.read_bytes()
        else:
            if path.stat().st_size!=nt*size: raise ValueError(name+' 帧数与时间输出不匹配')
            with path.open('rb') as f: f.seek(-size,2); raw=f.read(size)
        if len(raw)!=size: raise ValueError(name+' 末帧尺寸错误')
        return np.frombuffer(raw,dtype).reshape(shape)
    phi=final('bin.cgyro.phib','<c16',(nr,nth))*undo[:,None]
    native=final('bin.cgyro.kxky_phi','<c16',(nth,nr))
    np.testing.assert_allclose(phi,native.T,atol=1e-12,rtol=3e-6)
    ref=phi[:,ith].sum()
    if abs(ref)<=1e-10*abs(phi[:,ith]).sum(): raise ValueError('phi_ref 接近零，不能稳定归一化')
    slab=folder/'hb_midplane_final.c8'
    h=np.fromfile(slab,'<c8').reshape(ne,nx,ns,nr) if slab.exists() else final('bin.cgyro.hb','<c8',(ne,nx,ns,nr,nth))[...,ith]
    response=np.einsum('exsp,p->sex',h,undo)/ref
    energy=np.loadtxt(folder/'out.cgyro.egrid',max_rows=ne,usecols=0,ndmin=1)
    xi=np.polynomial.legendre.leggauss(nx)[0]
    j=11+nr+nth
    np.testing.assert_allclose(grid[j:j+ne],energy,rtol=8e-7)
    np.testing.assert_allclose(grid[j+ne:j+ne+nx],xi,atol=8e-8)
    spline=CubicSpline(np.r_[theta,theta[0]+2*np.pi],np.r_[b,b[0]],bc_type='periodic')
    roots=spline.derivative().roots(extrapolate=False); bmax=max(spline(np.r_[theta,roots[np.isfinite(roots)]]))
    return response,energy,xi,dict(theta=float(theta[ith]),xi_tp=float(np.sqrt(max(0,1-b[ith]/bmax))))

def dmd_memory_bytes(samples,features,train_fraction):
    """Conservative working-set estimate for exact SVD and all reconstructed outputs."""
    training=int(samples*train_fraction)-1
    k=min(features,max(0,training))
    complex_bytes=16
    histories=16*complex_bytes*samples*features
    svd_workspace=8*complex_bytes*(k*(features+max(0,training))+k*k)
    return histories+svd_workspace+64*1024**2


def dmd(source,rank=2,start=20,train_fraction=.75,memory_limit_mb=1024):
    d=load_result(source,load_velocity=False); cfg=d['cfg']; p=Path(source);folder=p if p.is_dir() else p.parent
    if not 1<=rank<=32 or not .5<=train_fraction<=.9: raise ValueError('DMD 秩 1–32；训练比例 0.5–0.9')
    nr,nth=int(cfg['N_RADIAL']),int(cfg['N_THETA'])
    if cfg['HIPREC_FLAG']!=1 or cfg['THETA_PLOT']!=nth or cfg['N_TOROIDAL']!=1: raise ValueError('DMD 原生读取要求 HIPREC=1、THETA_PLOT=N_THETA、N_TOROIDAL=1')
    path=folder/'bin.cgyro.phib'
    if not path.exists(): raise ValueError('缺少 bin.cgyro.phib；需 FIELD_PRINT_FLAG=1 并下载场历史')
    expected=len(d['t'])*nr*nth*16
    if path.stat().st_size!=expected: raise ValueError('场历史尺寸与时间输出不一致')
    budget=float(memory_limit_mb)
    if not np.isfinite(budget) or budget<1 or not np.isfinite(start):
        raise ValueError('DMD 时间起点和内存上限必须为有效数值')
    first=int(np.searchsorted(d['t'],start,side='left'))
    estimate=dmd_memory_bytes(len(d['t'])-first,nr*nth,train_fraction)
    if estimate>budget*1024**2:
        raise MemoryError(f'DMD 预计需要 {estimate/1024**2:.0f} MB，超过 {budget:g} MB 内存上限；请缩短时间范围或提高内存上限。')
    engine=module(HERE/'numerics/modal_core.py','workbench_dmd_core')
    phi=np.memmap(path,dtype='<c16',mode='r',shape=(len(d['t']),nr*nth))
    try:
        p=engine.prepare(d['t'][first:],np.asarray(phi[first:]),np.ones(nr*nth),train_fraction=train_fraction)
        if rank>=p['ntrain']-1: raise ValueError('训练样本不足以支持所选秩')
        record,extra=engine.fit(p,rank)
    finally:
        phi._mmap.close()
    record['memory_limit_mb']=budget
    record['estimated_peak_bytes']=estimate
    record['source']=str(path); record['observable']='完整复电势；不是 H/phi 的归一化比值'
    return record,extra
