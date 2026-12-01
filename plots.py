"""Report contract: native-data comparisons, explicit statistics, editable PDF.

Compare grid / parameter dependence without inferring a physical mechanism.
Frequency: final for frequency stops, last-20 mean/range otherwise (not CI).
Maps: native complex interpolation, log magnitude and phase; no extrapolation.
Export: PDF + PNG pages + CSV source summary + JSON analysis settings.
"""
import csv
import io
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from plot_style import COLORS, CMAP, DEFAULTS, configure, finish, panel_size
from matplotlib.colors import Normalize
from matplotlib.lines import Line2D
import fitz
from core import DATA, HERE, dump
from diagnostics import load_result, summarize, physical_key, dmd

STATUS={'freq_stop':'频率停止','time_limit':'达到时间上限','incomplete':'尚未结束','unknown':'停止原因未知'}
configure()

def settings(cfg):
    return f"ky={cfg['KY']:g}    E_MAX={cfg['E_MAX']:g}    β={cfg['BETAE_UNIT']:g}    νee={cfg['NU_EE']:g}    SCALE_TRAP={cfg.get('SCALE_TRAP',1):g}"

def header(fig,title,sub):
    fig.suptitle(title,x=.07,y=.97,ha='left',fontsize=20,weight='bold')
    fig.text(.07,.91,sub,fontsize=10,color='#526d78',va='top')

def refs(data, grid=(24,48)):
    result={}
    for d in data:
        if d['status']=='freq_stop' and (d['cfg']['N_ENERGY'],d['cfg']['N_XI'])==tuple(grid):
            key=physical_key(d['cfg'])
            if key in result: raise ValueError(f'同一物理设置有多份 {grid[0]}×{grid[1]} 参考；请选择其中一份')
            result[key]=d
    return result

def frequency_pages(data, axis):
    groups=defaultdict(list)
    for d in data: groups[physical_key(d['cfg'],[axis])].append(d)
    for entries in groups.values():
        fig,axes=plt.subplots(1,2,figsize=panel_size(1,2,report=True));fig.subplots_adjust(left=.10,right=.96,bottom=.25,top=.73,wspace=.45)
        c=entries[0]['cfg']; subtitle=settings(c)+f'    横轴：{axis}'
        header(fig,'线性实频与增长率',subtitle)
        lines=defaultdict(list)
        for d in entries:
            grid=(int(d['cfg']['N_ENERGY']),int(d['cfg']['N_XI']))
            # When a grid coordinate is the x-axis, group by the other coordinate only.
            key=tuple((k,d['cfg'][k]) for k in ('N_ENERGY','N_XI') if k!=axis)
            lines[key].append(d)
        for j,(key,ds) in enumerate(sorted(lines.items())):
            ds.sort(key=lambda d:d['cfg'][axis]); color=COLORS[j%len(COLORS)]
            label='  '.join(f'{k}={v:g}' for k,v in key); x=[d['cfg'][axis] for d in ds]
            unique=len(x)==len(set(x))
            for k,ax in enumerate(axes):
                metric=('omega','gamma')[k]; rows=[summarize(d) for d in ds]; y=[r[metric] for r in rows]
                ax.plot(x,y,color=color,ls='-' if unique and len(x)>1 else '',label=label,lw=DEFAULTS['line_width'])
                for xx,yy,row in zip(x,y,rows):
                    solid=row['status']=='freq_stop'
                    ax.errorbar(xx,yy,yerr=[[yy-row[metric+'_min']],[row[metric+'_max']-yy]],fmt='o',
                        color=color,mfc=color if solid else 'white',ms=DEFAULTS['marker_size'],capsize=3,lw=DEFAULTS['line_width'])
        for ax,label in zip(axes,(r'$\omega_r a/c_{sD}$',r'$\gamma a/c_{sD}$')):
            ax.set_xlabel(axis);ax.set_ylabel(label);ax.grid(axis='y',color='#dce5e8',lw=.6)
        axes[0].legend(fontsize=8,loc='best')
        fig.text(.08,.08,'实心：频率停止，取末帧；空心：未频率收敛，取末 20 次输出均值。竖线为该窗口最小–最大范围。',fontsize=10)
        yield '实频 / 增长率 / '+settings(c),finish(fig)

def heatmaps(data, reference):
    groups=defaultdict(list)
    for d in data: groups[physical_key(d['cfg'])].append(d)
    for key,ds in groups.items():
        ref=reference.get(key)
        if ref is None or abs(ref['freq'][-1,1])<1e-12: continue
        es=sorted({d['cfg']['N_ENERGY'] for d in ds}); xs=sorted({d['cfg']['N_XI'] for d in ds})
        mat=np.full((len(es),len(xs)),np.nan); seen=set()
        for d in ds:
            cell=es.index(d['cfg']['N_ENERGY']),xs.index(d['cfg']['N_XI'])
            if cell in seen: raise ValueError('同一网格有重复结果，请取消重复选择')
            seen.add(cell); mat[cell]=100*(summarize(d)['gamma']/ref['freq'][-1,1]-1)
        fig,ax=plt.subplots(figsize=panel_size(report=True));fig.subplots_adjust(left=.18,right=.92,top=.72,bottom=.28)
        header(fig,'相对细网格末帧的增长率偏差',settings(ds[0]['cfg']))
        cap=max(1,float(np.nanmax(abs(mat)))); im=ax.imshow(mat,cmap=CMAP,vmin=-cap,vmax=cap,aspect='auto')
        ax.set_xticks(range(len(xs)),[str(int(x)) for x in xs]);ax.set_yticks(range(len(es)),[str(int(e)) for e in es])
        ax.set_xlabel(r'$N_\xi$');ax.set_ylabel(r'$N_E$')
        for (i,j),v in np.ndenumerate(mat):
            if np.isfinite(v): ax.text(j,i,f'{v:+.1f}%',ha='center',va='center',color='white' if abs(v)>.6*cap else '#173641',fontsize=9)
        fig.colorbar(im,ax=ax,label='相对偏差 (%)')
        fig.text(.10,.05,f"参考：同物理设置 {ref['cfg']['N_ENERGY']:g}×{ref['cfg']['N_XI']:g}，t={ref['t'][-1]:g}，γ={ref['freq'][-1,1]:.8f}；空白格无所选数据。")
        yield '网格误差 / '+settings(ds[0]['cfg']),finish(fig)

def time_pages(data,reference,start):
    from scipy.signal import find_peaks
    for d in data:
        if d['status']=='freq_stop': continue
        use=d['t']>=start
        if not np.any(use): continue
        t=d['t'][use];f=d['freq'][use]
        fig,axes=plt.subplots(2,1,figsize=panel_size(2,1,report=True),sharex=True);fig.subplots_adjust(left=.22,right=.95,top=.80,bottom=.16,hspace=.35)
        c=d['cfg']; header(fig,'未收敛算例的频率时间演化',settings(c)+f"    {int(c['N_ENERGY'])}×{int(c['N_XI'])}")
        for k,ax in enumerate(axes): ax.plot(t,f[:,k],c=COLORS[0],lw=DEFAULTS['line_width']); ax.grid(axis='y',color='#dce5e8');ax.set_ylabel(('ωr a/csD','γ a/csD')[k])
        ref=reference.get(physical_key(c))
        if ref is not None:
            for k,ax in enumerate(axes): ax.axhline(ref['freq'][-1,k],color=COLORS[1],ls='--',label=f"{ref['cfg']['N_ENERGY']:g}×{ref['cfg']['N_XI']:g} 末帧");ax.legend(loc='best')
        peaks,_=find_peaks(-f[:,1],prominence=max(float(np.ptp(f[:,1]))*.05,1e-10))
        axes[1].plot(t[peaks],f[peaks,1],'v--',color=COLORS[2],lw=DEFAULTS['line_width'],ms=DEFAULTS['marker_size'])
        for j in peaks[:15]: axes[1].annotate(f't={t[j]:g}',(t[j],f[j,1]),xytext=(0,8),textcoords='offset points',ha='center',va='bottom',fontsize=8)
        axes[1].set_xlabel(r'$t c_{sD}/a$')
        fig.text(.10,.035,'谷底检测：显著性 ≥ 当前展示区间增长率极差的 5%；仅标记，不平滑原始数据。',fontsize=9)
        yield '时间演化 / '+str(c['N_ENERGY'])+'×'+str(c['N_XI'])+' / '+settings(c),finish(fig)

def velocity_pages(data,pixels=512,ion_species=0,phase_lines=True):
    path=HERE/'numerics'
    if str(path) not in sys.path: sys.path.insert(0,str(path))
    from velocity import Snapshot,draw_panel,log10_amplitude,snapshot_panel,add_phase_lines,PHASE_CMAP,PHASE_NORM,reconstruct_group
    from types import SimpleNamespace
    groups=defaultdict(list)
    for d in data:
        if d['response'] is None: continue
        c=d['cfg']
        if not 0<=ion_species<int(c['N_SPECIES']) or c.get(f'Z_{ion_species+1}',0)<=0:
            raise ValueError('所选离子索引必须存在且电荷为正（索引从 0 开始）')
        groups[physical_key(c)].append(d)
    for entries in groups.values():
        cfg=entries[0]['cfg']; electrons=[i for i in range(int(cfg['N_SPECIES'])) if cfg.get(f'Z_{i+1}',0)<0]
        if len(electrons)>1:raise ValueError('发现多个负电荷物种，不能自动确定电子')
        species=[ion_species]+electrons; nrows=3 if electrons else 1
        entries.sort(key=lambda d:(d['cfg']['N_ENERGY'],d['cfg']['N_XI']))
        for offset in range(0,len(entries),5):
            chunk=entries[offset:offset+5]; panels=[]
            for d in chunk:
                m=dict(d['meta']);m.update(case=d['source'],ky=d['cfg']['KY'],t_end=float(d['t'][-1]),status=d['status'])
                if not all(k in m for k in ('theta','xi_tp')): raise ValueError('速度空间 NPZ 缺少 theta / xi_tp')
                snap=Snapshot(m,np.sqrt(d['energy']),d['xi'],d['response'][species])
                if electrons:panels.append(snapshot_panel(snap,d['cfg']['E_MAX'],pixels))
                else:
                    x,y,_=reconstruct_group([snap],d['cfg']['E_MAX'],pixels,np.inf)
                    panels.append(SimpleNamespace(case=snap,coordinates=(x,y)))
            n=len(chunk)
            fig=plt.figure(figsize=panel_size(nrows,n,report=True)); gs=fig.add_gridspec(nrows,n+1,left=.18 if n==1 else .09,right=.88,bottom=.20 if nrows==1 else .13,top=.72 if nrows==1 else .85,width_ratios=[1]*n+[.045],hspace=.34,wspace=.17)
            header(fig,'离子与电子速度空间响应' if electrons else '离子速度空间响应',settings(chunk[0]['cfg'])+f'    离子索引={ion_species}')
            fig.text(.07,.84 if nrows==1 else .875,r'$R_s=H_{s,code}/\phi_{ref}$',va='top')
            # Keep ion/electron scales separate; same scale for columns of this page.
            caps=[max(0,math.ceil(math.log10(max(1e-300,max(float(abs(d['response'][s]).max()) for d in chunk)))*2)/2) for s in species]
            norms=[Normalize(-3,caps[0])]+([PHASE_NORM,Normalize(-4,caps[1])] if electrons else [])
            cmaps=[CMAP,PHASE_CMAP,CMAP]
            for col,(d,panel) in enumerate(zip(chunk,panels)):
                for row in range(nrows):
                    ax=fig.add_subplot(gs[row,col]);s=0 if row==0 else 1
                    values=panel.phase if row==1 else log10_amplitude(panel.case.image[s])
                    im=draw_panel(ax,panel.case,s,d['cfg']['E_MAX'],panel.coordinates,norms[row],values=values,cmap=cmaps[row],node_alpha=.15,hatch_color='#304959')
                    if row>0 and phase_lines: add_phase_lines(ax,im,panel)
                    if row==0: ax.set_title(f"{int(d['cfg']['N_ENERGY'])} × {int(d['cfg']['N_XI'])}\nt={d['t'][-1]:g}   γ={d['freq'][-1,1]:.5f}",fontsize=11,pad=12)
                    if col==0: ax.set_ylabel(['离子对数幅值','电子幅角','电子对数幅值'][row]+'\n'+r'$v_\perp/v_{th,s}$',fontsize=10)
                    else: ax.tick_params(labelleft=False)
                    ax.tick_params(labelbottom=row==nrows-1)
                    if row==nrows-1: ax.set_xlabel(r'$v_\parallel/v_{th,s}$')
                # Colorbars are populated below once per row.
            for row in range(nrows):
                bar=fig.colorbar(plt.cm.ScalarMappable(norm=norms[row],cmap=cmaps[row]),cax=fig.add_subplot(gs[row,-1]))
                if row==1: bar.set_ticks(np.linspace(-np.pi,np.pi,5),labels=[r'$-\pi$',r'$-\pi/2$','0',r'$+\pi/2$',r'$+\pi$'])
                bar.ax.set_title('rad' if row==1 else r'$\log_{10}|R_s|$',fontsize=9)
            handles=([Line2D([],[],c='#e5ac40',label=r'$+\pi/2$'),Line2D([],[],c='#54b7d2',ls='-.',label=r'$-\pi/2$')] if electrons and phase_lines else [])+[Line2D([],[],c='#ce2684',ls='--',label='原几何俘获–通行参考线')]
            fig.legend(handles=handles,loc='lower left',bbox_to_anchor=(.08,.047),ncol=3,frameon=False)
            fig.text(.09,.028,'末帧瞬时响应；先重建复响应，再取幅角/幅值。白点为原生节点；斜线为超色标。SCALE_TRAP 改变时品红线仅作原几何参考。',fontsize=9)
            yield '速度空间 / '+settings(chunk[0]['cfg'])+f' / {offset//5+1}',finish(fig,preserve_lines=True)

def dmd_page(row,options,out):
    record,extra=dmd(row['source'],int(options.get('rank',2)),float(options.get('start',20)),
                     float(options.get('train_fraction',.75)),memory_limit_mb=options.get('native',{}).get('memory_limit_mb',1024))
    dump(out/(row['id']+'_dmd.json'),record)
    np.savez_compressed(out/(row['id']+'_dmd.npz'),**extra)
    fig,axes=plt.subplots(1,3,figsize=panel_size(1,3,report=True));fig.subplots_adjust(top=.75,bottom=.27,wspace=.45)
    header(fig,'未收敛算例的 DMD 分解',settings(row['config'])+f"    {row['ne']}×{row['nxi']}    秩={record['rank_used']}")
    poles=record['poles']; amps=np.array([x['amplitude_final'] for x in poles]); ratios=amps/amps.sum()
    axes[0].scatter([p['omega'] for p in poles],[p['gamma'] for p in poles],s=40+200*ratios,c=np.arange(len(poles)),cmap=CMAP)
    for j,p in enumerate(poles):
        right=p['omega']>np.mean(axes[0].get_xlim());top=p['gamma']>np.mean(axes[0].get_ylim())
        axes[0].annotate(str(j+1),(p['omega'],p['gamma']),xytext=(-6 if right else 6,-8 if top else 6),textcoords='offset points',ha='right' if right else 'left',va='top' if top else 'bottom')
    axes[0].set(xlabel='ωr a/csD',ylabel='γ a/csD',title='复频率')
    for j,a in enumerate(extra['amplitude']): axes[1].semilogy(extra['t'],a,label=f'分量 {j+1}')
    axes[1].set(xlabel='t csD/a',ylabel='复电势分量范数',title='分量演化');axes[1].legend(fontsize=8)
    axes[2].semilogy(extra['t'],np.maximum(extra['point_error'],1e-16));axes[2].axvline(record['train_end'],color=COLORS[1],ls='--')
    axes[2].set(xlabel='t csD/a',ylabel='逐帧相对误差',title='重建与留出验证')
    e=record['holdout_error']['point_relative_rms']; fig.text(.07,.13,f"训练至 t={record['train_end']:g}；其后数据只用于验证。留出逐帧 RMS 相对误差：{e:.3%}。",fontsize=11)
    fig.text(.07,.08,'使用完整复电势，不对 H/φ 做 DMD。此页为用户指定秩的分解；模态幅值占比不是能量占比。',fontsize=10)
    return 'DMD / '+row['label'],finish(fig)

def report(rows,options):
    import uuid
    rid=uuid.uuid4().hex[:12];out=DATA/'reports'/rid;out.mkdir(parents=True)
    kinds=options.get('kinds',['frequency','velocity','time'])
    data=[load_result(r['source'],load_velocity='velocity' in kinds) for r in rows]
    grid=tuple(options.get('reference_grid',[24,48]))
    if len(grid)!=2 or any(int(v)!=v or v<1 for v in grid):raise ValueError('参考网格应为两个正整数')
    reference=refs(data,grid)
    kinds=options.get('kinds',['frequency','velocity','time'])
    if not set(kinds)<= {'frequency','grid_error','velocity','time','dmd'} or not kinds: raise ValueError('请选择报告内容')
    axis=options.get('axis','KY')
    if not data or any(axis not in d['cfg'] for d in data): raise ValueError('横轴参数必须存在于所有所选算例的输入中')
    pages=[];warnings=[]
    if 'frequency' in kinds:
        pages.extend(frequency_pages(data,axis))
        if not options.get('separate_grid_error',False):pages.extend(heatmaps(data,reference))
    if 'grid_error' in kinds:pages.extend(heatmaps(data,reference))
    if 'time' in kinds: pages.extend(time_pages(data,reference,float(options.get('start',20))))
    if 'velocity' in kinds:
        pixels=int(options.get('pixels',512))
        if not 64<=pixels<=2048:raise ValueError('重建采样数应在 64–2048 之间')
        pages.extend(velocity_pages(data,pixels=pixels,ion_species=int(options.get('ion_species',0)),
                                    phase_lines=options.get('phase_lines',True)))
        for row,result in zip(rows,data):
            if result['response'] is None:
                error=result['meta'].get('velocity_error','缺少 H 数据')
                warnings.append(row['label']+'：速度空间未绘制；'+error)
    if 'dmd' in kinds:
        for r in rows:
            if r['status']=='freq_stop': continue
            if not r['fields']: warnings.append(r['label']+'：没有完整复电势历史，未做 DMD');continue
            pages.append(dmd_page(r,options,out))
    if not pages:
        raise ValueError('\n'.join(warnings) or '所选算例不具备这些诊断的数据。检查 H / 场输出开关和下载选项。')
    # A visible directory and PDF bookmarks, page numbers and source-data tables.
    ncontents=math.ceil(len(pages)/18);front=[]
    for part in range(ncontents):
        fig=plt.figure(figsize=panel_size(2,2,report=True));header(fig,'CGYRO 线性诊断报告 / 目录',f'{len(rows)} 个算例    {len(pages)} 个诊断页    频率与速度空间采用各自明确的取值方式')
        for j,(title,_) in enumerate(pages[part*18:(part+1)*18]):
            fig.text(.08,.82-j*.035,title[:110],fontsize=9);fig.text(.94,.82-j*.035,str(ncontents+part*18+j+1),ha='right',fontsize=9)
        fig.text(.08,.09,'所选数据、处理选项和缺失项记录在 report.json；数值汇总见 summary.csv。',fontsize=10)
        fig.text(.08,.05,f'缺少诊断的条目数：{len(warnings)}；参考线仅匹配同物理设置、已频率收敛的 {grid[0]}×{grid[1]} 算例。',fontsize=10)
        front.append(('目录',fig))
    allpages=front+pages;book=fitz.open(); toc=[]
    for i,(title,fig) in enumerate(allpages,1):
        fig.text(.96,.012,f'{i} / {len(allpages)}',ha='right',fontsize=8)
        finish(fig,preserve_lines=True)
        fig.savefig(out/f'page_{i:03d}.png',dpi=DEFAULTS['export_dpi'],facecolor='white')
        b=io.BytesIO();fig.savefig(b,format='pdf',dpi=DEFAULTS['export_dpi'],facecolor='white');plt.close(fig)
        page=fitz.open(stream=b.getvalue(),filetype='pdf');book.insert_pdf(page);page.close();toc.append([1,title,i])
    book.set_toc(toc);book.set_metadata({'title':'CGYRO 线性诊断报告','author':'CGYRO Linear Workbench'});book.save(out/'report.pdf',deflate=True);book.close()
    columns=['label','ne','nxi','ky','beta','nu','trap','emax','status','t_end','omega','gamma','omega_last','gamma_last','statistic','source']
    with (out/'summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=columns,extrasaction='ignore');w.writeheader();w.writerows(rows)
    manifest=dict(id=rid,pages=len(allpages),case_count=len(rows),options=options,warnings=warnings,sources=rows)
    dump(out/'report.json',manifest)
    return dict(id=rid,pages=len(allpages),warnings=warnings,path=str(out/'report.pdf'),preview=str(out/'page_001.png'))
