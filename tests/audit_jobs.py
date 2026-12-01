"""Exercise real Tk job controls with isolated data and mocked scheduler calls."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
from unittest.mock import patch

def main():
    args=argparse.ArgumentParser();args.add_argument('--output',required=True);args=args.parse_args()
    out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='job-ui-') as folder:
        os.environ['CGYRO_WORKBENCH_HOME']=folder
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        from tk_runtime import prepare_tk_runtime
        prepare_tk_runtime()
        import core,job_ui
        from desktop import Workbench
        from tkinter import ttk
        from audit_desktop import settle,snapshot,descendants
        definition=dict(ky=dict(mode='list',values='.2,.3,.4'),axes=[dict(name='N_ENERGY',mode='list',values='8,11,12,24',
                            linked=[dict(name='N_XI',mode='list',values='16,26,36,48')])],fixed={})
        projects=[]
        for i,memory in enumerate((24,80,28)):
            m=core.plan(dict(name='JET_grid_'+str(i+1),input=core.BASELINE.read_text(),scan=definition,
                            resources=dict(partition='tyhcnormal',threads=8,memory_gb=memory,parallel=40),diagnostics='velocity'))
            projects.append(m)
        app=Workbench();errors=[]
        app.report_callback_exception=lambda *error:errors.append(''.join(traceback.format_exception(*error)))
        try:
            app.geometry('1280x900+20+20');app.show_submit_queue();app.jobs.selection_set(projects[0]['id']);app.show_project();settle(app)
            raw=app.input_text.get('1.0','end');plot_params={k:v.get() for k,v in app.params.items()}
            def response(pid,action,diag):
                f=core.project(pid);m=core.read(f/'manifest.json')
                if action=='preflight':m['status']='validated';value=dict(passed=True,checked=12)
                elif action=='submit':m.update(status='submitted',job_id='12345');value=dict(job_id='12345',case_count=12)
                else:
                    value=dict(receipt={'job_id':'12345'},scheduler='\n'.join(f'12345_{i}|'+('COMPLETED' if i<2 else 'RUNNING')+'|0:0|00:02:34' for i in range(12)),
                               cases=[dict(case='case_0000',exit='EXIT: (CGYRO) Linear converged'),dict(case='case_0001',exit='EXIT: (CGYRO) Linear terminated at max time')])
                core.dump(f/'manifest.json',m);core.dump(f/(action+'.json'),value);return value
            with patch.object(job_ui,'remote',side_effect=response),patch.object(app,'text_dialog') as raw_dialog:
                for action in ('preflight','submit','status'):
                    app.job_action(action);settle(app)
                assert not raw_dialog.called,'Routine job feedback opened a raw dialog'
            assert len(app.case_table.get_children())==12
            assert app.case_table.item('case_0000','values')[4]=='已完成'
            assert app.case_table.item('case_0002','values')[4]=='运行中'
            for lang,size in [('zh','1280x900'),('en','1120x760')]:
                app.i18n.set_language(lang);app.geometry(size+'+20+20');settle(app)
                if os.name=='posix':snapshot(app,out/('queue-'+lang+'.png'))
                assert app.case_table.winfo_height()>150
                assert app.job_buttons['status'].winfo_rooty()+app.job_buttons['status'].winfo_height()<app.winfo_rooty()+app.winfo_height()
                assert app.input_text.get('1.0','end')==raw
                assert {k:v.get() for k,v in app.params.items()}==plot_params
                displayed=app.case_table.tk.call(app.case_table._w,'item','case_0000','-values')
                assert displayed[4]==('Completed' if lang=='en' else '已完成'),displayed
                assert app.case_table.item('case_0000','values')[4]=='已完成'
                displayed=app.jobs.tk.call(app.jobs._w,'item',projects[0]['id'],'-values')
                if lang=='en':assert '并发' not in displayed[-1] and '完成' not in displayed[3],displayed
            app.i18n.set_language('zh');app.geometry('1280x900+20+20')
            # A selected project is removed from the list but its files and receipt remain.
            pid=projects[0]['id'];app.remove_projects();settle(app)
            assert not app.jobs.exists(pid) and (core.project(pid)/'submit.json').exists()
            app.project_trash();settle(app)
            win=next(w for w in app.winfo_children() if w.winfo_class()=='Toplevel')
            table=next(w for w in descendants(win) if isinstance(w,ttk.Treeview));table.selection_set(pid)
            next(w for w in descendants(win) if isinstance(w,ttk.Button) and w.cget('text')=='恢复项目').invoke();settle(app)
            win.destroy();assert app.jobs.exists(pid)
            # Edit resources on a pending fixture; no cluster operations are used here.
            pid=projects[1]['id'];app.jobs.selection_set(pid);app.show_project();app.edit_project_resources();settle(app)
            win=next(w for w in app.winfo_children() if w.winfo_class()=='Toplevel')
            entries=[w for w in descendants(win) if isinstance(w,ttk.Entry)]
            app.setvar(str(entries[2].cget('textvariable')),'24')
            def edit_resources(pid,values):
                m=core.read(core.project(pid)/'manifest.json');m.update(resources=values,status='prepared')
                core.dump(core.project(pid)/'manifest.json',m);return m
            with patch.object(job_ui,'update_project_resources',side_effect=edit_resources):
                next(w for w in descendants(win) if isinstance(w,ttk.Button) and w.cget('text')=='保存资源').invoke();settle(app)
            assert app.resource_vars['memory_gb'].get()=='24'
            assert core.read(core.project(pid)/'manifest.json')['resources']['memory_gb']==24
            assert not app.job_buttons['submit'].instate(['!disabled'])
            app.load_project_configuration();settle(app)
            assert app.resource_vars['memory_gb'].get()=='24'
            assert len(app.resolve_scan()['points'])==12
            from ui_layout import ScrollFrame
            scroll=app.resource_section.master
            while not isinstance(scroll,ScrollFrame):scroll=scroll.master
            scroll.canvas.yview_moveto(1);settle(app)
            if os.name=='posix':snapshot(app,out/'resources-zh.png')
            app.show_submit_queue();app.jobs.selection_set(pid);app.show_project()
            with patch.object(job_ui,'remote',side_effect=RuntimeError('allocation failure: DefMemPerCPU')),patch.object(app,'text_dialog') as raw_dialog:
                app.job_action('preflight');settle(app)
                assert '每核限额' in app.job_notice.get() and not raw_dialog.called
            assert not errors,errors
            app.close()
            app=Workbench();app.withdraw();settle(app)
            assert app.resource_vars['memory_gb'].get()=='24'
            assert app.resource_vars['threads'].get()=='8'
            print(json.dumps(dict(gui=True,case_rows=12,readable_feedback=True,trash_restore=True,
                                  resource_sync=True,restart_memory_gb=24,languages=['zh','en'],callback_errors=errors)),flush=True)
        finally:app.close()

if __name__=='__main__':main()
