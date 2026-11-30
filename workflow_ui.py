"""Three-page desktop workflow: submit, plot, export."""
from pathlib import Path
from datetime import datetime
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from core import DATA, dump, read, inventory
from version import VERSION, APP_ID
from ui_layout import ScrollFrame, FlowRow, ThinSeparator, Tooltip, split_size
from ui_controls import MenuSelect, EditableSelect, Disclosure, action_menu
from ui_dropdown import attach_action_menu
from linear_workflow import CATALOG, availability, generate, export_bundle



class PDFPreview(ttk.Frame):
    def __init__(self,parent):
        super().__init__(parent,style='Card.TFrame')
        self.doc=None;self.path=None;self.page=0;self.pending=None;self.image=None
        self.palette=parent.winfo_toplevel()._cgyro_theme['palette']
        self.canvas=tk.Canvas(self,background=self.palette.get('page',self.palette['surface']),highlightthickness=0)
        self.canvas.pack(fill='both',expand=True)
        nav=ttk.Frame(self,padding=(12,8),style='Card.TFrame');nav.pack(fill='x')
        ttk.Button(nav,text='‹',width=3,command=lambda:self.turn(-1)).pack(side='left')
        self.caption=tk.StringVar(value='预览');ttk.Label(nav,textvariable=self.caption,style='Card.TLabel').pack(side='left',padx=14)
        ttk.Button(nav,text='›',width=3,command=lambda:self.turn(1)).pack(side='left')
        self.canvas.bind('<Configure>',self.resize)
        self.bind('<Destroy>',lambda e:self.close() if e.widget is self else None)

    def open(self,path,page=0):
        import fitz
        self.close();self.path=str(path);self.doc=fitz.open(path);self.page=max(0,min(int(page),len(self.doc)-1));self.render()

    def close(self):
        if self.pending:self.after_cancel(self.pending);self.pending=None
        if self.doc:self.doc.close();self.doc=None

    def resize(self,event=None):
        if self.pending:self.after_cancel(self.pending)
        self.pending=self.after(100,self.render)

    def turn(self,delta):
        if self.doc:self.page=max(0,min(len(self.doc)-1,self.page+delta));self.render()

    def render(self):
        self.pending=None;self.canvas.delete('all')
        w=max(1,self.canvas.winfo_width());h=max(1,self.canvas.winfo_height())
        if not self.doc:
            self.canvas.create_text(w/2,h/2-20,text='图像预览',fill=self.palette['fg'],font=(self.winfo_toplevel().family,-16,'bold'))
            self.canvas.create_text(w/2,h/2+20,text='尚未绘制图像',fill=self.palette['muted'],font=(self.winfo_toplevel().family,-14))
            return
        if w<50 or h<50:return
        from PIL import Image,ImageTk
        import fitz
        p=self.doc[self.page];scale=min((w-36)/p.rect.width,(h-30)/p.rect.height,2)
        pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
        self.image=ImageTk.PhotoImage(Image.frombytes('RGB',[pix.width,pix.height],pix.samples),master=self)
        self.canvas.create_image(w/2,h/2,image=self.image)
        self.caption.set(f'{self.page+1} / {len(self.doc)}')


class WorkflowUI:
    def build_workflow(self):
        p=self._cgyro_theme['palette']
        style=ttk.Style(self)
        head=ttk.Frame(self,padding=(20,8));head.pack(fill='x')
        ttk.Label(head,text='CGYRO Linear',font=(self.family,-16,'bold'),foreground=p['fg']).pack(side='left',padx=(0,24))
        self.navigation=tk.IntVar(value=0)
        self.navigation_buttons=[]
        for i,label in enumerate(['01  提交','02  绘图','03  导出']):
            button=ttk.Radiobutton(head,text=label,variable=self.navigation,value=i,style='PrimaryNav.Toolbutton',
                                   command=lambda i=i:self.tabs.select(i))
            button.pack(side='left',padx=(0,4));self.navigation_buttons.append(button)
        more=ttk.Menubutton(head,text='更多');attach_action_menu(more,self.main_menu);more.pack(side='right')
        ttk.Button(head,text='设置',style='Compact.TButton',command=self.open_settings).pack(side='right',padx=(0,8))
        self.language_selector=self.i18n.add_selector(head)
        self.language_selector.pack(side='right',padx=(8,12))
        self.runtime=ttk.Label(head,text=f'v{VERSION}',style='Hint.TLabel');self.runtime.pack_forget()
        ThinSeparator(self).pack(fill='x')
        self.tabs=ttk.Notebook(self,style='Workflow.TNotebook');self.tabs.pack(fill='both',expand=True,padx=12,pady=(6,0))
        self.submit_page=self.new_tab('01  提交')
        self.plot_page=self.new_tab('02  绘图')
        self.export_page=self.new_tab('03  导出')
        self.tabs.bind('<<NotebookTabChanged>>',lambda _:self.navigation.set(self.tabs.index(self.tabs.select())))
        self.tabs.enable_traversal()
        self.settings_window=None;self.library_window=None;self.rows={}
        self.build_submit_page();self.build_plot_page();self.build_export_page()
        bottom=ttk.Frame(self,padding=(16,5));bottom.pack(side='bottom',before=self.tabs,fill='x')
        self.status=tk.StringVar(value='就绪');ttk.Label(bottom,textvariable=self.status,style='Hint.TLabel').pack(side='left')
        self.progress=ttk.Progressbar(bottom,mode='indeterminate',length=140);self.progress.pack_forget()
        self.refresh_reports();self.refresh_projects()

    def heading(self,parent,title,subtitle):
        frame=ttk.Frame(parent,padding=(0,0,0,8));frame.pack(fill='x')
        ttk.Label(frame,text=title,style='PageTitle.TLabel').pack(side='left')
        return frame

    def scroll(self,parent,width=None):
        return ScrollFrame(parent,width=width)

    def build_submit_page(self):
        row=self.heading(self.submit_page,'线性算例提交','')
        ThinSeparator(self.submit_page).pack(fill='x',pady=(0,12))
        self.submit_mode=tk.StringVar(value='config')
        ttk.Frame(row,width=20).pack(side='left')
        for text,value in [('算例配置','config'),('作业队列','jobs')]:
            ttk.Radiobutton(row,text=text,value=value,variable=self.submit_mode,style='Toolbutton',command=self.show_submit).pack(side='left',padx=(0,8))
        self.button(row,'生成扫描',self.make_plan,True).pack(side='right')
        area=ttk.Frame(self.submit_page);area.pack(fill='both',expand=True);area.rowconfigure(0,weight=1);area.columnconfigure(0,weight=1)
        self.scan_tab=ttk.Frame(area);self.job_tab=ttk.Frame(area)
        for f in [self.scan_tab,self.job_tab]:f.grid(row=0,column=0,sticky='nsew')
        self.build_scan();self.build_jobs();self.show_submit()
        p=self._cgyro_theme['palette']
        self.input_text.configure(background=p.get('page',p['surface']),foreground=p['fg'],relief='flat',highlightthickness=0,highlightbackground=p['border'])

    def show_submit(self):
        (self.scan_tab if self.submit_mode.get()=='config' else self.job_tab).tkraise()

    def show_submit_queue(self):
        self.submit_mode.set('jobs');self.show_submit();self.tabs.select(self.submit_page)

    def build_plot_page(self):
        bar=self.heading(self.plot_page,'线性诊断','')
        self.button(bar,'算例库…',self.open_library).pack(side='right')
        self.button(bar,'绘制',self.draw_selected,True).pack(side='right')
        ThinSeparator(self.plot_page).pack(fill='x',pady=(0,12))
        row=ttk.Frame(self.plot_page);row.pack(fill='x',pady=(0,8))
        self.source=tk.StringVar();self.sources=[];self.source_info=[]
        ttk.Entry(row,textvariable=self.source).pack(side='left',fill='x',expand=True,padx=(0,8))
        self.button(row,'读取',self.read_source)
        action_menu(row,[('目录…',lambda:self.browse_source(True)),('NPZ…',lambda:self.browse_source(False))],text='打开',guard=self.guard).pack(side='left')
        self.source_hint=tk.StringVar(value='未读取算例')
        ttk.Label(self.plot_page,textvariable=self.source_hint,style='Hint.TLabel').pack(anchor='w',pady=(0,8))
        content=ttk.Panedwindow(self.plot_page,orient='horizontal');content.pack(fill='both',expand=True)
        side=ttk.Frame(content,width=300,padding=(0,0,12,0))
        content.add(side,weight=0)
        side.rowconfigure(1,weight=1);side.columnconfigure(0,weight=1)
        bar=ttk.Frame(side);bar.grid(row=0,column=0,sticky='ew',pady=(0,6))
        ttk.Label(bar,text='诊断内容',style='Section.TLabel').pack(side='left')
        self.button(bar,'清空',lambda:[v.set(False) for v in self.plot_choices.values()]).pack(side='right')
        self.diagnostic_search=tk.StringVar()
        searchrow=ttk.Frame(side);searchrow.grid(row=1,column=0,sticky='ew',pady=(0,8))
        ttk.Label(searchrow,text='筛选',style='Hint.TLabel').pack(side='left',padx=(0,8))
        search=ttk.Entry(searchrow,textvariable=self.diagnostic_search)
        search.pack(side='left',fill='x',expand=True);Tooltip(search,'筛选诊断')
        self.diagnostic_search.trace_add('write',lambda *_:self.filter_diagnostics())
        side.rowconfigure(1,weight=0);side.rowconfigure(2,weight=1)
        choices=self.scroll(side,width=286);choices.grid(row=2,column=0,sticky='nsew')
        self.plot_choices={};self.plot_checks={};self.capabilities={};self.diagnostic_sections={};self.diagnostic_titles={}
        group=None
        sections=['速度空间','频率与收敛','模结构与场','几何与数值']
        ordered=sorted(CATALOG,key=lambda item:sections.index(item[2]))
        for key,title,section,backend,need in ordered:
            if section!=group:
                group=section
                holder=Disclosure(choices.body,section,expanded=True);holder.pack(fill='x',pady=(0,8))
                self.diagnostic_sections[section]=holder
            var=tk.BooleanVar(value=False);self.plot_choices[key]=var
            check=ttk.Checkbutton(holder.body,text=title,variable=var,state='disabled');check.pack(anchor='w',fill='x')
            Tooltip(check,lambda k=key:self.option_help(k));self.plot_checks[key]=check;self.diagnostic_titles[key]=(title,section)
        self.option_message=tk.StringVar(value='读取数据后显示可用选项。')
        self.params={k:tk.StringVar(value=str(v)) for k,v in dict(frame=-1,theta=0,species=0,pixels=512,signed_scale='symlog',axis='KY',start=20,rank=2,train_fraction=.75,ref_ne=24,ref_nxi=48,ion_species=0,field=0,ie=0,w='0.5',memory_limit_mb=1024).items()}
        self.phase_lines=tk.BooleanVar(value=True);self.native_extra=tk.StringVar(value='{}')
        self.params_summary=tk.StringVar(value='末帧 / 物种 0 / ±π/2 等相位线')
        self.h_hint=tk.StringVar(value='选择含 H 输出的算例后可查看可用帧与 θ 坐标。')
        for k in ('frame','theta','species'):
            self.params[k].trace_add('write',lambda *_:self.update_parameter_summary())
        action=ttk.Frame(side);action.grid(row=3,column=0,sticky='ew')
        self.button(action,'绘图参数…',self.open_parameters)
        ttk.Label(side,textvariable=self.params_summary,wraplength=280,style='Hint.TLabel').grid(row=4,column=0,sticky='ew',pady=(8,0))
        right=ttk.Frame(content,padding=(12,0,0,0));content.add(right,weight=1);split_size(content,310,270,400)
        right.columnconfigure(0,weight=1);right.rowconfigure(1,weight=1)
        toolbar=ttk.Frame(right);toolbar.grid(row=0,column=0,sticky='ew',pady=(0,8))
        ttk.Label(toolbar,text='预览',style='Section.TLabel').pack(side='left')
        self.button(toolbar,'导出图页',lambda:self.tabs.select(self.export_page)).pack(side='right')
        self.plot_preview=PDFPreview(right);self.plot_preview.grid(row=1,column=0,sticky='nsew')

    def filter_diagnostics(self):
        query=self.diagnostic_search.get().strip().casefold()
        for widget in self.plot_checks.values():widget.pack_forget()
        for key,(title,section) in self.diagnostic_titles.items():
            widget=self.plot_checks[key]
            visible=not query or query in (title+' '+self.i18n.tr(title)+' '+key).casefold()
            if visible:widget.pack(anchor='w',fill='x')
            else:widget.pack_forget()
        for section,holder in self.diagnostic_sections.items():
            if query and any(self.plot_checks[k].winfo_manager() for k,(_,sec) in self.diagnostic_titles.items() if sec==section):
                if not holder.expanded:holder.toggle()

    def option_help(self,key):
        cap=self.capabilities.get(key)
        return (cap['reason'] or f"{cap['count']} 个算例可绘制") if cap else '请先读取算例。'

    def option_hint(self,key):
        cap=self.capabilities.get(key)
        self.option_message.set(self.option_help(key))

    def browse_source(self,directory):
        path=filedialog.askdirectory(parent=self,title='选择一个线性算例目录') if directory else filedialog.askopenfilename(parent=self,filetypes=[('响应 / 算例 NPZ','*.npz')])
        if path:self.source.set(path);self.read_source()

    def read_source(self):
        if self.source.get().startswith('已选择 ') and self.sources:self.set_sources(self.sources)
        else:self.set_sources([self.source.get().strip()])

    def set_sources(self,paths):
        paths=list(dict.fromkeys(str(Path(p).expanduser().resolve()) for p in paths if p))
        if not paths:raise ValueError('请选择数据路径')
        changed=paths!=self.sources
        def done(result):
            self.source_info,self.capabilities=result;self.sources=paths
            self.source.set(paths[0] if len(paths)==1 else f'已选择 {len(paths)} 个算例（点击算例库调整）')
            for key,cap in self.capabilities.items():
                self.plot_checks[key].configure(state='normal' if cap['enabled'] else 'disabled')
                if not cap['enabled']:self.plot_choices[key].set(False)
            cfg=self.source_info[0]['cfg'];ns=int(cfg.get('N_SPECIES',1))
            species=self.source_info[0]['species']
            if changed:
                self.params['species'].set(str(next((s for s in species if cfg.get(f'Z_{s+1}',1)<0),species[0])))
                h=self.source_info[0].get('h_info')
                self.params['frame'].set('-1')
                if h is not None:self.params['theta'].set(str(min(range(len(h['theta'])),key=lambda i:abs(h['theta'][i]))))
            self.source_hint.set(f"{len(paths)} 个线性算例  /  首例 {int(cfg['N_ENERGY'])} × {int(cfg['N_XI'])}  /  ky = {cfg['KY']:g}  /  {ns} 个物种")
            self.option_message.set('可多选。灰色选项的缺失原因可悬停查看。')
            self.update_parameter_summary()
        self.run('检查线性算例与可用诊断',lambda:availability(paths),done)

    def open_parameters(self):
        if getattr(self,'parameter_window',None) and self.parameter_window.winfo_exists():self.parameter_window.lift();return
        win=tk.Toplevel(self);self.parameter_window=win;win.title('绘图参数');win.geometry('620x680');win.transient(self)
        scroll=self.scroll(win);scroll.pack(fill='both',expand=True,padx=20,pady=16)
        ttk.Label(scroll.body,textvariable=self.h_hint,style='Hint.TLabel',wraplength=540).pack(anchor='w',pady=(0,8))
        groups=[('速度空间与切片',[('frame','帧索引（-1 为末帧）'),('theta','θ 索引（从 0 开始）'),('species','物种索引（从 0 开始）'),('pixels','重建采样数'),('signed_scale','实部 / 虚部色标')]),
                ('扫描与收敛',[('axis','扫描横轴'),('ref_ne','参考网格 N_ENERGY'),('ref_nxi','参考网格 N_XI'),('start','时间起点'),('rank','DMD 秩'),('train_fraction','DMD 训练比例'),('ion_species','对照图的离子索引')]),
                ('模结构与场',[('field','场索引（0:φ  1:A∥  2:B∥）'),('ie','能量索引'),('w','平均时间窗（如 0.5 或 100,200）'),('memory_limit_mb','完整历史单文件上限 / MB')])]
        for title,fields in groups:
            frame=ttk.LabelFrame(scroll.body,text=title);frame.pack(fill='x',pady=(0,14));frame.columnconfigure(0,minsize=230);frame.columnconfigure(1,weight=1)
            for i,(key,label) in enumerate(fields):
                ttk.Label(frame,text=label).grid(row=i,column=0,sticky='w',pady=6,padx=(0,16))
                if key=='signed_scale':widget=MenuSelect(frame,textvariable=self.params[key],values=['symlog','linear'],state='readonly',width=14)
                elif key=='axis':widget=EditableSelect(frame,textvariable=self.params[key],values=['KY','N_ENERGY','N_XI','NU_EE','SCALE_TRAP','BETAE_UNIT','E_MAX'],width=14)
                else:widget=ttk.Entry(frame,textvariable=self.params[key],width=14)
                widget.grid(row=i,column=1,sticky='ew',pady=3)
        ttk.Checkbutton(scroll.body,text='叠加 +π/2 和 −π/2 等相位线',variable=self.phase_lines).pack(anchor='w',pady=8)
        ttk.Label(scroll.body,text='其他模结构 / 场参数（JSON）',style='Section.TLabel').pack(anchor='w',pady=(10,6))
        ttk.Entry(scroll.body,textvariable=self.native_extra).pack(fill='x')
        ttk.Label(scroll.body,text='nstr、moment、norm、ymin、ymax',style='Hint.TLabel').pack(anchor='w',pady=10)
        bottom=ttk.Frame(win,padding=16);bottom.pack(fill='x')
        self.button(bottom,'完成',lambda:(self.options(),self.update_parameter_summary(),win.destroy()),True).pack(side='right')

    def options(self):
        p={k:v.get().strip() for k,v in self.params.items()}
        result={k:int(p[k]) for k in ['frame','theta','species','pixels','rank','ion_species']}
        if not 64<=result['pixels']<=2048:raise ValueError('重建采样数应在 64–2048 之间')
        if result['theta']<0 or result['species']<0:raise ValueError('θ 与物种索引不能为负')
        extra=json.loads(self.native_extra.get())
        if not isinstance(extra,dict):raise ValueError('其他绘图参数应为 JSON 对象')
        native=dict(field=int(p['field']),ie=int(p['ie']),theta=result['theta'],w=p['w'],memory_limit_mb=int(p['memory_limit_mb']))
        native.update(extra)
        result.update(axis=p['axis'],start=float(p['start']),train_fraction=float(p['train_fraction']),reference_grid=[int(p['ref_ne']),int(p['ref_nxi'])],
                      signed_scale=p['signed_scale'],phase_lines=self.phase_lines.get(),native=native)
        return result

    def update_parameter_summary(self):
        p=self.params;frame='末帧' if p['frame'].get()=='-1' else '帧 '+p['frame'].get()
        self.params_summary.set(frame+' / 物种 '+p['species'].get()+(' / ±π/2 等相位线' if self.phase_lines.get() else ''))
        if self.source_info:
            h=self.source_info[0].get('h_info')
            if h is not None:
                try:
                    f=int(p['frame'].get());f=h['count']-1 if f==-1 else f;theta=int(p['theta'].get())
                    if not 0<=f<h['count'] or not 0<=theta<len(h['theta']):raise ValueError()
                    self.h_hint.set(f"首例 H：{h['count']} 个完整时刻，{len(h['theta'])} 个 θ 节点。\n当前 t = {h['time'][f]:g}，θ = {h['theta'][theta]:.6g} rad。")
                except (ValueError,IndexError):self.h_hint.set('帧或 θ 索引超出首例可用范围。')

    def draw_selected(self):
        if not self.sources:raise ValueError('先读取一个算例，或从算例库选择多个算例')
        expected=self.sources[0] if len(self.sources)==1 else f'已选择 {len(self.sources)} 个算例（点击算例库调整）'
        if self.source.get().strip()!=expected:raise ValueError('路径已修改，请先点击“读取”确认新数据')
        keys=[k for k,v in self.plot_choices.items() if v.get()];opts=self.options()
        def done(result):
            self.plot_preview.open(result['path']);self.refresh_reports()
            ids=[i for i,item in self.export_items.items() if item['path']==result['path']]
            self.export_list.selection_set(ids)
            self.status.set(f"绘制完成 / {result['pages']} 页已加入导出列表"+(f" / {len(result['warnings'])} 项未绘制" if result['warnings'] else ''))
            if result['warnings']:self.text_dialog('未绘制的项目与原因',result['warnings'])
        self.run('绘制所选线性诊断',lambda:generate(list(self.sources),keys,opts),done)

    def open_library(self):
        if self.library_window and self.library_window.winfo_exists():self.library_window.lift();return
        win=tk.Toplevel(self);self.library_window=win;win.title('算例库');win.geometry('1080x650');win.transient(self)
        frame=ttk.Frame(win,padding=20);frame.pack(fill='both',expand=True)
        bar=FlowRow(frame);bar.pack(fill='x',pady=(0,10))
        self.button(bar,'导入目录…',lambda:self.import_source(True),True);self.button(bar,'导入算例 NPZ…',lambda:self.import_source(False))
        self.button(bar,'全选',lambda:self.results.selection_set(self.results.get_children()))
        self.button(bar,'移出列表',self.remove_results)
        self.query=tk.StringVar();ttk.Entry(bar,textvariable=self.query,width=24).pack(side='left');self.query.trace_add('write',lambda *_:self.refresh_results())
        self.results=self.table(frame,['label','grid','ky','gamma','omega','status','data'],[250,100,60,90,90,100,120],['算例','NE × Nξ','ky','γ','ωr','停止条件','输出'])
        self.count=tk.StringVar();ttk.Label(frame,textvariable=self.count,style='Hint.TLabel').pack(anchor='w',pady=8)
        self.results.bind('<<TreeviewSelect>>',lambda _:self.update_count());self.results.bind('<Double-1>',lambda _:self.guard(self.show_result))
        actions=ttk.Frame(frame);actions.pack(fill='x')
        self.button(actions,'使用所选算例',self.use_library_selection,True).pack(side='right');self.refresh_results()

    def refresh_results(self):
        if not getattr(self,'library_window',None) or not self.library_window.winfo_exists():return
        keep=self.results.selection();self.rows={r['id']:r for r in inventory()};self.results.delete(*self.results.get_children());q=self.query.get().lower()
        for k,r in self.rows.items():
            vals=[r['label'],f"{r['ne']} × {r['nxi']}",f"{r['ky']:g}",f"{r['gamma']:.6f}",f"{r['omega']:.6f}",{'freq_stop':'频率停止','time_limit':'到时限'}.get(r['status'],'未收敛'),('H ' if r['velocity'] else '')+('场历史' if r['fields'] else '频率')]
            if q and q not in (' '.join(vals)+' '+r['source']).lower():continue
            self.results.insert('','end',iid=k,values=vals)
        self.results.selection_set([k for k in keep if self.results.exists(k)]);self.update_count()

    def use_library_selection(self):
        ids=self.results.selection()
        if not ids:raise ValueError('请选择算例')
        sources=[]
        for i in ids:
            p=Path(self.rows[i]['source']);sources.append(str(p if p.suffix=='.npz' or p.is_dir() else p.parent))
        self.library_window.destroy();self.set_sources(sources)

    def build_export_page(self):
        from plot_style import DEFAULTS as plot_defaults
        bar=self.heading(self.export_page,'导出图像与报告','')
        self.export_button=self.button(bar,'导出所选图页',self.export_selected,True);self.export_button.pack(side='right')
        ThinSeparator(self.export_page).pack(fill='x',pady=(0,12))
        content=ttk.Panedwindow(self.export_page,orient='horizontal');content.pack(fill='both',expand=True)
        sidebar=ttk.Frame(content,width=350,padding=(0,0,12,0));content.add(sidebar,weight=0)
        scroll=self.scroll(sidebar,width=340);scroll.pack(fill='both',expand=True);left=scroll.body
        controls=FlowRow(left);controls.pack(fill='x',pady=(0,8))
        self.button(controls,'加入 PDF…',self.add_pdf)
        action_menu(controls,[('刷新',self.refresh_reports),('全选',lambda:self.export_list.selection_set(self.export_list.get_children())),('清空选择',lambda:self.export_list.selection_remove(self.export_list.selection()))],guard=self.guard).pack(side='left')
        self.export_list=self.table(left,['title'],[300],['图页']);self.export_list.configure(height=5);Tooltip(self.export_list,'按列表顺序导出；Ctrl / Shift 多选。');self.export_items={};self.added_pdfs=[]
        self.export_list.bind('<<TreeviewSelect>>',lambda _:self.guard(self.preview_export_selection))
        row=FlowRow(left);row.pack(fill='x',pady=8)
        self.button(row,'上移',lambda:self.move_export(-1));self.button(row,'下移',lambda:self.move_export(1))
        self.export_count=tk.StringVar(value='尚未选择图页');ttk.Label(left,textvariable=self.export_count,style='Hint.TLabel').pack(anchor='w',pady=(0,8))
        box=ttk.LabelFrame(left,text='导出设置');box.pack(fill='x')
        self.export_formats={k:tk.BooleanVar(value=k=='pdf') for k in ['pdf','png','svg']}
        row=ttk.Frame(box);row.pack(fill='x')
        for k,v in self.export_formats.items():ttk.Checkbutton(row,text=k.upper(),variable=v).pack(side='left',padx=(0,10))
        self.export_data=tk.BooleanVar(value=True);ttk.Checkbutton(box,text='附带 CSV / NPZ 数据',variable=self.export_data).pack(anchor='w')
        self.export_dpi=tk.StringVar(value=str(plot_defaults['export_dpi']));row=ttk.Frame(box);row.pack(fill='x',pady=5)
        ttk.Label(row,text='PNG DPI').pack(side='left');EditableSelect(row,textvariable=self.export_dpi,values=['100','150','200','300','600'],width=6).pack(side='right')
        self.export_name=tk.StringVar(value='CGYRO_linear_'+datetime.now().strftime('%Y%m%d_%H%M%S'))
        ttk.Label(box,text='报告名称').pack(anchor='w',pady=(8,4));ttk.Entry(box,textvariable=self.export_name).pack(fill='x')
        self.export_dir=tk.StringVar(value=str(DATA/'exports'))
        ttk.Label(box,text='保存目录').pack(anchor='w',pady=(10,4));ttk.Entry(box,textvariable=self.export_dir).pack(fill='x')
        self.button(box,'更改目录…',self.choose_export_dir).pack(anchor='w',pady=8)
        self.export_preview=PDFPreview(content);content.add(self.export_preview,weight=1);split_size(content,370,330,400)

    def refresh_reports(self):
        if not hasattr(self,'export_list'):return
        import fitz
        keep=self.export_list.selection();known={(v['path'],v['page']) for v in self.export_items.values()}
        files=sorted((DATA/'reports').glob('*/report.pdf'),key=lambda p:p.stat().st_mtime,reverse=True)+[Path(p) for p in self.added_pdfs]
        for file in files:
            try:
                metadata=file.parent/'report.json'
                if metadata.exists():
                    parent=read(metadata).get('embedded_in')
                    if parent and (DATA/'reports'/parent/'report.pdf').exists():continue
                with fitz.open(file) as doc:
                    titles={r[2]-1:r[1] for r in doc.get_toc()}
                    for page in range(len(doc)):
                        if (str(file),page) in known:continue
                        title=titles.get(page,f'{file.parent.name} / 第 {page+1} 页')
                        key=str(len(self.export_items));item=dict(path=str(file),page=page,title=title)
                        self.export_items[key]=item;self.export_list.insert('','end',iid=key,values=[title])
                        known.add((str(file),page))
            except Exception:continue
        self.export_list.selection_set(keep)

    def add_pdf(self):
        p=filedialog.askopenfilename(parent=self,filetypes=[('PDF','*.pdf')])
        if p:self.added_pdfs.append(p);self.refresh_reports()

    def preview_export_selection(self):
        ids=self.export_list.selection();self.export_count.set(f'已选 {len(ids)} 页')
        if ids:
            item=self.export_items[ids[0]];self.export_preview.open(item['path'],item['page'])

    def move_export(self,delta):
        ids=list(self.export_list.selection());children=list(self.export_list.get_children())
        for key in (ids if delta<0 else reversed(ids)):
            i=children.index(key);j=i+delta
            if 0<=j<len(children) and children[j] not in ids:
                children[i],children[j]=children[j],children[i]
        for i,k in enumerate(children):self.export_list.move(k,'',i)

    def choose_export_dir(self):
        p=filedialog.askdirectory(parent=self,title='选择导出目录')
        if p:self.export_dir.set(p)

    def export_selected(self):
        ids=set(self.export_list.selection());pages=[self.export_items[k] for k in self.export_list.get_children() if k in ids]
        formats=[k for k,v in self.export_formats.items() if v.get()];dest=self.export_dir.get();name=self.export_name.get().strip();dpi=int(self.export_dpi.get());data=self.export_data.get()
        def done(path):
            self.status.set('导出完成：'+path)
            messagebox.showinfo('导出完成',f'{len(pages)} 页\n'+path,parent=self)
        self.run('导出图像与诊断数据',lambda:export_bundle(pages,dest,name,formats,dpi,data),done)

    def open_settings(self):
        if self.settings_window and self.settings_window.winfo_exists():self.settings_window.lift();return
        win=tk.Toplevel(self);self.settings_window=win;win.title('设置');win.geometry('980x700');win.transient(self)
        tabs=ttk.Notebook(win);tabs.pack(fill='both',expand=True,padx=18,pady=18)
        a=self.scroll(tabs);b=self.scroll(tabs);tabs.add(a,text='连接与计算环境');tabs.add(b,text='在线更新')
        self.env_tab=a.body;self.update_tab=b.body;self.build_environment();self.build_updates()
        self.i18n.refresh(win)

    def workspace_record(self):
        return dict(app_id=APP_ID,schema=2,sources=self.sources,diagnostics=[k for k,v in self.plot_choices.items() if v.get()],
                    parameters={k:v.get() for k,v in self.params.items()},phase_lines=self.phase_lines.get(),native_extra=self.native_extra.get(),
                    export_order=[self.export_items[k] for k in self.export_list.get_children()],export_selected=[self.export_items[k] for k in self.export_list.selection()])

    def restore_workspace(self,record):
        if record.get('app_id')!=APP_ID or record.get('schema') not in (1,2):raise ValueError('不是受支持的工作区')
        if record['schema']==1:
            h=record.get('h',{});sources=[h['source']] if h.get('source') else []
            for key in ['frame','theta','species','pixels']:
                if key in h:self.params[key].set(str(h[key]))
        else:
            sources=record.get('sources',[])
            for key,value in record.get('parameters',{}).items():
                if key in self.params:self.params[key].set(str(value))
            self.phase_lines.set(record.get('phase_lines',True));self.native_extra.set(record.get('native_extra','{}'))
            for k,v in self.plot_choices.items():v.set(k in record.get('diagnostics',[]))
            bykey={(v['path'],v['page']):k for k,v in self.export_items.items()}
            for index,item in enumerate(record.get('export_order',[])):
                key=bykey.get((item['path'],item['page']))
                if key is not None:self.export_list.move(key,'',index)
            self.export_list.selection_set([bykey[(v['path'],v['page'])] for v in record.get('export_selected',[]) if (v['path'],v['page']) in bykey])
        self.sources=sources;self.source.set(sources[0] if sources else '')
        self.tabs.select(self.plot_page);self.update_parameter_summary()
        self.status.set('工作区已恢复；点击「读取」确认数据可用性')

    def close(self):
        if self.busy:messagebox.showinfo('操作尚未结束','等待当前操作完成后再关闭。',parent=self);return
        self.persist_resources()
        if getattr(self,'_poll_after',None):self.after_cancel(self._poll_after)
        self.plot_preview.close();self.export_preview.close();self.pool.shutdown(wait=False);self.destroy()
