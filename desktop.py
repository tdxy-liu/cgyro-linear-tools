"""Native Tk desktop frontend; no HTTP listener or browser dependency."""
from __future__ import annotations
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import logging
from concurrent.futures import ThreadPoolExecutor
from tk_runtime import prepare_tk_runtime
prepare_tk_runtime()
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font
from ui_fonts import gui_font_family
from ui_layout import ScrollFrame, FlowRow, fit_window, split_size, ThinSeparator, Tooltip
from ui_controls import MenuSelect, action_menu

from core import (DATA, HERE, BASELINE, connection, save_connection, test_connection,
                  inventory, import_results, selected, plan, read, project, remote,
                  replace_input, numeric, parse_input)
from version import VERSION, APP_ID
from workflow_ui import WorkflowUI
from scan_ui import ScanUI
from job_ui import JobUI

STATUS = {'freq_stop': '频率停止', 'time_limit': '到时限', 'incomplete': '未完整结束',
          'unknown': '未知', 'prepared': '已生成', 'validated': '预检通过', 'submitted': '已提交'}
MODES = {'本机 Slurm (Linux 桌面) ': 'local', 'SSH 到计算服务器': 'ssh',
         '原 Windows 神马会话': 'shenma'}

from ui_theme import THEMES, configure_theme as _configure_theme

def open_file(path):
    path = str(Path(path).resolve())
    if os.name == 'nt': os.startfile(path)
    else: subprocess.Popen(['xdg-open', path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Workbench(ScanUI, JobUI, WorkflowUI, tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'CGYRO Linear Workbench {VERSION}')
        fit_window(self)
        DATA.mkdir(parents=True, exist_ok=True)
        family, self.cjk = gui_font_family(self)
        if not self.cjk:
            self.destroy()
            raise RuntimeError('Chinese font rendering is unavailable. Install the private Xft Tk runtime and bundled CJK fonts; run check_environment.py --gui.')
        self.family = family
        for name in ['TkDefaultFont', 'TkTextFont', 'TkMenuFont', 'TkHeadingFont', 'TkTooltipFont', 'TkCaptionFont', 'TkSmallCaptionFont', 'TkIconFont']:
            font.nametofont(name, root=self).configure(family=family, size=-14)
        font.nametofont('TkFixedFont', root=self).configure(size=-14)
        _configure_theme(self, family)
        from i18n import install
        self.i18n = install(self, data_dir=DATA)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='cgyro')
        self.events = queue.Queue(); self.busy = False; self.pdf = None; self.pdf_page = 0
        self._render_after = None
        self.history=[]
        self.build_menu()
        self.build_workflow()
        self.i18n.refresh()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self._poll_after=self.after(100, self.poll)

    def new_tab(self, text, scroll=False):
        frame = ttk.Frame(self.tabs, padding=8); self.tabs.add(frame, text=text)
        if scroll:
            view=ScrollFrame(frame);view.pack(fill='both',expand=True);return view.body
        return frame

    def build_menu(self):
        bar=tk.Menu(self,tearoff=False,borderwidth=0)
        work=tk.Menu(bar,tearoff=False)
        work.add_command(label='打开工作区…',command=lambda:self.guard(self.load_workspace))
        work.add_command(label='保存工作区…',command=lambda:self.guard(self.save_workspace))
        work.add_separator()
        work.add_command(label='退出',command=self.close)
        bar.add_cascade(label='文件',menu=work)

        cases=tk.Menu(bar,tearoff=False)
        cases.add_command(label='算例库…',command=lambda:self.guard(self.open_library))
        cases.add_command(label='导入目录…',command=lambda:self.guard(lambda:self.import_source(True)))
        cases.add_command(label='导入算例 NPZ…',command=lambda:self.guard(lambda:self.import_source(False)))
        cases.add_separator()
        cases.add_command(label='作业队列',command=self.show_submit_queue)
        bar.add_cascade(label='算例',menu=cases)

        plot=tk.Menu(bar,tearoff=False)
        plot.add_command(label='绘制',command=lambda:self.guard(self.draw_selected))
        plot.add_command(label='绘图参数…',command=lambda:self.guard(self.open_parameters))
        plot.add_separator()
        plot.add_command(label='导出图页',command=lambda:self.tabs.select(self.export_page))
        bar.add_cascade(label='绘图',menu=plot)

        settings=tk.Menu(bar,tearoff=False)
        settings.add_command(label='连接与计算环境',command=lambda:self.guard(self.open_settings))
        settings.add_command(label='在线更新',command=lambda:self.guard(lambda:self.open_settings(1)))
        bar.add_cascade(label='设置',menu=settings)

        help_menu=tk.Menu(bar,tearoff=False)
        help_menu.add_command(label='使用说明',command=lambda:open_file(HERE/'README.md'))
        help_menu.add_command(label='操作记录',command=lambda:self.text_dialog('本次操作记录','\n'.join(self.history)))
        help_menu.add_separator()
        help_menu.add_command(label='工具定位',command=lambda:self.text_dialog('CGYRO 线性工作台',
            '重点：大型 H 文件的按需读取、速度空间重建、相位 / 幅值 / 实虚部、未收敛诊断和报告。\n\n'
            'CGYRO-TGLF-scan：在 OMFIT 中管理物理扫描、输入与标量结果。本工具直接打开它生成的原生算例目录；不要求把大型 H 数组载入 OMFIT 项目。\n\n'
            'CGYRO plot tools：非线性绘图。此处借鉴其桌面交互、工作区与更新流程，保留独立应用身份及发布通道。'))
        bar.add_cascade(label='帮助',menu=help_menu)
        self.i18n.add_menu(bar)
        self.main_menu=bar
        self.configure(menu=bar)


    def save_workspace(self):
        from core import dump
        p=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='CGYRO_H_workspace.json',filetypes=[('工作区','*.json')])
        if p:dump(p,self.workspace_record());self.status.set('工作区已保存')

    def load_workspace(self):
        p=filedialog.askopenfilename(parent=self,filetypes=[('工作区','*.json')])
        if p:self.restore_workspace(read(p))

    def build_updates(self):
        import updates
        tab=self.update_tab;cfg=updates.config();self.release_candidate=None
        ttk.Label(tab,text=f'CGYRO Linear Workbench  {VERSION}',style='Title.TLabel').pack(anchor='w',pady=10)
        source=ttk.LabelFrame(tab,text='发布源');source.pack(fill='x',pady=10)
        self.update_repo=tk.StringVar(value=cfg.get('repository',''));self.update_url=tk.StringVar(value=cfg.get('manifest_url',''))
        for label,var in [('GitHub 仓库 (owner/repository) ',self.update_repo),('更新清单 URL（可选）',self.update_url)]:
            row=ttk.Frame(source);row.pack(fill='x',pady=6);ttk.Label(row,text=label,width=38).pack(side='left');ttk.Entry(row,textvariable=var).pack(side='left',fill='x',expand=True)
        from update_connection_ui import UpdateConnectionEditor
        self.update_connection_editor=UpdateConnectionEditor(tab)
        self.update_connection_editor.pack(fill='x',pady=10)
        row=FlowRow(tab);row.pack(fill='x',pady=10)
        self.button(row,'保存设置',self.save_update_source);self.button(row,'检查更新',self.check_update,True)
        self.button(row,'下载并校验',self.stage_update);self.button(row,'启用更新',self.activate_update)
        self.button(row,'回退上一版',self.rollback_update);self.button(row,'导入更新包…',self.offline_update)
        self.update_message=tk.StringVar(value='发布源尚未配置。' if not any(cfg.values()) else '尚未检查更新')
        ttk.Label(tab,textvariable=self.update_message,wraplength=1000,justify='left').pack(anchor='w',pady=12)
        self.release_notes=tk.Text(tab,wrap='word',height=12,padx=12,pady=10,font=(self.family,-14))
        self.release_notes.pack(fill='both',expand=True);self.release_notes.insert('1.0','更新说明');self.release_notes.configure(state='disabled')

    def save_update_source(self):
        import updates
        self.update_connection_editor.config_value()
        updates.save_source(self.update_repo.get().strip(),self.update_url.get().strip());self.release_candidate=None
        self.update_connection_editor.save()
        self.update_message.set('更新设置已保存')

    def check_update(self):
        import updates
        self.save_update_source()
        def done(m):
            self.release_candidate=m
            self.update_message.set(f"当前 {VERSION}；发布 {m['version']}。"+('有新版本，可下载校验。' if m['available'] else '没有更高版本。'))
            self.release_notes.configure(state='normal');self.release_notes.delete('1.0','end')
            self.release_notes.insert('1.0',m.get('notes','无发布说明')+'\n\n'+m['url']+'\nSHA256: '+m['sha256']);self.release_notes.configure(state='disabled')
        self.run('检查在线更新',updates.check,done,on_error=self.update_failed)

    def update_failed(self,message):
        self.release_candidate=None
        self.update_message.set(str(message))
        self.status.set('在线更新未完成')

    def update_progress(self,text):self.events.put((None,'update',text,None))

    def stage_update(self):
        import updates
        m=self.release_candidate
        if not m or not m['available']:raise ValueError('先检查发布源，确认有更高版本')
        self.update_connection_editor.save()
        self.run('下载并校验更新',lambda:updates.install(m,self.update_progress),self.staged_update,on_error=self.update_failed)

    def staged_update(self,r):self.update_message.set(f"{r['version']} 已校验，点击「启用更新」后下次启动生效。\n{r['path']}")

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
        if manifest:self.run('校验离线更新包',lambda:updates.stage(archive,read(manifest),self.update_progress),self.staged_update,on_error=self.update_failed)

    def button(self, parent, text, command, accent=False):
        b = ttk.Button(parent, text=text, width=0, command=lambda: self.guard(command), style='Accent.TButton' if accent else 'TButton')
        b.pack(side='left', padx=(0, 8), pady=3); return b

    def guard(self, fn):
        try: return fn()
        except Exception as e: messagebox.showerror('操作未完成', str(e), parent=self)

    def run(self, title, fn, done=None, on_error=None):
        if self.busy:
            messagebox.showinfo('正在处理', '请等待当前操作完成。', parent=self); return
        self.busy = True; self.status.set(title); self.progress.pack(side='right'); self.progress.start(50)
        self.history.append(title+' / 开始')
        def work():
            try: self.events.put((True, title, fn(), done))
            except Exception as e: self.events.put((False, title, str(e), on_error))
        self.pool.submit(work)

    def poll(self):
        try:
            ok, title, value, done = self.events.get_nowait()
            if ok is None:
                self.status.set(str(value));return
            self.busy = False; self.progress.stop(); self.progress.pack_forget(); self.status.set(title + (' / 完成' if ok else ' / 失败'))
            self.history.append(title+(' / 完成' if ok else ' / 失败:'+str(value)))
            if ok:
                for refresh in (self.refresh_projects,self.refresh_reports):
                    try:refresh()
                    except Exception as error:
                        logging.exception('Refreshing desktop results failed')
                        self.history.append('刷新失败：'+str(error))
                if done: self.guard(lambda: done(value))
            elif done: self.guard(lambda: done(value))
            else: messagebox.showerror(title, value, parent=self)
        except queue.Empty: pass
        except Exception as error:
            logging.exception('Processing task completion failed')
            self.busy=False
            self.history.append('处理任务结果失败：'+str(error))
            self.status.set('界面刷新失败，请查看操作记录。')
        finally:
            self._poll_after=self.after(100, self.poll)

    def text_dialog(self, title, value):
        p = self._cgyro_theme['palette']
        win = tk.Toplevel(self); win.title(title); win.geometry('1020x660'); win.minsize(560, 380)
        win.configure(background=p['bg'])
        win.rowconfigure(1, weight=1); win.columnconfigure(0, weight=1)
        header = ttk.Frame(win, padding=(18, 12, 18, 8))
        header.grid(row=0, column=0, sticky='ew'); header.columnconfigure(0, weight=1)
        ttk.Label(header, text=title, style='Title.TLabel').grid(row=0, column=0, sticky='w')
        ThinSeparator(header, orient='horizontal').grid(row=1, column=0, sticky='ew', pady=(8, 0))
        wrap = ttk.Frame(win, padding=(18, 4, 18, 8))
        wrap.grid(row=1, column=0, sticky='nsew'); wrap.rowconfigure(0, weight=1); wrap.columnconfigure(0, weight=1)
        body = tk.Text(wrap, wrap='word', font=(self.family, -14), padx=16, pady=14,
                       background=p['surface'], foreground=p['fg'], relief='flat',
                       highlightthickness=0, highlightbackground=p['border'], highlightcolor=p['border'])
        bar = ttk.Scrollbar(wrap, orient='vertical', command=body.yview); body.configure(yscrollcommand=bar.set)
        body.grid(row=0, column=0, sticky='nsew'); bar.grid(row=0, column=1, sticky='ns', padx=(4, 0))
        body.insert('1.0', value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)); body.configure(state='disabled')
        if title in ('CGYRO 线性工作台','本次操作记录') and isinstance(value,str):
            self.i18n.register_text(body)
        footer = ttk.Frame(win, padding=(18, 4, 18, 12))
        footer.grid(row=2, column=0, sticky='ew'); footer.columnconfigure(0, weight=1)
        ttk.Button(footer, text='关闭', style='Accent.TButton', command=win.destroy).grid(row=0, column=1, sticky='e')
        win.bind('<Escape>', lambda _e: win.destroy())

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
        source = filedialog.askdirectory(parent=self, title='选择包含 CGYRO 输出的目录 (递归导入) ') if directory else filedialog.askopenfilename(parent=self, filetypes=[('算例 NPZ','*.npz')])
        if source:
            def done(value):
                self.refresh_results(); self.status.set(f"导入 {value['imported']} 个算例；跳过 {len(value['skipped'])} 个文件")
                if value['skipped']: self.text_dialog('导入结果与跳过原因', value)
            self.run('读取已有计算结果', lambda: import_results(source), done)

    def update_count(self):
        self.count.set(f'显示 {len(self.results.get_children())} 个算例  /  已选 {len(self.results.selection())} 个')

    def remove_results(self):
        from core import dump
        ids=set(self.results.selection())
        if not ids:return
        dump(DATA/'inventory.json',[r for r in inventory() if r['id'] not in ids]);self.refresh_results()
        self.status.set('已移出所选条目；原始文件保留，可重新导入。')

    def show_result(self):
        ids = self.results.selection()
        if ids: self.text_dialog('算例来源与参数', self.rows[ids[0]])

    def build_environment(self):
        form=ttk.LabelFrame(self.env_tab,text='Linux 桌面与计算环境');form.pack(fill='x',pady=(0,15));cfg=connection();self.env_vars={}
        self.mode=tk.StringVar(value=next(k for k,v in MODES.items() if v==cfg['mode']))
        ttk.Label(form,text='运行方式').grid(row=0,column=0,sticky='w',pady=10)
        MenuSelect(form,textvariable=self.mode,state='readonly',values=list(MODES),width=36).grid(row=0,column=1,sticky='w',padx=14)
        fields=[('ssh_host','SSH 主机 / 别名'),('ssh_port','SSH 端口'),('remote_base','服务器项目根目录'),('environment','CGYRO 环境脚本'),('slurm_bin','Slurm 程序目录'),('parser','本地 cgyro_parse.py'),('gacode_tools','GACODE 工具根目录')]
        for i,(key,label) in enumerate(fields,1):
            ttk.Label(form,text=label).grid(row=i,column=0,sticky='w',pady=10);var=tk.StringVar(value=str(cfg[key]));self.env_vars[key]=var
            ttk.Entry(form,textvariable=var,width=95).grid(row=i,column=1,sticky='ew',padx=14)
        form.columnconfigure(1,weight=1)
        row=ttk.Frame(self.env_tab);row.pack(fill='x');self.button(row,'保存环境',self.save_env,True);self.button(row,'测试连接（只读）',self.test_env);self.button(row,'使用说明',lambda:open_file(HERE/'README.md'))
        ttk.Label(self.env_tab,text='工作目录：'+str(DATA),style='Hint.TLabel').pack(anchor='w',pady=12)
        self.update_runtime()

    def save_env(self):
        values={k:v.get().strip() for k,v in self.env_vars.items()};values['mode']=MODES[self.mode.get()]
        save_connection(values);self.update_runtime();self.status.set('运行环境已保存 / 对新项目生效')

    def test_env(self):
        self.save_env();self.run('读取计算环境',test_connection,lambda value:self.text_dialog('连接与环境检查',value))

    def update_runtime(self):
        cfg=connection();self.runtime.configure(text=f'v{VERSION}')


def main():
    try:Workbench().mainloop()
    except RuntimeError as exc:
        root=tk.Tk();root.withdraw()
        messagebox.showerror('CGYRO display setup',str(exc),parent=root);root.destroy()
        raise

if __name__=='__main__':main()
