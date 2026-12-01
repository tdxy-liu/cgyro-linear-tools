"""Native H explorer: lightweight navigation, explicit bounded reads, shared preview/export."""
import json
from pathlib import Path
import sys
from tk_runtime import prepare_tk_runtime
prepare_tk_runtime()
import tkinter as tk
from tkinter import ttk, filedialog
import numpy as np
from core import DATA, HERE, dump
import hreader
from ui_layout import ScrollFrame, FlowRow
from plot_style import CMAP, DEFAULTS, configure, finish, panel_size

VIEWS={'幅角 + 对数幅值':'phase_amplitude','实部 + 虚部':'real_imag','四图对照':'all'}

def describe(source):
    p=Path(source)
    if p.suffix=='.npz':
        with np.load(p,allow_pickle=False) as z:
            cfg=json.loads(z['config'].item());meta=json.loads(z['metadata'].item())
            if 'response' not in z.files:raise ValueError('NPZ 不含复响应')
            t=float(meta.get('t_end',meta.get('time',0)))
        return dict(cfg=cfg,count=1,time=np.array([t]),theta=np.array([meta['theta']]),
                    summary=dict(path=str(p),kind='已导出的单时刻复响应',bytes=p.stat().st_size),species=meta.get('species_indices',list(range(int(cfg['N_SPECIES'])))))
    folder=hreader.folder_of(p)
    if not (folder/'bin.cgyro.hb').exists() and (folder/'hb_midplane_final.c8').exists():
        from diagnostics import load_result
        d=load_result(folder,load_velocity=False);cfg=d['cfg']
        geo=np.fromfile(folder/'bin.cgyro.geo','<f8').reshape(-1,int(cfg['N_THETA']))
        ith=int(np.argmin(abs(geo[0])))
        return dict(cfg=cfg,count=1,time=d['t'][-1:],theta=geo[0,ith:ith+1],species=list(range(int(cfg['N_SPECIES']))),
                    summary=dict(path=str(folder),kind='仅缓存末帧中平面',bytes=(folder/'hb_midplane_final.c8').stat().st_size))
    d=hreader.inspect(p);d['summary']=hreader.public_info(d);d['species']=list(range(int(d['cfg']['N_SPECIES'])))
    return d

def prepare(source,frame,theta,species,pixels):
    p=Path(source);folder=hreader.folder_of(p)
    if p.suffix=='.npz':
        with np.load(p,allow_pickle=False) as z:
            meta=json.loads(z['metadata'].item());cfg=json.loads(z['config'].item())
            mapping=meta.get('species_indices',list(range(int(cfg['N_SPECIES']))))
            d=dict(response=z['response'][[mapping.index(species)]].copy(),energy=z['energy'].copy(),xi=z['xi'].copy(),cfg=cfg,meta=dict(meta,species_indices=[species]),time=np.array([meta.get('t_end',0)]))
    elif not (folder/'bin.cgyro.hb').exists() and (folder/'hb_midplane_final.c8').exists():
        from diagnostics import load_result
        old=load_result(folder)
        if old['response'] is None:raise ValueError(old['meta'].get('velocity_error','没有有效 H'))
        meta=dict(old['meta'],case=str(folder),ky=old['cfg']['KY'],t_end=float(old['t'][-1]),status=old['status'],species_indices=[species],frame_index=len(old['t'])-1)
        d=dict(response=old['response'][[species]],energy=old['energy'],xi=old['xi'],cfg=old['cfg'],meta=meta,time=old['t'][-1:])
    else:d=hreader.read_slice(p,frame,theta,[species])
    sys.path.insert(0,str(HERE/'numerics')) if str(HERE/'numerics') not in sys.path else None
    from velocity import Snapshot,snapshot_panel
    meta=dict(d['meta']);meta.setdefault('case',str(p));meta.setdefault('ky',d['cfg']['KY']);meta.setdefault('status','unknown');meta.setdefault('t_end',float(d['time'][0]))
    snap=Snapshot(meta,np.sqrt(d['energy']),d['xi'],d['response'])
    panel=snapshot_panel(snap,d['cfg']['E_MAX'],pixels,species=0)
    return dict(data=d,panel=panel,source=str(p),species=species,pixels=pixels)

def draw_component(fig,ax,prepared,mode,phase_lines=True,signed_scale='symlog',compact=False):
    from matplotlib.colors import Normalize,SymLogNorm
    from velocity import draw_panel,add_phase_lines,PHASE_CMAP,PHASE_NORM,log10_amplitude
    panel=prepared['panel'];c=prepared['data']['cfg']
    z=panel.case.complex_image; cap=max(float(np.nanmax(abs(z.real))),float(np.nanmax(abs(z.imag))),1e-12)
    signed=SymLogNorm(linthresh=cap*.01,vmin=-cap,vmax=cap) if signed_scale=='symlog' else Normalize(-cap,cap)
    if mode=='phase':values=panel.phase;norm=PHASE_NORM;cmap=PHASE_CMAP;label='幅角 (rad)'
    elif mode=='amplitude':
        values=log10_amplitude(abs(z));finite=values[np.isfinite(values)]
        hi=float(np.ceil(finite.max())) if len(finite) else 0;lo=float(np.floor(finite.min())) if len(finite) else -1
        norm=Normalize(min(lo,hi-1),hi);cmap=CMAP;label=r'$\log_{10}|R_s|$'
    else:values=z.real if mode=='real' else z.imag;norm=signed;cmap=CMAP;label=r'$\mathrm{Re}\,R_s$' if mode=='real' else r'$\mathrm{Im}\,R_s$'
    im=draw_panel(ax,panel.case,0,c['E_MAX'],panel.coordinates,norm,values=values,cmap=cmap,node_alpha=.18)
    if phase_lines:add_phase_lines(ax,im,panel)
    ax.set(xlabel=r'$v_\parallel/v_{th,s}$',ylabel=r'$v_\perp/v_{th,s}$',title=label)
    ax.title.set_fontsize(10);ax.xaxis.label.set_fontsize(9);ax.yaxis.label.set_fontsize(9)
    bar=fig.colorbar(im,cax=ax.inset_axes([1.03,0,.045,1])) if compact else fig.colorbar(im,ax=ax,shrink=.9,pad=.025)
    if mode=='phase':bar.set_ticks(np.linspace(-np.pi,np.pi,5),labels=[r'$-\pi$',r'$-\pi/2$','0',r'$+\pi/2$',r'$+\pi$'])
    if mode in ('real','imag') and signed_scale=='symlog':
        ticks=[-cap,-cap/10,0,cap/10,cap]
        bar.set_ticks(ticks,labels=[f'{v:.3g}' for v in ticks]);bar.minorticks_off()

def figure(prepared,view='phase_amplitude',phase_lines=True,signed_scale='symlog'):
    # Same figure object is used in the Tk canvas and PDF/PNG export.
    configure()
    from matplotlib.figure import Figure
    from matplotlib.colors import Normalize,SymLogNorm
    from matplotlib.lines import Line2D
    from velocity import draw_panel,add_phase_lines,PHASE_CMAP,PHASE_NORM,log10_amplitude
    d=prepared['data'];panel=prepared['panel'];c=d['cfg'];meta=panel.case.meta
    modes=list(view) if isinstance(view,(list,tuple)) else ['phase','amplitude'] if view=='phase_amplitude' else ['real','imag'] if view=='real_imag' else ['phase','amplitude','real','imag']
    if not modes or not set(modes)<={'phase','amplitude','real','imag'}:raise ValueError('未知 H 响应分量')
    fig=Figure(figsize=panel_size(2 if len(modes)>2 else 1,2 if len(modes)>1 else 1,report=True),dpi=DEFAULTS['figure_dpi'])
    axes=np.asarray(fig.subplots(2 if len(modes)>2 else 1,2 if len(modes)>1 else 1)).ravel();fig.subplots_adjust(left=.18 if len(modes)==1 else .08,right=.88 if len(modes)==1 else .94,top=.75 if len(modes)==1 else .78,bottom=.30 if len(modes)==1 else .20,wspace=.36,hspace=.85)
    for unused in axes[len(modes):]:unused.set_visible(False)
    s=prepared['species'];species_name='电子' if c.get(f'Z_{s+1}',1)<0 else f'离子 {s+1}'
    fig.suptitle(species_name+r'  $R_s=H_{s,code}/\phi_{ref}$',x=.08,ha='left',y=.97,fontsize=16)
    fig.text(.08,.85,f"ky={c['KY']:g}   {int(c['N_ENERGY'])} × {int(c['N_XI'])}   E_MAX={c['E_MAX']:g}   t={meta['t_end']:g}   θ={meta['theta']:.6g} rad   x=0",fontsize=10,va='top')
    for ax,mode in zip(axes,modes):
        draw_component(fig,ax,prepared,mode,phase_lines,signed_scale)
    handles=([Line2D([],[],c='#e5ac40',label=r'$+\pi/2$'),Line2D([],[],c='#54b7d2',ls='-.',label=r'$-\pi/2$')] if phase_lines else [])
    handles+=[Line2D([],[],c='#ce2684',ls='--',label='原几何俘获–通行边界')]
    fig.legend(handles=handles,loc='lower left',bbox_to_anchor=(.07,.19 if len(modes)==1 else .065),ncol=2 if len(modes)==1 else 3,frameon=False,fontsize=9)
    note='先重建复响应再取幅角/幅值；白点为原节点。'
    if set(modes)&{'real','imag'}:note+=' 实虚部共用对称色标；'+('symlog 线性阈值=最大绝对值的 1%。' if signed_scale=='symlog' else '线性色标。')
    fig.text(.08,.02,note,fontsize=8)
    return finish(fig,preserve_lines=True)

def comparison_figure(entries, phase_lines=True, signed_scale='symlog', columns=2):
    """Arrange selected species/components without resampling or changing norms."""
    configure()
    from matplotlib.figure import Figure
    from matplotlib.lines import Line2D
    count=len(entries);columns=min(columns,count);rows=(count+columns-1)//columns
    fig=Figure(figsize=panel_size(rows,columns),dpi=DEFAULTS['figure_dpi'])
    axes=np.asarray(fig.subplots(rows,columns,squeeze=False)).ravel()
    fig.subplots_adjust(left=.08,right=.91,bottom=.18 if rows==1 else .09,top=.76 if rows==1 else .88,wspace=.60,hspace=1.0)
    fig.suptitle(r'H / φ 速度空间响应   $R_s=H_{s,code}/\phi_{ref}$',x=.08,y=.97,ha='left')
    for ax,(prepared,mode) in zip(axes,entries):
        draw_component(fig,ax,prepared,mode,phase_lines,signed_scale,compact=True)
        cfg=prepared['data']['cfg'];meta=prepared['panel'].case.meta;s=prepared['species']
        label='电子' if cfg.get(f'Z_{s+1}',1)<0 else f'离子 {s+1}'
        ax.set_title(f"{label}  /  {int(cfg['N_ENERGY'])} × {int(cfg['N_XI'])}  /  ky={cfg['KY']:g}\n"+
                     ax.get_title()+f"\nt={meta['t_end']:g}  θ={meta['theta']:.4g}")
    for ax in axes[count:]:ax.set_visible(False)
    handles=([Line2D([],[],c='#e5ac40',label=r'$+\pi/2$'),Line2D([],[],c='#54b7d2',ls='-.',label=r'$-\pi/2$')] if phase_lines else [])
    handles.append(Line2D([],[],c='#ce2684',ls='--',label='原几何俘获–通行边界'))
    fig.legend(handles=handles,loc='lower center',bbox_to_anchor=(.5,.025),ncol=min(3,len(handles)),frameon=False)
    return finish(fig,preserve_lines=True)


class HExplorer:
    def __init__(self,app,parent):
        self.app=app;self.info=None;self.prepared=None;self.canvas=None;self.toolbar=None;self.fig=None;self.pending_selection=None
        self.source=tk.StringVar();self.frame=tk.StringVar(value='-1');self.theta=tk.StringVar(value='0');self.species=tk.StringVar(value='0')
        self.view=tk.StringVar(value='四图对照');self.pixels=tk.StringVar(value='512');self.scale=tk.StringVar(value='symlog');self.lines=tk.BooleanVar(value=True)
        top=ttk.Frame(parent);top.pack(fill='x')
        ttk.Entry(top,textvariable=self.source).pack(side='left',fill='x',expand=True,padx=(0,6))
        app.button(top,'算例目录',self.browse);app.button(top,'响应 NPZ',self.browse_npz);app.button(top,'读取目录信息',self.inspect)
        actions=FlowRow(parent);actions.pack(side='bottom',fill='x',pady=(6,0))
        app.button(actions,'读取切片并绘图',self.draw,True);app.button(actions,'导出 PDF / PNG',self.export_figure)
        app.button(actions,'导出切片 NPZ',self.export_data);app.button(actions,'来源信息',self.provenance)
        app.button(actions,'清空内存缓存',self.clear)
        content=ttk.Frame(parent);content.pack(fill='both',expand=True,pady=7)
        content.columnconfigure(0,minsize=290);content.columnconfigure(1,weight=1);content.rowconfigure(0,weight=1)
        sidebar=ScrollFrame(content,width=290);side=sidebar.body;sidebar.grid(row=0,column=0,sticky='nsew')
        self.preview=ttk.Frame(content,width=1);self.preview.grid(row=0,column=1,sticky='nsew',padx=(10,0))
        self.preview.pack_propagate(False)
        self.sidebar=sidebar
        ttk.Label(side,text='H / φ 速度空间',font=(app.family,12,'bold')).pack(anchor='w',pady=(0,12))
        ttk.Label(side,text='打开目录只读取元数据。\n改变选项后点击下方绘图。',style='Hint.TLabel').pack(anchor='w',pady=(0,10))
        self.summary=tk.StringVar(value='选择含 bin.cgyro.hb 的算例，\n也支持缓存末帧及响应 NPZ。')
        ttk.Label(side,textvariable=self.summary,wraplength=245,justify='left').pack(anchor='w',pady=8)
        self.frame_box=self.combo(side,'帧索引（从 0 开始；-1 为末帧）',self.frame,[])
        self.time_label=tk.StringVar();ttk.Label(side,textvariable=self.time_label,style='Hint.TLabel').pack(anchor='w')
        self.frame.trace_add('write',lambda *_:self.frame_hint())
        self.theta_box=self.combo(side,'θ 节点',self.theta,[])
        self.species_box=self.combo(side,'物种索引（从 0 开始）',self.species,[])
        self.combo(side,'图像',self.view,list(VIEWS),True)
        self.combo(side,'采样宽度（不改变原生网格）',self.pixels,['256','512','768'],True)
        self.combo(side,'实部 / 虚部色标',self.scale,['symlog','linear'],True)
        ttk.Checkbutton(side,text='叠加 ±π/2 等相位线',variable=self.lines).pack(anchor='w',pady=10)
        ttk.Label(self.preview,text='按需读取单帧、单 θ、单物种\n\n支持大型 H 文件原位诊断，不导入 OMFIT 项目',justify='center',style='Hint.TLabel').pack(expand=True)

    def combo(self,parent,label,var,values,readonly=False):
        ttk.Label(parent,text=label).pack(anchor='w',pady=(9,3))
        box=ttk.Combobox(parent,textvariable=var,values=values,width=28,state='readonly' if readonly else 'normal');box.pack(anchor='w',fill='x');return box

    def browse(self):
        p=filedialog.askdirectory(parent=self.app)
        if p:self.source.set(p);self.inspect()

    def browse_npz(self):
        p=filedialog.askopenfilename(parent=self.app,filetypes=[('复响应','*.npz')])
        if p:self.source.set(p);self.inspect()

    def inspect(self):
        source=self.source.get().strip()
        if not source:raise ValueError('请先选择算例')
        def done(info):
            self.info=info;self.loaded_source=source;n=info['count'];self.frame_box.configure(values=['-1','0',str(n-1)])
            self.frame.set('-1');self.theta_box.configure(values=[f'{i}: {v:.6g} rad' for i,v in enumerate(info['theta'])])
            i=int(np.argmin(abs(info['theta'])));self.theta.set(f'{i}: {info["theta"][i]:.6g} rad')
            values=[f'{s}: Z={info["cfg"].get(f"Z_{s+1}","?")}' for s in info['species']]
            self.species_box.configure(values=values);self.species.set(next((v for s,v in zip(info['species'],values) if info['cfg'].get(f'Z_{s+1}')==-1),values[0]))
            text=f"{n} 个完整可读时刻\nt={info['time'][0]:g} … {info['time'][n-1]:g}\n{info['cfg']['N_ENERGY']} × {info['cfg']['N_XI']}"
            summary=info['summary']
            if 'H_GiB' in summary:text+=f"\nH 文件 {summary['H_GiB']:.3f} GiB\nH: complex64 / 只读映射"
            if summary.get('ignored_partial_H_bytes') or summary.get('ignored_partial_field_bytes'):text+='\n末尾未完整写入的帧已排除'
            self.summary.set(text)
            if self.pending_selection and self.pending_selection.get('source')==source:
                saved=self.pending_selection
                for name in ('frame','theta','species'):getattr(self,name).set(saved.get(name,getattr(self,name).get()))
            self.pending_selection=None;self.frame_hint()
        self.app.run('读取 H 文件目录信息',lambda:describe(source),done)

    def frame_hint(self):
        try:
            f=int(self.frame.get());f=self.info['count']-1 if f==-1 else f
            self.time_label.set(f"t = {self.info['time'][f]:g}" if 0<=f<self.info['count'] else '超出完整帧范围')
        except (ValueError,TypeError,KeyError):self.time_label.set('')

    def draw(self):
        if not self.info or self.source.get().strip()!=self.loaded_source:raise ValueError('请先读取当前目录信息')
        frame=int(self.frame.get());theta=int(self.theta.get().split(':')[0]);species=int(self.species.get().split(':')[0]);pixels=int(self.pixels.get())
        if pixels not in (256,512,768):raise ValueError('请选择 256、512 或 768')
        opts=dict(view=VIEWS[self.view.get()],phase_lines=self.lines.get(),signed_scale=self.scale.get())
        source=self.loaded_source
        def done(prepared):
            self.prepared=prepared;self.display_options=opts;self.show(figure(prepared,**opts))
        self.app.run('读取并重建所选 H 切片',lambda:prepare(source,frame,theta,species,pixels),done)

    def show(self,fig):
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg,NavigationToolbar2Tk
        for child in self.preview.winfo_children():child.destroy()
        if self.fig:self.fig.clear()
        self.fig=fig;self.canvas=FigureCanvasTkAgg(fig,master=self.preview)
        self.toolbar=NavigationToolbar2Tk(self.canvas,self.preview,pack_toolbar=False);self.toolbar.update();self.toolbar.pack(side='bottom',fill='x')
        self.canvas.get_tk_widget().pack(fill='both',expand=True);self.canvas.draw()

    def export_figure(self):
        if not self.fig:raise ValueError('请先绘图')
        p=filedialog.asksaveasfilename(parent=self.app,defaultextension='.pdf',initialfile='CGYRO_H_slice.pdf',filetypes=[('PDF','*.pdf'),('PNG','*.png'),('SVG','*.svg')])
        if p:
            self.fig.savefig(p,dpi=DEFAULTS['export_dpi'],facecolor='white')
            dump(Path(p).with_suffix('.provenance.json'),dict(**self.provenance_record(),display=self.display_options,pixels=self.prepared['pixels']))
            self.app.status.set('已导出当前预览及来源信息：'+p)

    def provenance_record(self):
        if not self.prepared:raise ValueError('请先绘图')
        return dict(source=self.prepared['source'],metadata=self.prepared['data']['meta'],config=self.prepared['data']['cfg'])

    def provenance(self):self.app.text_dialog('当前图像的数据来源',self.provenance_record())

    def export_data(self):
        if not self.prepared:raise ValueError('请先绘图')
        p=filedialog.asksaveasfilename(parent=self.app,defaultextension='.npz',initialfile='CGYRO_H_slice.npz',filetypes=[('复响应切片','*.npz')])
        if p:hreader.export_slice(p,self.prepared['data']);self.app.status.set('已导出所选切片：'+p)

    def clear(self):hreader.CACHE.clear();self.app.status.set('H 切片缓存已清空')

    def workspace(self):
        return {k:getattr(self,k).get() for k in ('source','frame','theta','species','view','pixels','scale','lines')}

    def restore(self,record):
        for k in ('source','frame','theta','species','view','pixels','scale','lines'):
            if k in record:getattr(self,k).set(record[k])
        self.pending_selection=record;self.info=None;self.summary.set('已恢复路径和选项；点击读取目录信息以检查数据。')
