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

STATUS = {'freq_stop': '频率停止', 'time_limit': '到时限', 'incomplete': '未完整结束',
          'unknown': '未知', 'prepared': '已生成', 'validated': '预检通过', 'submitted': '已提交'}
MODES = {'本机 Slurm（Linux 桌面）': 'local', 'SSH 到计算服务器': 'ssh',
         '原 Windows 神马会话': 'shenma'}
DIAG = {'仅频率': 'scalar', '频率 + 场历史（DMD）': 'field', '频率 + H + 场历史': 'velocity'}


def open_file(path):
    path = str(Path(path).resolve())
    if os.name == 'nt': os.startfile(path)
    else: subprocess.Popen(['xdg-open', path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Workbench(tk.Tk):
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
        self.option_add('*Font','TkDefaultFont')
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
        head = ttk.Frame(self, padding=(20, 10)); head.pack(fill='x')
        ttk.Label(head, text='CGYRO  /  H 速度空间与线性诊断', style='Title.TLabel').pack(side='left')
        self.runtime = ttk.Label(head, style='Hint.TLabel'); self.runtime.pack(side='right')
        self.tabs = ttk.Notebook(self); self.tabs.pack(fill='both', expand=True, padx=18)
        self.h_tab = self.new_tab('H 浏览器')
        self.result_tab = self.new_tab('对比与报告')
        self.scan_tab = self.new_tab('建立扫描')
        self.job_tab = self.new_tab('作业管理')
        self.pdf_tab = self.new_tab('报告预览')
        self.official_tab = self.new_tab('官方工具')
        self.env_tab = self.new_tab('运行环境',scroll=True)
        self.update_tab = self.new_tab('在线更新',scroll=True)
        from hview import HExplorer
        self.h_explorer=HExplorer(self,self.h_tab)
        self.build_results(); self.build_scan(); self.build_jobs(); self.build_reports(); self.build_official(); self.build_environment()
        self.build_updates()
        bottom = ttk.Frame(self, padding=(20, 10)); bottom.pack(side='bottom',before=self.tabs,fill='x')
        self.status = tk.StringVar(value='就绪 · H 按切片读取；扫描、官方工具和 PDF 在相应页面')
        ttk.Label(bottom, textvariable=self.status).pack(side='left')
        self.progress = ttk.Progressbar(bottom, mode='indeterminate', length=170); self.progress.pack(side='right')
        self.refresh_results(); self.refresh_projects(); self.refresh_reports()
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

    def workspace_record(self):
        return dict(app_id=APP_ID,schema=1,h=self.h_explorer.workspace(),selected_results=list(self.results.selection()),
                    result_filter=self.query.get(),report={k:v.get() for k,v in self.kinds.items()})

    def save_workspace(self):
        from core import dump
        p=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='CGYRO_H_workspace.json',filetypes=[('工作区','*.json')])
        if p:dump(p,self.workspace_record());self.status.set('工作区已保存；只保存路径和选项')

    def restore_workspace(self,record):
        if record.get('app_id')!=APP_ID or record.get('schema')!=1:raise ValueError('不是本工具支持的工作区')
        self.h_explorer.restore(record.get('h',{}));self.query.set(record.get('result_filter',''))
        self.results.selection_set([k for k in record.get('selected_results',[]) if self.results.exists(k)])
        for k,v in record.get('report',{}).items():
            if k in self.kinds:self.kinds[k].set(v)
        self.tabs.select(self.h_tab);self.status.set('已恢复工作区；尚未读取 H 数据')

    def load_workspace(self):
        p=filedialog.askopenfilename(parent=self,filetypes=[('工作区','*.json')])
        if p:self.restore_workspace(read(p))

    def open_result_h(self):
        ids=self.results.selection()
        if len(ids)!=1:raise ValueError('请选择一个算例打开 H；多个算例请生成对比报告')
        self.h_explorer.source.set(self.rows[ids[0]]['source']);self.tabs.select(self.h_tab);self.h_explorer.inspect()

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
        b = ttk.Button(parent, text=text, command=lambda: self.guard(command), style='Accent.TButton' if accent else 'TButton')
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

    def build_results(self):
        top = FlowRow(self.result_tab); top.pack(fill='x', pady=(0, 10))
        self.button(top, '导入算例目录', lambda: self.import_source(True), True)
        self.button(top, '导入响应 NPZ', lambda: self.import_source(False))
        self.button(top, '刷新', self.refresh_results)
        self.button(top, '打开 H', self.open_result_h)
        self.button(top, '全选可见', lambda: self.results.selection_set(self.results.get_children()))
        self.button(top, '清空选择', lambda: self.results.selection_remove(self.results.selection()))
        self.button(top, '移出列表', self.remove_results)
        self.query = tk.StringVar(); ttk.Entry(top, textvariable=self.query, width=26).pack(side='right', padx=5)
        ttk.Label(top, text='筛选').pack(side='right'); self.query.trace_add('write', lambda *_: self.refresh_results())
        self.results = self.table(self.result_tab,
            ['label','grid','ky','beta','nu','trap','gamma','omega','time','state','data'],
            [240,85,65,95,95,65,100,100,65,95,100],
            ['算例','NE × Nξ','ky','βe','νee','Trap','γ','ωr','末时刻','停止条件','诊断数据'])
        self.results.bind('<Double-1>', lambda _: self.guard(self.show_result))
        self.results.bind('<<TreeviewSelect>>', lambda _: self.update_count())
        self.count = tk.StringVar(); ttk.Label(self.result_tab, textvariable=self.count, style='Hint.TLabel').pack(anchor='w', pady=7)
        controls = ttk.LabelFrame(self.result_tab, text='报告内容'); controls.pack(side='bottom',before=self.results.master,fill='x', pady=(2, 6))
        row = FlowRow(controls); row.pack(fill='x')
        self.kinds = {}
        for key, label, default in [('frequency','实频 / 增长率 / 网格误差',True),('time','未收敛时间演化',True),('velocity','离子幅值 + 电子幅角 / 幅值',True),('dmd','未收敛 DMD',False)]:
            self.kinds[key] = tk.BooleanVar(value=default)
            ttk.Checkbutton(row, text=label, variable=self.kinds[key]).pack(side='left', padx=(0, 16), pady=5)
        row = FlowRow(controls); row.pack(fill='x', pady=6)
        self.axis = tk.StringVar(value='KY'); ttk.Label(row, text='扫描横轴').pack(side='left')
        ttk.Combobox(row, textvariable=self.axis, values=['KY','N_ENERGY','N_XI','NU_EE','SCALE_TRAP','BETAE_UNIT','E_MAX','Q','S','RMIN','DLNTDR_1','DLNNDR_1','N_THETA','N_RADIAL'], width=15).pack(side='left', padx=(8, 18))
        self.start = self.inline_entry(row, '时间起点', '20', 7)
        self.rank = self.inline_entry(row, 'DMD 秩', '2', 5)
        self.train = self.inline_entry(row, '训练比例', '0.75', 6)
        self.button(row, '生成并预览 PDF', self.make_report, True)
        row2=FlowRow(controls);row2.pack(fill='x',pady=4)
        self.ref_ne=self.inline_entry(row2,'参考 NE','24',5);self.ref_nxi=self.inline_entry(row2,'参考 Nξ','48',5)
        self.ion=self.inline_entry(row2,'离子索引（从 0）','0',4)
        ttk.Label(row2,text='电子按电荷符号识别；无动理学电子时只画离子幅值。',style='Hint.TLabel').pack(side='left')
        ttk.Label(controls, text='频率停止取末帧；到时限取末 20 次均值及范围。参考网格仅匹配同物理设置的已收敛算例。双击查看来源和参数。', style='Hint.TLabel').pack(anchor='w', pady=(3, 0))

    def inline_entry(self, parent, label, value, width=10):
        if isinstance(parent,FlowRow):
            group=ttk.Frame(parent);group.pack(side='left');parent=group
        ttk.Label(parent, text=label).pack(side='left', padx=(0, 7))
        var = tk.StringVar(value=value); ttk.Entry(parent, textvariable=var, width=width).pack(side='left', padx=(0, 18)); return var

    def import_source(self, directory):
        source = filedialog.askdirectory(parent=self, title='选择包含 CGYRO 输出的目录（递归导入）') if directory else filedialog.askopenfilename(parent=self, filetypes=[('算例 NPZ','*.npz')])
        if source:
            def done(value):
                self.refresh_results(); self.status.set(f"导入 {value['imported']} 个算例；跳过 {len(value['skipped'])} 个文件")
                if value['skipped']: self.text_dialog('导入结果与跳过原因', value)
            self.run('读取已有计算结果', lambda: import_results(source), done)

    def refresh_results(self):
        keep = self.results.selection(); self.rows = {r['id']: r for r in inventory()}
        self.results.delete(*self.results.get_children()); query = self.query.get().lower().strip()
        for key, r in self.rows.items():
            values = [r['label'],f"{r['ne']} × {r['nxi']}",f"{r['ky']:g}",f"{r['beta']:.6g}",f"{r['nu']:.6g}",f"{r['trap']:g}",f"{r['gamma']:.6f}",f"{r['omega']:.6f}",f"{r['t_end']:g}",STATUS.get(r['status'],r['status']),('H ' if r['velocity'] else '')+('场历史' if r['fields'] else '') or '频率']
            if query and query not in ' '.join(map(str, values)).lower() and query not in r['source'].lower(): continue
            self.results.insert('', 'end', iid=key, values=values)
        self.results.selection_set([k for k in keep if self.results.exists(k)]); self.update_count()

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

    def make_report(self):
        rows = selected(list(self.results.selection()))
        if len(rows)>200: raise ValueError('单次最多绘制 200 个算例，请分组选择。')
        opts = dict(kinds=[k for k,v in self.kinds.items() if v.get()], axis=self.axis.get(),
                    start=float(self.start.get()), rank=int(self.rank.get()), train_fraction=float(self.train.get()),
                    reference_grid=[int(self.ref_ne.get()),int(self.ref_nxi.get())],ion_species=int(self.ion.get()))
        def work():
            from plots import report
            return report(rows, opts)
        def done(value):
            self.show_pdf(DATA/'reports'/value['id']/'report.pdf'); self.tabs.select(self.pdf_tab)
            self.status.set(f"已生成 {value['pages']} 页 PDF；缺失诊断 {len(value['warnings'])} 项")
            if value['warnings']: self.text_dialog('报告中的缺失项', value['warnings'])
        self.run(f'正在为 {len(rows)} 个算例生成报告', work, done)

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
        row=ttk.Frame(left);row.pack(fill='x');self.button(row,'生成输入与提交脚本',self.make_plan,True)
        ttk.Label(left,text='生成后在「作业管理」检查清单、执行预检和提交。\n基准物理参数保留在右侧；扫描轴只覆盖对应参数。',style='Hint.TLabel').pack(anchor='w',pady=10)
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
            self.tabs.select(self.job_tab);self.jobs.selection_set(m['id']);self.jobs.see(m['id']);self.show_project()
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

    def build_reports(self):
        pane=ttk.Panedwindow(self.pdf_tab,orient='horizontal');pane.pack(fill='both',expand=True)
        left=ttk.Frame(pane);right=ttk.Frame(pane);pane.add(left,weight=1);pane.add(right,weight=4)
        bar=ttk.Frame(left);bar.pack(fill='x',pady=(0,8))
        self.button(bar,'刷新',self.refresh_reports);self.button(bar,'打开 PDF',self.choose_pdf)
        self.reports=self.table(left,['name','pages'],[220,60],['生成时间 / 报告','页数'])
        self.reports.bind('<<TreeviewSelect>>',lambda _:self.guard(self.select_report))
        foot=ttk.Frame(left);foot.pack(fill='x');self.button(foot,'打开输出目录',lambda:open_file(DATA/'reports'))
        nav=FlowRow(right,padding=(12,0,0,8));nav.pack(fill='x')
        self.button(nav,'上一页',lambda:self.change_page(-1));self.button(nav,'下一页',lambda:self.change_page(1))
        self.page_text=tk.StringVar(value='尚未打开报告');ttk.Label(nav,textvariable=self.page_text).pack(side='left',padx=10)
        self.button(nav,'外部阅读器',lambda:open_file(self.pdf.name) if self.pdf else None)
        self.preview=tk.Canvas(right,background='#dce5e9',highlightthickness=0);self.preview.pack(fill='both',expand=True,padx=(12,0))
        self.preview.bind('<Configure>',self.resize_preview)
        self.preview.create_text(360,180,text='选择报告或生成新的 PDF\n\n原有专题 PDF 也可以直接打开',fill='#607b87',font=(self.family,14),justify='center')

    def refresh_reports(self):
        from datetime import datetime
        keep=self.reports.selection();self.reports.delete(*self.reports.get_children())
        for file in sorted((DATA/'reports').glob('*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            m=read(file)
            if (file.parent/'report.pdf').exists():self.reports.insert('','end',iid=str(file.parent),values=[datetime.fromtimestamp(file.stat().st_mtime).strftime('%m-%d %H:%M')+f" · {m.get('case_count','?')} 例",m['pages']])
        self.reports.selection_set([k for k in keep if self.reports.exists(k)])

    def choose_pdf(self):
        path=filedialog.askopenfilename(parent=self,filetypes=[('PDF','*.pdf')])
        if path:self.show_pdf(path)

    def select_report(self):
        ids=self.reports.selection()
        if ids:self.show_pdf(Path(ids[0])/'report.pdf')

    def show_pdf(self,path):
        import fitz
        new=fitz.open(path)
        if not len(new):new.close();raise ValueError('PDF 没有页面。')
        if self.pdf:self.pdf.close()
        self.pdf=new;self.pdf_page=0;self.after_idle(self.render_pdf)

    def change_page(self,delta):
        if self.pdf:self.pdf_page=max(0,min(len(self.pdf)-1,self.pdf_page+delta));self.render_pdf()

    def resize_preview(self,_):
        if self._render_after:self.after_cancel(self._render_after)
        self._render_after=self.after(150,self.render_pdf)

    def render_pdf(self):
        self._render_after=None
        if not self.pdf:return
        import fitz
        from PIL import Image,ImageTk
        page=self.pdf[self.pdf_page];w=max(80,self.preview.winfo_width()-24);h=max(80,self.preview.winfo_height()-24)
        zoom=min(w/page.rect.width,h/page.rect.height,2)
        pix=page.get_pixmap(matrix=fitz.Matrix(zoom,zoom),alpha=False)
        self.preview_image=ImageTk.PhotoImage(Image.frombytes('RGB',(pix.width,pix.height),pix.samples))
        self.preview.delete('all');self.preview.create_image(self.preview.winfo_width()/2,self.preview.winfo_height()/2,image=self.preview_image)
        self.page_text.set(f'{self.pdf_page+1} / {len(self.pdf)} 页')

    def build_official(self):
        from official import PLOTS, UTILITIES, inspect_source
        source=ttk.LabelFrame(self.official_tab,text='原生 CGYRO 输出目录');source.pack(fill='x',pady=(0,10))
        self.official_source=tk.StringVar()
        ttk.Entry(source,textvariable=self.official_source).pack(side='left',fill='x',expand=True,padx=(0,10))
        def browse():
            path=filedialog.askdirectory(parent=self,title='选择原生 CGYRO 算例目录')
            if path:self.official_source.set(path)
        self.button(source,'选择目录',browse)
        self.button(source,'使用选中算例',self.use_official_source)
        self.button(source,'检查输出',lambda:self.text_dialog('输出文件检查',inspect_source(self.official_source.get())))
        pane=ttk.Panedwindow(self.official_tab,orient='horizontal');pane.pack(fill='both',expand=True)
        left=ttk.Frame(pane);scroll=ScrollFrame(pane,width=470);right=scroll.body;pane.add(left,weight=1);pane.add(scroll,weight=0)
        split_size(pane,540,400,480)
        ttk.Label(left,text='绘图类型 · Ctrl / Shift 多选',style='Hint.TLabel').pack(anchor='w',pady=6)
        self.official_plots=self.table(left,['kind','title','group'],[100,280,100],['接口','内容','类别'])
        for key,(label,group) in PLOTS.items():self.official_plots.insert('','end',iid=key,values=[key,label,group])
        self.official_plots.selection_set(['freq','ball','geo','error'])
        options=ttk.LabelFrame(right,text='官方接口参数');options.pack(fill='x')
        self.official_vars={}
        for i,(key,label,default) in enumerate([('spec','物种索引（从 0）','0'),('field','场 0:φ  1:A∥  2:B∥','0'),('itime','时间帧（-1 为末帧）','-1'),('w','平均窗口（末段比例或 t1,t2）','0.5'),('norm','归一化（elec / 物种索引）','elec')]):
            ttk.Label(options,text=label).grid(row=i,column=0,sticky='w',pady=5)
            var=tk.StringVar(value=default);self.official_vars[key]=var
            ttk.Entry(options,textvariable=var,width=18).grid(row=i,column=1,sticky='ew',padx=(14,0))
        options.columnconfigure(1,weight=1)
        ttk.Label(right,text='高级参数 JSON · 例如 {"ie": 3, "theta": 0}',style='Hint.TLabel').pack(anchor='w',pady=(14,5))
        self.official_extra=tk.Text(right,height=4,wrap='word',font=(self.family,10));self.official_extra.pack(fill='x');self.official_extra.insert('1.0','{}')
        row=ttk.Frame(right);row.pack(fill='x',pady=10)
        self.button(row,'绘制并预览 PDF',lambda:self.run_official(),True)
        self.button(row,'查看全部参数',self.official_help)
        utility=ttk.LabelFrame(right,text='数值与输入工具');utility.pack(fill='x',pady=10)
        self.official_utility=tk.StringVar(value=next(iter(UTILITIES.values())))
        ttk.Combobox(utility,textvariable=self.official_utility,values=list(UTILITIES.values()),state='readonly',width=40).pack(fill='x')
        row=ttk.Frame(utility);row.pack(fill='x',pady=(8,0));self.button(row,'执行并查看输出',lambda:self.run_official(utility=True))
        ttk.Label(right,text='使用 GACODE 当前源码的绘图与读取接口，保留其归一化。\n源算例只读，所有 PDF、数值和日志写入独立报告目录。\nH 图需要完整 H 历史；文件缺失或不适用时显示具体原因。\n可在运行环境中换用自己的 GACODE 工具目录。',style='Hint.TLabel',wraplength=470,justify='left').pack(anchor='w',pady=12)

    def use_official_source(self):
        ids=self.results.selection()
        if len(ids)!=1:raise ValueError('先在「结果与诊断」中选中一个原生算例。')
        path=Path(self.rows[ids[0]]['source'])
        if path.suffix=='.npz':raise ValueError('响应 NPZ 不包含完整官方诊断数据，请选择原生输出目录。')
        self.official_source.set(str(path if path.is_dir() else path.parent))

    def official_help(self):
        from official import root
        text=(root()/'f2py/pygacode/cgyro/data_plot.py').read_text(encoding='utf-8')
        start=text.index('   def plot_dictinit');end=text.index('   def plot_freq',start)
        self.text_dialog('官方参数默认值',text[start:end]+'\n\n额外参数 memory_limit_mb：单文件读取上限，默认 1024 MB。\n官方 DMD 可设置 observables、mmin、tol、eps、sample_step、time_fraction。\n通量窗口统计可设置 dt、nstd。')

    def run_official(self,utility=False):
        from official import execute, UTILITIES
        source=self.official_source.get().strip()
        if not source:raise ValueError('请选择原生 CGYRO 输出目录。')
        options=json.loads(self.official_extra.get('1.0','end'))
        if not isinstance(options,dict):raise ValueError('高级参数必须为 JSON 对象。')
        for key,var in self.official_vars.items():options[key]=int(var.get()) if key in ('spec','field','itime') else var.get().strip()
        tool=next(k for k,v in UTILITIES.items() if v==self.official_utility.get()) if utility else None
        kinds=list(self.official_plots.selection())
        def done(result):
            if result['pages']:
                self.show_pdf(Path(result['output'])/'report.pdf');self.tabs.select(self.pdf_tab)
            if result['warnings'] or utility or not result['pages']:self.text_dialog('官方工具输出',result)
            self.status.set(f"官方工具完成 · {result['pages']} 页 · 输出：{result['output']}")
        self.run('运行 GACODE 官方接口',lambda:execute(source,kinds,options,tool),done)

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

    def close(self):
        if self.busy:messagebox.showinfo('操作尚未结束','当前操作完成后再关闭，以便保存结果和提交回执。',parent=self);return
        if self.pdf:self.pdf.close()
        self.pool.shutdown(wait=False);self.destroy()


def main():
    try:Workbench().mainloop()
    except RuntimeError as exc:
        root=tk.Tk();root.withdraw()
        messagebox.showerror('CGYRO display setup',str(exc),parent=root);root.destroy()
        raise


if __name__=='__main__':main()
