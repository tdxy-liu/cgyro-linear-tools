"""Native Tk desktop frontend; no HTTP listener or browser dependency."""
from __future__ import annotations
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from tk_runtime import prepare_tk_runtime
prepare_tk_runtime()
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font
from ui_fonts import gui_font_family
from ui_layout import ScrollFrame, FlowRow, fit_window, split_size

from core import (DATA, HERE, BASELINE, connection, save_connection, test_connection,
                  inventory, import_results, selected, plan, read, project, remote,
                  replace_input, numeric, parse_input)
from version import VERSION, APP_ID
from workflow_ui import WorkflowUI

STATUS = {'freq_stop': '频率停止', 'time_limit': '到时限', 'incomplete': '未完整结束',
          'unknown': '未知', 'prepared': '已生成', 'validated': '预检通过', 'submitted': '已提交'}
MODES = {'本机 Slurm（Linux 桌面）': 'local', 'SSH 到计算服务器': 'ssh',
         '原 Windows 神马会话': 'shenma'}
DIAG = {'仅频率': 'scalar', '频率 + 场历史（DMD）': 'field', '频率 + H + 场历史': 'velocity'}


def open_file(path):
    path = str(Path(path).resolve())
    if os.name == 'nt': os.startfile(path)
    else: subprocess.Popen(['xdg-open', path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Workbench(WorkflowUI, tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'CGYRO Linear Workbench {VERSION} · H 速度空间诊断')
        fit_window(self)
        self.configure(background='#eef3f5')
        DATA.mkdir(parents=True, exist_ok=True)
        family, self.cjk = gui_font_family(self)
        if not self.cjk:
            self.destroy()
            raise RuntimeError('Chinese font rendering is unavailable. Install the private Xft Tk runtime and bundled CJK fonts; run check_environment.py --gui.')
        self.family = family
        for name in ['TkDefaultFont', 'TkTextFont', 'TkFixedFont', 'TkMenuFont', 'TkHeadingFont', 'TkTooltipFont', 'TkCaptionFont', 'TkSmallCaptionFont', 'TkIconFont']:
            font.nametofont(name,root=self).configure(family=family, size=10)
        style = ttk.Style(self); style.theme_use('clam')
        style.configure('.', font=(family, 10), background='#eef3f5', foreground='#183541')
        style.configure('TButton', padding=(12, 7))
        style.configure('Accent.TButton', background='#087f86', foreground='white')
        style.map('Accent.TButton', background=[('active', '#08666c')])
        style.configure('TNotebook.Tab', padding=(15, 9))
        style.configure('Treeview', rowheight=font.nametofont('TkDefaultFont',root=self).metrics('linespace')+10, background='white', fieldbackground='white')
        style.configure('Treeview.Heading', font=(family, 10, 'bold'), padding=6)
        style.configure('TLabelFrame', padding=12)
        style.configure('Title.TLabel', font=(family, 14, 'bold'))
        style.configure('Hint.TLabel', foreground='#607b87')
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='cgyro')
        self.events = queue.Queue(); self.busy = False; self.pdf = None; self.pdf_page = 0
        self._render_after = None
        self.history=[]
        self.build_menu()
        self.build_workflow()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.after(100, self.poll)

    def new_tab(self, text, scroll=False):
        frame = ttk.Frame(self.tabs, padding=12); self.tabs.add(frame, text=text)
        if scroll:
            view=ScrollFrame(frame);view.pack(fill='both',expand=True);return view.body
        return frame

    def build_menu(self):
        bar=tk.Menu(self);work=tk.Menu(bar,tearoff=False)
        work.add_command(label='保存工作区…',command=lambda:self.guard(self.save_workspace))
        work.add_command(label='打开工作区…',command=lambda:self.guard(self.load_workspace))
        work.add_separator();work.add_command(label='操作记录',command=lambda:self.text_dialog('本次操作记录','\n'.join(self.history)))
        bar.add_cascade(label='工作区',menu=work)
        help_menu=tk.Menu(bar,tearoff=False)
        help_menu.add_command(label='使用说明',command=lambda:open_file(HERE/'README.md'))
        help_menu.add_command(label='工具定位',command=lambda:self.text_dialog('CGYRO 线性工作台',
            '重点：大型 H 文件的按需读取、速度空间重建、相位 / 幅值 / 实虚部、未收敛诊断和报告。\n\n'
            'CGYRO-TGLF-scan：在 OMFIT 中管理物理扫描、输入与标量结果。本工具直接打开它生成的原生算例目录；不要求把大型 H 数组载入 OMFIT 项目。\n\n'
            'CGYRO plot tools：非线性绘图。此处借鉴其桌面交互、工作区与更新流程，保留独立应用身份及发布通道。'))
        bar.add_cascade(label='帮助',menu=help_menu);self.configure(menu=bar)


    def save_workspace(self):
        from core import dump
        p=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='CGYRO_H_workspace.json',filetypes=[('工作区','*.json')])
        if p:dump(p,self.workspace_record());self.status.set('工作区已保存；只保存路径和选项')


    def load_workspace(self):
        p=filedialog.askopenfilename(parent=self,filetypes=[('工作区','*.json')])
        if p:self.restore_workspace(read(p))


    def build_updates(self):
        import updates
        tab=self.update_tab;cfg=updates.config();self.release_candidate=None
        ttk.Label(tab,text=f'CGYRO Linear Workbench  {VERSION}',style='Title.TLabel').pack(anchor='w',pady=10)
        ttk.Label(tab,text='使用本工具独立的 GitHub Release。下载、SHA256 校验和依赖检查在后台完成；重启后切换版本。',style='Hint.TLabel').pack(anchor='w',pady=8)
        source=ttk.LabelFrame(tab,text='发布源');source.pack(fill='x',pady=10)
        self.update_repo=tk.StringVar(value=cfg.get('repository',''));self.update_url=tk.StringVar(value=cfg.get('manifest_url',''))
        for label,var in [('GitHub 仓库（owner/repository）',self.update_repo),('HTTPS 清单地址（可选，优先于仓库）',self.update_url)]:
            row=ttk.Frame(source);row.pack(fill='x',pady=6);ttk.Label(row,text=label,width=38).pack(side='left');ttk.Entry(row,textvariable=var).pack(side='left',fill='x',expand=True)
        ttk.Label(source,text='Release 需包含 linear-update.json 和对应 ZIP；不会从非线性或 OMFIT 工具下载替换包。\n连接使用系统 HTTPS_PROXY / NO_PROXY；未内置第三方代理。',style='Hint.TLabel').pack(anchor='w',pady=8)
        row=FlowRow(tab);row.pack(fill='x',pady=10)
        self.button(row,'保存发布源',self.save_update_source);self.button(row,'检查更新',self.check_update,True)
        self.button(row,'下载并校验',self.stage_update);self.button(row,'启用已校验版本',self.activate_update)
        self.button(row,'回退上一版',self.rollback_update);self.button(row,'离线更新包',self.offline_update)
        self.update_message=tk.StringVar(value='发布源尚未配置。' if not any(cfg.values()) else '点击“检查更新”获取发布信息。')
        ttk.Label(tab,textvariable=self.update_message,wraplength=1000,justify='left').pack(anchor='w',pady=12)
        self.release_notes=tk.Text(tab,wrap='word',height=12,padx=12,pady=10,font=(self.family,10))
        self.release_notes.pack(fill='both',expand=True);self.release_notes.insert('1.0','更新说明将在检查后显示。\n\n原始安装、Python 环境和计算结果保留。若新版本启动失败，启动器返回原始安装。也可运行 start_linux.sh --original 跳过已启用的更新。');self.release_notes.configure(state='disabled')

    def save_update_source(self):
        import updates
        updates.save_source(self.update_repo.get().strip(),self.update_url.get().strip());self.release_candidate=None
        self.update_message.set('发布源已保存。点击检查更新。')

    def check_update(self):
        import updates
        self.save_update_source()
        def done(m):
            self.release_candidate=m
            self.update_message.set(f"当前 {VERSION}；发布 {m['version']}。"+('有新版本，可下载校验。' if m['available'] else '没有更高版本。'))
            self.release_notes.configure(state='normal');self.release_notes.delete('1.0','end')
            self.release_notes.insert('1.0',m.get('notes','无发布说明')+'\n\n'+m['url']+'\nSHA256: '+m['sha256']);self.release_notes.configure(state='disabled')
        self.run('检查在线更新',updates.check,done)

    def update_progress(self,text):self.events.put((None,'update',text,None))

    def stage_update(self):
        import updates
        m=self.release_candidate
        if not m or not m['available']:raise ValueError('先检查发布源，确认有更高版本')
        self.run('下载并校验更新',lambda:updates.install(m,self.update_progress),self.staged_update)

    def staged_update(self,r):self.update_message.set(f"{r['version']} 已校验，点击“启用已校验版本”后下次启动生效。\n{r['path']}")

    def activate_update(self):
        import updates
        if self.busy:raise ValueError('请等待当前操作完成')
        r=updates.activate();self.update_message.set(f"已选择 {r['version']}。关闭并重新启动工具后生效；当前会话继续使用 {VERSION}。")

    def rollback_update(self):
        import updates
        if self.busy:raise ValueError('请等待当前操作完成')
        r=updates.rollback();self.update_message.set(f"已选择 {r['version']}，重新启动后生效。")

    def offline_update(self):
        import updates
        archive=filedialog.askopenfilename(parent=self,title='选择本工具发布 ZIP',filetypes=[('ZIP','*.zip')])
        if not archive:return
        manifest=filedialog.askopenfilename(parent=self,title='选择对应 linear-update.json',filetypes=[('发布清单','*.json')])
        if manifest:self.run('校验离线更新包',lambda:updates.stage(archive,read(manifest),self.update_progress),self.staged_update)

    def button(self, parent, text, command, accent=False):
        b = ttk.Button(parent, text=text, width=0, command=lambda: self.guard(command), style='Accent.TButton' if accent else 'TButton')
        b.pack(side='left', padx=(0, 8), pady=3); return b

    def guard(self, fn):
        try: return fn()
        except Exception as e: messagebox.showerror('操作未完成', str(e), parent=self)

    def run(self, title, fn, done=None):
        if self.busy:
            messagebox.showinfo('正在处理', '请等当前操作完成。', parent=self); return
        self.busy = True; self.status.set(title); self.progress.start(14)
        self.history.append(title+' · 开始')
        def work():
            try: self.events.put((True, title, fn(), done))
            except Exception as e: self.events.put((False, title, str(e), None))
        self.pool.submit(work)

    def poll(self):
        try:
            ok, title, value, done = self.events.get_nowait()
            if ok is None:
                self.status.set(str(value));self.after(100,self.poll);return
            self.busy = False; self.progress.stop(); self.status.set(title + (' · 完成' if ok else ' · 失败'))
            self.history.append(title+(' · 完成' if ok else ' · 失败：'+str(value)))
            if ok:
                self.refresh_projects(); self.refresh_reports()
                if done: self.guard(lambda: done(value))
            else: messagebox.showerror(title, value, parent=self)
        except queue.Empty: pass
        self.after(100, self.poll)

    def text_dialog(self, title, value):
        win = tk.Toplevel(self); win.title(title); win.geometry('1020x650')
        body = tk.Text(win, wrap='word', font=(self.family, 10), padx=16, pady=12)
        bar = ttk.Scrollbar(win, command=body.yview); body.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y'); body.pack(fill='both', expand=True)
        body.insert('1.0', value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)); body.configure(state='disabled')

    def table(self, parent, columns, widths, headings=None):
        wrap = ttk.Frame(parent); wrap.pack(fill='both', expand=True)
        table = ttk.Treeview(wrap, columns=columns, show='headings', selectmode='extended',height=6)
        vs = ttk.Scrollbar(wrap, orient='vertical', command=table.yview)
        hs = ttk.Scrollbar(wrap, orient='horizontal', command=table.xview)
        table.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        for key, width, label in zip(columns, widths, headings or columns):
            table.heading(key, text=label); table.column(key, width=width, minwidth=60, anchor='center')
        table.grid(row=0, column=0, sticky='nsew'); vs.grid(row=0, column=1, sticky='ns'); hs.grid(row=1, column=0, sticky='ew')
        wrap.rowconfigure(0, weight=1); wrap.columnconfigure(0, weight=1)
        return table


    def import_source(self, directory):
        source = filedialog.askdirectory(parent=self, title='选择包含 CGYRO 输出的目录（递归导入）') if directory else filedialog.askopenfilename(parent=self, filetypes=[('算例 NPZ','*.npz')])
        if source:
            def done(value):
                self.refresh_results(); self.status.set(f"导入 {value['imported']} 个算例；跳过 {len(value['skipped'])} 个文件")
                if value['skipped']: self.text_dialog('导入结果与跳过原因', value)
            self.run('读取已有计算结果', lambda: import_results(source), done)


    def update_count(self):
        self.count.set(f'显示 {len(self.results.get_children())} 个算例  ·  已选 {len(self.results.selection())} 个')

    def remove_results(self):
        from core import dump
        ids=set(self.results.selection())
        if not ids:return
        dump(DATA/'inventory.json',[r for r in inventory() if r['id'] not in ids]);self.refresh_results()
        self.status.set('已移出所选条目；原始文件保留，可重新导入。')

    def show_result(self):
        ids = self.results.selection()
        if ids: self.text_dialog('算例来源与参数', self.rows[ids[0]])


    def build_scan(self):
        self.auxiliary={}
        outer = ttk.Panedwindow(self.scan_tab, orient='horizontal'); outer.pack(fill='both', expand=True)
        scroll=ScrollFrame(outer,width=365);left=scroll.body;right=ttk.Frame(outer);outer.add(scroll,weight=0);outer.add(right,weight=1)
        split_size(outer,380,350,420)
        form = ttk.LabelFrame(left, text='扫描参数'); form.pack(fill='x')
        self.scan_vars = {}
        fields = [('name','项目名称','JET_T_EM_grid'),('KY','KY','0.3'),('N_ENERGY','N_ENERGY','8, 9, 10, 11, 12'),('N_XI','N_XI','16, 24, 26, 28, 30, 32, 34, 36')]
        for i,(key,label,value) in enumerate(fields):
            ttk.Label(form,text=label).grid(row=i,column=0,sticky='w',pady=7)
            self.scan_vars[key]=tk.StringVar(value=value); ttk.Entry(form,textvariable=self.scan_vars[key],width=22).grid(row=i,column=1,sticky='ew',padx=(12,0))
        form.columnconfigure(1,weight=1)
        ttk.Label(form,text='其他扫描轴（JSON）').grid(row=4,column=0,columnspan=2,sticky='w',pady=(12,4))
        self.axes_extra=tk.Text(form,height=3,wrap='word',font=(self.family,10)); self.axes_extra.grid(row=5,column=0,columnspan=2,sticky='ew'); self.axes_extra.insert('1.0','{}')
        ttk.Label(form,text='示例 {"SCALE_TRAP": [0, 0.5, 1]}\n各轴独立组合，N_XI 不受 2×N_ENERGY 限制。',style='Hint.TLabel').grid(row=6,column=0,columnspan=2,sticky='w',pady=8)
        ttk.Label(form,text='诊断输出').grid(row=7,column=0,sticky='w'); self.diag=tk.StringVar(value='频率 + H + 场历史')
        ttk.Combobox(form,textvariable=self.diag,state='readonly',values=list(DIAG),width=30).grid(row=7,column=1,sticky='ew',padx=(12,0))
        resource=ttk.LabelFrame(left,text='Slurm 资源（每例 1 MPI）'); resource.pack(fill='x',pady=14)
        self.resource_vars={}
        for i,(key,label,value) in enumerate([('partition','分区',os.environ.get('CGYRO_DEFAULT_PARTITION','parallel31')),('threads','OMP 线程','16'),('memory_gb','内存 / GB','80'),('hours','时限 / 小时','24'),('parallel','数组最大并发','8')]):
            ttk.Label(resource,text=label).grid(row=i,column=0,sticky='w',pady=5); var=tk.StringVar(value=value); self.resource_vars[key]=var
            ttk.Entry(resource,textvariable=var,width=22).grid(row=i,column=1,sticky='ew',padx=12)
        resource.columnconfigure(1,weight=1)
        toolbar=FlowRow(right);toolbar.pack(fill='x',pady=(0,8))
        self.button(toolbar,'读入 input.cgyro',self.load_input)
        self.button(toolbar,'JET 电磁',lambda:self.preset('em'))
        self.button(toolbar,'低 β 极限',lambda:self.preset('lowbeta'))
        self.button(toolbar,'严格静电',lambda:self.preset('es'))
        templates=FlowRow(right);templates.pack(fill='x')
        from official import templates as template_paths
        self.template_paths={p.parent.name:p for p in template_paths()};self.template=tk.StringVar(value='reg01')
        ttk.Combobox(templates,textvariable=self.template,values=list(self.template_paths),state='readonly',width=13).pack(side='left',padx=(0,8))
        self.button(templates,'加载 GACODE 模板',self.apply_template)
        self.button(templates,'附加 input 文件',self.add_auxiliary)
        self.aux_label=ttk.Label(right,text='附属输入：无',style='Hint.TLabel');self.aux_label.pack(anchor='w',pady=5)
        ttk.Label(right,text='完整 input.cgyro · 可编辑',style='Hint.TLabel').pack(anchor='w',pady=5)
        wrap=ttk.Frame(right);wrap.pack(fill='both',expand=True)
        self.input_text=tk.Text(wrap,wrap='none',font=('Consolas' if os.name=='nt' else 'DejaVu Sans Mono',10),undo=True,padx=12,pady=10)
        vs=ttk.Scrollbar(wrap,command=self.input_text.yview);self.input_text.configure(yscrollcommand=vs.set)
        vs.pack(side='right',fill='y');self.input_text.pack(fill='both',expand=True);self.preset('em')

    def preset(self, mode):
        self.auxiliary={}
        if hasattr(self,'aux_label'):self.aux_label.configure(text='附属输入：无')
        text=BASELINE.read_text(encoding='utf-8')
        if mode=='lowbeta':text=replace_input(text,{'BETAE_UNIT':.0001,'N_FIELD':3})
        if mode=='es':text=replace_input(text,{'N_FIELD':1})
        self.input_text.delete('1.0','end');self.input_text.insert('1.0',text)

    def load_input(self):
        path=filedialog.askopenfilename(parent=self,title='选择 input.cgyro',filetypes=[('CGYRO 输入','*cgyro*'),('所有文件','*')])
        if path:self.set_input_path(Path(path))

    def set_input_path(self,path):
        text=path.read_text(encoding='utf-8');cfg=parse_input(text)
        self.input_text.delete('1.0','end');self.input_text.insert('1.0',text)
        for key in ('KY','N_ENERGY','N_XI'):
            if key in cfg:self.scan_vars[key].set(str(cfg[key]))
        self.auxiliary={p.name:str(p) for p in path.parent.glob('input.*') if p.is_file() and p.name not in ('input.cgyro','input.cgyro.gen')}
        self.aux_label.configure(text='附属输入：'+(', '.join(self.auxiliary) or '无'))

    def apply_template(self):
        path=self.template_paths[self.template.get()];self.set_input_path(path);self.scan_vars['name'].set('CGYRO_'+path.parent.name)

    def add_auxiliary(self):
        for file in filedialog.askopenfilenames(parent=self,title='选择 input.gacode 等附属输入文件'):
            p=Path(file);self.auxiliary[p.name]=str(p)
        self.aux_label.configure(text='附属输入：'+(', '.join(self.auxiliary) or '无'))

    def make_plan(self):
        axes=json.loads(self.axes_extra.get('1.0','end').strip())
        if not isinstance(axes,dict):raise ValueError('其他扫描轴必须为 JSON 对象。')
        for key in ['KY','N_ENERGY','N_XI']:
            if key in axes:raise ValueError(key+' 已在表单中配置，不要重复写入其他扫描轴。')
            value=self.scan_vars[key].get().replace('，',',')
            axes[key]=[numeric(v.strip()) for v in value.split(',') if v.strip()]
        spec=dict(name=self.scan_vars['name'].get(),input=self.input_text.get('1.0','end'),axes=axes,diagnostics=DIAG[self.diag.get()],resources={k:v.get() for k,v in self.resource_vars.items()},auxiliary=dict(self.auxiliary))
        def done(m):
            self.show_submit_queue();self.jobs.selection_set(m['id']);self.jobs.see(m['id']);self.show_project()
            self.status.set(f"已生成 {len(m['cases'])} 个独立算例；尚未提交")
        self.run('校验参数并生成扫描清单',lambda:plan(spec),done)

    def build_jobs(self):
        bar=ttk.Frame(self.job_tab);bar.pack(fill='x',pady=(0,8))
        self.button(bar,'刷新项目',self.refresh_projects)
        self.button(bar,'打开项目目录',lambda:open_file(project(self.job_id())))
        self.button(bar,'查看提交脚本',lambda:self.text_dialog('submit.sbatch',(project(self.job_id())/'submit.sbatch').read_text(encoding='utf-8')))
        self.jobs=self.table(self.job_tab,['name','count','state','job','resource'],[300,80,110,150,300],['项目','算例数','状态','Slurm 作业号','每例资源 / 最大并发'])
        self.jobs.bind('<<TreeviewSelect>>',lambda _:self.guard(self.show_project))
        self.project_info=tk.Text(self.job_tab,height=7,wrap='word',font=(self.family,10),background='white',relief='flat',padx=12,pady=10,state='disabled');self.project_info.pack(fill='x',pady=12)
        action=FlowRow(self.job_tab);action.pack(side='bottom',before=self.jobs.master,fill='x')
        self.button(action,'1  预检',lambda:self.job_action('preflight'))
        self.button(action,'2  提交这批算例',lambda:self.job_action('submit'),True)
        self.button(action,'检查作业状态',lambda:self.job_action('status'))
        self.button(action,'下载并导入结果',lambda:self.job_action('download'))
        self.download_diag=tk.BooleanVar(value=True);ttk.Checkbutton(action,text='包含末帧 H 与场历史',variable=self.download_diag).pack(side='left',padx=12)
        ttk.Label(self.job_tab,text='预检会上传输入并运行 CGYRO 参数解析和 sbatch --test-only。只有点击「提交这批算例」才启动计算。',style='Hint.TLabel').pack(anchor='w',pady=12)

    def refresh_projects(self):
        keep=self.jobs.selection();self.jobs.delete(*self.jobs.get_children())
        for file in sorted((DATA/'projects').glob('*/manifest.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            m=read(file);r=m['resources'];self.jobs.insert('','end',iid=m['id'],values=[m['name'],len(m['cases']),STATUS.get(m['status'],m['status']),m.get('job_id','—'),f"1 MPI × {r['threads']} OMP · {r['memory_gb']} GB · 并发 {r['parallel']}"])
        self.jobs.selection_set([k for k in keep if self.jobs.exists(k)])

    def job_id(self):
        ids=self.jobs.selection()
        if len(ids)!=1:raise ValueError('请选择一个项目。')
        return ids[0]

    def show_project(self):
        if len(self.jobs.selection())!=1:return
        m=read(project(self.job_id())/'manifest.json')
        text=f"{m['name']}  ·  {len(m['cases'])} 个算例\n扫描轴：{json.dumps(m['axes'],ensure_ascii=False)}\n服务器目录：{m['remote_root']}\n连接：{m.get('connection',{}).get('mode','shenma')}    环境：{m['environment']}\n诊断：{m['diagnostics']}    输入已逐例通过本地 CGYRO 参数解析器。"
        self.project_info.configure(state='normal');self.project_info.delete('1.0','end');self.project_info.insert('1.0',text);self.project_info.configure(state='disabled')

    def job_action(self, action):
        pid=self.job_id();m=read(project(pid)/'manifest.json');diag=self.download_diag.get()
        if action=='submit' and m['status'] not in ('validated','submitted'):raise ValueError('请先对这批输入执行预检。')
        def done(value):
            self.refresh_results();self.show_project();self.text_dialog({'preflight':'预检结果','submit':'提交回执','status':'作业状态','download':'下载结果'}[action],value)
        self.run({'preflight':'预检输入、环境和资源','submit':'提交 Slurm 数组','status':'读取队列与停止原因','download':'回收计算输出'}[action],lambda:remote(pid,action,diag),done)


    def build_environment(self):
        form=ttk.LabelFrame(self.env_tab,text='Linux 桌面与计算环境');form.pack(fill='x',pady=(0,15));cfg=connection();self.env_vars={}
        self.mode=tk.StringVar(value=next(k for k,v in MODES.items() if v==cfg['mode']))
        ttk.Label(form,text='运行方式').grid(row=0,column=0,sticky='w',pady=10)
        ttk.Combobox(form,textvariable=self.mode,state='readonly',values=list(MODES),width=36).grid(row=0,column=1,sticky='w',padx=14)
        fields=[('ssh_host','SSH 主机 / 别名'),('ssh_port','SSH 端口'),('remote_base','服务器项目根目录'),('environment','CGYRO 环境脚本'),('slurm_bin','Slurm 程序目录'),('parser','本地 cgyro_parse.py'),('gacode_tools','GACODE 工具根目录')]
        for i,(key,label) in enumerate(fields,1):
            ttk.Label(form,text=label).grid(row=i,column=0,sticky='w',pady=10);var=tk.StringVar(value=str(cfg[key]));self.env_vars[key]=var
            ttk.Entry(form,textvariable=var,width=95).grid(row=i,column=1,sticky='ew',padx=14)
        form.columnconfigure(1,weight=1)
        row=ttk.Frame(self.env_tab);row.pack(fill='x');self.button(row,'保存环境',self.save_env,True);self.button(row,'测试连接（只读）',self.test_env);self.button(row,'使用说明',lambda:open_file(HERE/'README.md'))
        text=('在合肥、太原或神马的 Linux 桌面运行时，选择「本机 Slurm」并使用对应站点环境。\n'
              '需要从桌面连接另一台服务器时选择 SSH；使用 OpenSSH 密钥或 SSH agent，主机必须已在 known_hosts 中。\n'
              '环境更改只影响新建项目；已有项目保留创建时的服务器和运行环境。\n\n'
              'N_ENERGY 与 N_XI 独立设置；输入先由 CGYRO 解析器检查，再做服务器预检。\n'
              '内置速度空间重建可选择离子物种，并自动识别电子。缺失 H 或不支持的布局会列出原因。\n'
              'DMD 需要完整复电势历史；图中使用留出时段检验，不把正常作业退出当作频率收敛。\n\n'
              '工作目录：'+str(DATA))
        ttk.Label(self.env_tab,text=text,justify='left',wraplength=1150,style='Hint.TLabel').pack(anchor='w',pady=25)
        self.update_runtime()

    def save_env(self):
        values={k:v.get().strip() for k,v in self.env_vars.items()};values['mode']=MODES[self.mode.get()]
        save_connection(values);self.update_runtime();self.status.set('运行环境已保存 · 对新项目生效')

    def test_env(self):
        self.save_env();self.run('读取计算环境',test_connection,lambda value:self.text_dialog('连接与环境检查',value))

    def update_runtime(self):
        cfg=connection();self.runtime.configure(text='原生桌面  ·  '+next(k for k,v in MODES.items() if v==cfg['mode']))


def main():
    try:Workbench().mainloop()
    except RuntimeError as exc:
        root=tk.Tk();root.withdraw()
        messagebox.showerror('CGYRO display setup',str(exc),parent=root);root.destroy()
        raise


if __name__=='__main__':main()
