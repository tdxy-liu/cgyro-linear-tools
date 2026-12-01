"""Edit resources and individual input files before creating a retry project."""
import tkinter as tk
from tkinter import ttk
from core import project
from job_ui import RESOURCE_FIELDS
from project_actions import create_retry
from ui_layout import FlowRow
from resource_ui import MemorySetting


def open_retry(app, manifest, cases):
    win=tk.Toplevel(app);win.title('修改后重算');win.geometry('1020x760');win.minsize(760,580);win.transient(app)
    body=ttk.Frame(win,padding=16);body.pack(fill='both',expand=True)
    ttk.Label(body,text='失败算例',style='Section.TLabel').pack(anchor='w',pady=(0,8))
    inputs={case['id']:(project(manifest['id'])/case['id']/'input.cgyro').read_text(encoding='utf-8') for case in cases}
    panes=ttk.Panedwindow(body,orient='horizontal');panes.pack(fill='both',expand=True)
    left=ttk.Frame(panes);right=ttk.Frame(panes);panes.add(left,weight=0);panes.add(right,weight=1)
    table=app.table(left,['case','ky','grid'],[110,70,90],['算例','KY','速度网格']);table.configure(height=4,selectmode='browse')
    for case in cases:
        cfg=case['config'];table.insert('','end',iid=case['id'],values=[case['id'],cfg['KY'],f"{cfg['N_ENERGY']} × {cfg['N_XI']}"])
    resources=ttk.Frame(left);resources.pack(fill='x',pady=(12,0));variables={}
    ttk.Label(resources,text='Slurm 资源',style='Section.TLabel').grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,8))
    for i,(key,label) in enumerate(RESOURCE_FIELDS,1):
        ttk.Label(resources,text=label).grid(row=i,column=0,sticky='w',pady=4)
        variables[key]=tk.StringVar(value=str(manifest['resources'][key]))
        widget=MemorySetting(resources,variables[key]) if key=='memory_gb' else ttk.Entry(resources,textvariable=variables[key],width=15)
        widget.grid(row=i,column=1,padx=(12,0),pady=4,sticky='ew')
    resources.columnconfigure(1,weight=1)
    heading=tk.StringVar();ttk.Label(right,textvariable=heading).pack(anchor='w',pady=(0,8))
    area=ttk.Frame(right);area.pack(fill='both',expand=True)
    palette=app._cgyro_theme['palette']
    editor=tk.Text(area,wrap='none',undo=True,font=('DejaVu Sans Mono',-14),relief='flat',borderwidth=0,
                   background=palette['surface'],foreground=palette['fg'],insertbackground=palette['fg'])
    vertical=ttk.Scrollbar(area,command=editor.yview);horizontal=ttk.Scrollbar(area,orient='horizontal',command=editor.xview)
    editor.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
    editor.grid(row=0,column=0,sticky='nsew');vertical.grid(row=0,column=1,sticky='ns');horizontal.grid(row=1,column=0,sticky='ew')
    area.rowconfigure(0,weight=1);area.columnconfigure(0,weight=1)
    current=[None]
    def save_current():
        if current[0]:inputs[current[0]]=editor.get('1.0','end-1c')
    def select(_=None):
        if not table.selection():return
        save_current();current[0]=table.selection()[0]
        heading.set(current[0]+' / input.cgyro');editor.delete('1.0','end');editor.insert('1.0',inputs[current[0]]);editor.edit_reset()
    table.bind('<<TreeviewSelect>>',select)
    table.selection_set(cases[0]['id']);select()
    notice=tk.StringVar(value='');ttk.Label(body,textvariable=notice,wraplength=940).pack(anchor='w',pady=(10,0))
    actions=FlowRow(body);actions.pack(fill='x',pady=(10,0))
    def generate():
        if app.busy:raise ValueError('请等待当前操作完成')
        save_current();snapshot=dict(inputs);values={key:var.get() for key,var in variables.items()}
        def done(child):
            win.destroy();app.show_submit_queue();app.jobs.selection_set(child['id']);app.jobs.see(child['id']);app.show_project()
            app.status.set('重算项目已生成，请预检后提交。')
        def failed(error):
            notice.set(str(error));button.state(['!disabled']);cancel.state(['!disabled'])
        button.state(['disabled']);cancel.state(['disabled'])
        app.run('生成重算项目',lambda:create_retry(manifest['id'],snapshot,values),done,on_error=failed)
    button=app.button(actions,'生成重算项目',generate,True);cancel=app.button(actions,'取消',win.destroy)
    win.protocol('WM_DELETE_WINDOW',lambda:None if app.busy else win.destroy())
    # Exposed for the native UI regression audit.
    win.retry_fields=dict(inputs=inputs,editor=editor,table=table,resources=variables,generate=generate,notice=notice)
    app.retry_window=win;app.i18n.refresh(win)
