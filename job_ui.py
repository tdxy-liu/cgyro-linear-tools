"""Project queue with readable feedback, case states and recoverable deletion."""
import json
import tkinter as tk
from tkinter import ttk
from core import (DATA,project,read,remote,delete_projects,project_configuration,
                  update_project_resources,validate_resources,save_resource_preferences)
from job_status import case_rows,project_state,summary,error_summary
from ui_layout import FlowRow,ThinSeparator,Tooltip
from ui_controls import action_menu
from resource_ui import MemorySetting

RESOURCE_FIELDS=[('partition','分区'),('threads','OMP 线程'),('memory_gb','内存'),
                 ('hours','时限 / 小时'),('parallel','最大并发')]

def memory_label(resources):
    return '服务器默认' if resources.get('memory_gb') is None else str(resources['memory_gb'])+' GB'


class JobUI:
    def build_jobs(self):
        self.job_feedback={}
        bar=FlowRow(self.job_tab);bar.pack(fill='x',pady=(0,8))
        self.button(bar,'刷新项目',self.refresh_projects)
        self.button(bar,'载入配置',self.load_project_configuration)
        self.job_resource_button=self.button(bar,'修改资源',self.edit_project_resources)
        self.job_retry_button=self.button(bar,'修改后重算',self.retry_failed_cases)
        self.button(bar,'删除项目',self.remove_projects)
        more=action_menu(bar,[('回收站',self.project_trash),('项目详情',self.project_details),
                             ('打开项目目录',self.open_project_directory),('查看提交脚本',self.show_project_script)],guard=self.guard)
        more.pack(side='left')
        self.button(bar,'操作日志',self.job_log)
        panes=ttk.Panedwindow(self.job_tab,orient='vertical');panes.pack(fill='both',expand=True)
        top=ttk.Frame(panes);bottom=ttk.Frame(panes);panes.add(top,weight=0);panes.add(bottom,weight=1)
        self.jobs=self.table(top,['name','id','count','state','job','resource'],[230,115,65,155,115,275],
                             ['项目','项目 ID','算例数','状态','Slurm 作业号','每例资源 / 最大并发'])
        self.jobs.configure(height=5)
        self.jobs.bind('<<TreeviewSelect>>',lambda _:self.guard(self.show_project))
        ThinSeparator(bottom).pack(fill='x',pady=(8,8))
        self.job_heading=tk.StringVar(value='请选择一个项目')
        ttk.Label(bottom,textvariable=self.job_heading,style='Section.TLabel').pack(anchor='w')
        self.job_resources=tk.StringVar(value='')
        ttk.Label(bottom,textvariable=self.job_resources,style='Hint.TLabel').pack(anchor='w',pady=(4,6))
        self.job_notice=tk.StringVar(value='')
        ttk.Label(bottom,textvariable=self.job_notice,wraplength=1000).pack(anchor='w',pady=(0,8))
        self.case_table=self.table(bottom,['case','ky','ne','nxi','state','elapsed','reason'],[110,75,95,75,120,95,230],
                                   ['算例','KY','N_ENERGY','N_XI','状态','用时','停止原因 / 排队原因'])
        self.case_table.configure(height=7)
        action=FlowRow(self.job_tab);action.pack(side='bottom',before=panes,fill='x',pady=(10,0))
        self.job_buttons={}
        for key,label in [('preflight','预检'),('submit','提交算例'),('status','检查作业状态'),('download','载入结果并绘图')]:
            self.job_buttons[key]=self.button(action,label,lambda a=key:self.job_action(a),key=='submit')
        Tooltip(self.job_buttons['preflight'],'检查输入、计算环境和资源，不启动计算。')
        Tooltip(self.job_buttons['download'],'载入所选算例；未选择时载入项目中可读取的结果。本机数据直接读取，SSH 数据按所选算例下载。')
        Tooltip(self.job_retry_button,'修改所选失败算例；未选择时使用全部失败项。')
        self.download_diag=tk.BooleanVar(value=True)
        ttk.Checkbutton(action,text='包含末帧 H 与场历史',variable=self.download_diag).pack(side='left',padx=8)
        self.refresh_projects()

    def refresh_projects(self):
        keep=self.jobs.selection();self.jobs.delete(*self.jobs.get_children())
        failures=[]
        for file in sorted((DATA/'projects').glob('*/manifest.json'),reverse=True):
            if (file.parent/'deleted.json').exists():continue
            try:
                m=read(file);r=m['resources'];statefile=file.parent/'status.json'
                result=read(statefile) if statefile.exists() else None
                self.jobs.insert('','end',iid=m['id'],values=[m['name'],m['id'],len(m['cases']),project_state(m,result),
                        m.get('job_id','—'),f"1 MPI × {r['threads']} OMP / {memory_label(r)} / 并发 {r['parallel']}"])
            except (OSError,ValueError,KeyError,TypeError,tk.TclError) as error:
                failures.append(str(file)+': '+str(error))
        self.jobs.selection_set([key for key in keep if self.jobs.exists(key)])
        self.jobs.configure(height=min(max(len(self.jobs.get_children()),2),6))
        self.show_project()
        if failures:
            self.history.extend(failures)
            self.job_notice.set(f'{len(failures)} 个项目记录无法读取，请查看操作日志。')

    def job_id(self):
        ids=self.jobs.selection()
        if len(ids)!=1:raise ValueError('请选择一个项目。')
        return ids[0]

    def show_project(self):
        if not hasattr(self,'case_table'):return
        self.case_table.delete(*self.case_table.get_children())
        for button in self.job_buttons.values():button.state(['disabled'])
        self.job_resource_button.state(['disabled'])
        if hasattr(self,'job_retry_button'):self.job_retry_button.state(['disabled'])
        if len(self.jobs.selection())!=1:
            self.job_heading.set('请选择一个项目');self.job_resources.set('');self.job_notice.set('');return
        pid=self.job_id();m=read(project(pid)/'manifest.json');r=m['resources']
        result=read(project(pid)/'status.json') if (project(pid)/'status.json').exists() else None
        self.job_heading.set(m['name']+' / '+pid)
        self.job_resources.set(f"分区 {r['partition']} / {r['threads']} OMP / {memory_label(r)} / {r['hours']} 小时 / 最大并发 {r['parallel']}")
        rows=case_rows(m,result)
        for row in rows:self.case_table.insert('','end',iid=row['case'],values=[row[k] for k in ('case','ky','ne','nxi','label','elapsed','reason')])
        notice=self.job_feedback.get(pid)
        if not notice:
            if result:notice=summary(rows)
            elif m['status']=='validated':notice=f"预检通过，{len(rows)} 个算例可提交"
            elif m['status']=='submitted':notice=f"已提交 {len(rows)} 个算例，作业号 {m.get('job_id','—')}"
            elif m['status']=='submission_unknown':notice='提交状态待核实，请检查作业状态。'
            else:notice='尚未预检'
        self.job_notice.set(notice)
        if self.busy:return
        if m['status'] in ('prepared','validated'):
            self.job_buttons['preflight'].state(['!disabled']);self.job_resource_button.state(['!disabled'])
        if m['status']=='validated':self.job_buttons['submit'].state(['!disabled'])
        if m['status'] in ('validated','submitted','submission_unknown'):
            self.job_buttons['status'].state(['!disabled'])
        if m['status']=='submitted':
            self.job_buttons['download'].state(['!disabled'])
            if hasattr(self,'job_retry_button'):self.job_retry_button.state(['!disabled'])

    def job_action(self,action):
        pid=self.job_id();m=read(project(pid)/'manifest.json');diag=self.download_diag.get()
        chosen=list(self.case_table.selection()) or None
        if action=='submit' and m['status']!='validated':raise ValueError('请先对这批输入执行预检。')
        self.job_feedback.pop(pid,None)
        def done(value):
            if action=='preflight':notice=f"预检通过，{value['checked']} 个算例可提交"
            elif action=='submit':notice=f"已提交 {value['case_count']} 个算例，作业号 {value['job_id']}"
            elif action=='status':
                notice='提交状态待核实，请查看操作日志。' if value.get('unknown_submission') else summary(case_rows(read(project(pid)/'manifest.json'),value))
            else:
                notice=f"已导入 {value['imported']} 个算例，跳过 {len(value.get('skipped',[]))} 个"
                self.refresh_results()
            self.job_feedback[pid]=notice;self.show_project();self.status.set(notice)
            if action=='download':
                sources=value.get('sources',[])
                if sources:
                    self.tabs.select(self.plot_page);self.set_sources(sources)
                else:
                    self.job_feedback[pid]='所选算例尚无可读取的结果，请检查作业状态。'
                    self.show_project();self.status.set(self.job_feedback[pid])
        def failed(error):
            self.job_feedback[pid]=error_summary(error);self.show_project();self.status.set(self.job_feedback[pid])
        from project_actions import result_sources
        task=(lambda:result_sources(pid,chosen,diag)) if action=='download' else (lambda:remote(pid,action,diag))
        self.run({'preflight':'预检输入、环境和资源','submit':'提交 Slurm 数组','status':'读取队列与停止原因','download':'载入计算结果'}[action],
                 task,done,on_error=failed)
        self.show_project()

    def retry_failed_cases(self):
        if self.busy:raise ValueError('请等待当前操作完成')
        if getattr(self,'retry_window',None) and self.retry_window.winfo_exists():
            self.retry_window.lift();return
        from project_actions import retry_selection
        from retry_ui import open_retry
        pid=self.job_id();chosen=list(self.case_table.selection()) or None
        self.run('读取失败算例',lambda:retry_selection(pid,chosen),lambda result:open_retry(self,*result),
                 on_error=lambda error:self.job_notice.set(error_summary(error)))

    def remove_projects(self):
        if self.busy:raise ValueError('请等待当前操作完成')
        ids=list(self.jobs.selection())
        if not ids:return
        count=delete_projects(ids);self.refresh_projects()
        self.status.set(f'已删除 {count} 个项目，可从回收站恢复；服务器文件和作业保留')

    def project_trash(self):
        win=tk.Toplevel(self);win.title('回收站');win.geometry('680x380');win.transient(self)
        body=ttk.Frame(win,padding=16);body.pack(fill='both',expand=True)
        table=self.table(body,['name','id','count'],[300,140,80],['项目','项目 ID','算例数'])
        for marker in (DATA/'projects').glob('*/deleted.json'):
            m=read(marker.parent/'manifest.json');table.insert('','end',iid=m['id'],values=[m['name'],m['id'],len(m['cases'])])
        def restore():
            ids=list(table.selection());count=delete_projects(ids,restore=True)
            for pid in ids:table.delete(pid)
            self.refresh_projects();self.status.set(f'已恢复 {count} 个项目')
        row=FlowRow(body);row.pack(fill='x',pady=(8,0))
        self.button(row,'恢复项目',restore,True);self.button(row,'关闭',win.destroy)

    def load_project_configuration(self):
        if self.busy:raise ValueError('请等待当前操作完成')
        spec=project_configuration(self.job_id());self.set_scan_input(spec['input'])
        self.restore_scan_definition(spec['scan']);self.scan_vars['name'].set(spec['name'])
        from scan_ui import DIAG
        self.diag.set(next(k for k,v in DIAG.items() if v==spec['diagnostics']))
        self.auxiliary=spec['auxiliary'];self.aux_label.configure(text='附属输入：'+(', '.join(self.auxiliary) or '无'))
        self.set_resource_values(spec['resources'])
        if not self.resource_section.expanded:self.resource_section.toggle()
        self.submit_mode.set('config');self.show_submit()
        self.status.set('已载入项目配置，生成扫描将创建新项目')

    def edit_project_resources(self):
        pid=self.job_id();m=read(project(pid)/'manifest.json')
        if m['status'] not in ('prepared','validated'):raise ValueError('项目已提交，不能修改资源。')
        win=tk.Toplevel(self);win.title('修改项目资源');win.transient(self)
        frame=ttk.Frame(win,padding=16);frame.pack(fill='both',expand=True)
        variables={}
        for i,(key,label) in enumerate(RESOURCE_FIELDS):
            ttk.Label(frame,text=label).grid(row=i,column=0,sticky='w',pady=5)
            variables[key]=tk.StringVar(value=str(m['resources'][key]))
            widget=MemorySetting(frame,variables[key]) if key=='memory_gb' else ttk.Entry(frame,textvariable=variables[key],width=25)
            widget.grid(row=i,column=1,sticky='ew',padx=(16,0),pady=5)
        ttk.Label(frame,text='保存后需重新预检',style='Hint.TLabel').grid(row=5,column=0,columnspan=2,sticky='w',pady=8)
        buttons=FlowRow(frame);buttons.grid(row=6,column=0,columnspan=2,sticky='ew')
        def save():
            values=validate_resources({k:v.get() for k,v in variables.items()});win.destroy()
            def done(updated):
                self.set_resource_values(updated['resources']);save_resource_preferences(updated['resources'])
                self.job_feedback[pid]='资源已更新，请重新预检';self.show_project();self.status.set(self.job_feedback[pid])
            def failed(error):
                self.job_feedback[pid]=error_summary(error);self.show_project()
            self.run('更新项目资源',lambda:update_project_resources(pid,values),done,on_error=failed)
        self.button(buttons,'保存资源',save,True);self.button(buttons,'取消',win.destroy)

    def job_log(self):
        folder=project(self.job_id());parts=[]
        for name in ('preflight_error.json','preflight.json','submit_error.json','submit.json','status_error.json','status.json','download_error.json','resources_error.json'):
            if (folder/name).exists():parts.append(name+'\n'+json.dumps(read(folder/name),ensure_ascii=False,indent=2))
        self.text_dialog('操作日志','\n\n'.join(parts) or '暂无操作记录')

    def project_details(self):
        m=read(project(self.job_id())/'manifest.json')
        text='\n'.join([m['name'],m['remote_root'],m['environment']]+[f"{k}: {', '.join(map(str,v))}" for k,v in m['axes'].items()])
        self.text_dialog('项目详情',text)

    def open_project_directory(self):
        from desktop import open_file
        open_file(project(self.job_id()))

    def show_project_script(self):
        self.text_dialog('submit.sbatch',(project(self.job_id())/'submit.sbatch').read_text(encoding='utf-8'))
