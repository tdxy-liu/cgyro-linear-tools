"""Exercise the three-page GUI and real exports on a real X11 desktop."""
import argparse,json,sys,time,traceback
from pathlib import Path
from unittest.mock import patch
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from desktop import Workbench
from audit_desktop import snapshot,settle,descendants
from tkinter import ttk,font
from ui_layout import ScrollFrame
from core import DATA


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--fixture',type=Path,required=True);parser.add_argument('--screenshots',action='store_true')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    app=Workbench();errors=[];issues=[]
    # This fixture locates Chinese UI labels; persistence is tested separately.
    app.i18n.set_language('zh')
    app.report_callback_exception=lambda *exc:errors.append(''.join(traceback.format_exception(*exc)))
    report={}
    try:
        with patch('desktop.messagebox.showerror',side_effect=lambda t,m,**kw:errors.append(t+': '+m)):
            settle(app);report['tabs']=[app.tabs.tab(t,'text') for t in app.tabs.tabs()]
            assert report['tabs']==['01  提交','02  绘图','03  导出']
            for i,button in enumerate(app.navigation_buttons):
                button.invoke();settle(app)
                assert app.tabs.index(app.tabs.select())==i
                assert app.nametowidget(app.tabs.select()).winfo_ismapped()
            app.tabs.select(app.submit_page);settle(app)
            assert app.navigation.get()==0
            report['navigation']=True
            assert not any(v.get() for v in app.plot_choices.values()),'Plot choices must start empty'
            if args.screenshots:
                app.tabs.select(app.plot_page);settle(app);snapshot(app,args.output/'empty-plot-selection.png');app.tabs.select(app.submit_page)
            ft=font.Font(root=app,family=app.family,size=10)
            assert 0<ft.measure('中')<ft.measure(r'\u4e2d')/2
            report['cjk']=app.family;report['scale']=app.ui_scale
            app.source.set(str(args.fixture));app.read_source();settle(app,60)
            assert app.sources and not errors
            assert not any(v.get() for v in app.plot_choices.values()),'Reading data must not select diagnostics'
            app.params['pixels'].set('128')
            for k,v in app.plot_choices.items():v.set(k in ('h_phase','h_amplitude','h_real','h_imag'))
            app.draw_selected();settle(app,120)
            assert app.plot_preview.doc and len(app.plot_preview.doc)>0,errors
            assert app.export_list.selection()
            app.export_dir.set(str(args.output));app.export_name.set('workflow-export')
            for v in app.export_formats.values():v.set(True)
            app.export_dpi.set('100')
            with patch('workflow_ui.messagebox.showinfo'):app.export_selected();settle(app,120)
            out=args.output/'workflow-export'
            assert (out/'workflow-export.pdf').exists() and list(out.glob('*.svg')) and list(out.glob('*.png'))
            assert list((out/'data').glob('*.npz'))
            saved=app.workspace_record();app.restore_workspace(saved);settle(app)
            report['exports']=True
            # Submission generation only, no remote submission or upload.
            app.scan_vars['name'].set('GUI_audit')
            app.restore_scan_definition(dict(ky=dict(mode='original'),axes=[dict(name='N_ENERGY',mode='list',values='8,12'),dict(name='N_XI',mode='list',values='16,36')]))
            app.make_plan();settle(app,60)
            assert app.submit_mode.get()=='jobs' and app.jobs.selection(),errors
            manifest=json.loads((DATA/'projects'/app.jobs.selection()[0]/'manifest.json').read_text(encoding='utf-8'))
            assert len(manifest['cases'])==4
            report['independent_axes']=True;app.submit_mode.set('config');app.show_submit()
            app.parameter_browser();settle(app)
            dialog=app.scan_parameter_window
            tree=next(w for w in descendants(dialog) if isinstance(w,ttk.Treeview))
            tree.selection_set('FREQ_TOL');settle(app)
            entries=[w for w in descendants(dialog) if isinstance(w,ttk.Entry)]
            entries[-1].delete(0,'end');entries[-1].insert(0,'0.002')
            next(w for w in descendants(dialog) if isinstance(w,ttk.Button) and w.cget('text')=='设为固定值').invoke();settle(app)
            assert app.fixed_parameters['FREQ_TOL']==.002
            if args.screenshots:snapshot(dialog,args.output/'fixed-parameters.png')
            dialog.destroy();app.preview_scan();settle(app)
            if args.screenshots:snapshot(app.scan_preview_window,args.output/'scan-preview.png')
            app.scan_preview_window.destroy()
            report['parameter_browser']=True
            report['sizes']=[]
            for size in ['1280x900','1120x760','1920x1080']:
                app.geometry(size+'+20+20');settle(app);report['sizes'].append(size)
                for i,tab in enumerate(app.tabs.tabs()):
                    app.tabs.select(tab);settle(app)
                    page=app.nametowidget(tab)
                    if args.screenshots:snapshot(app,args.output/f'{size}-{i+1}.png')
                    if page is app.export_page:
                        assert app.export_button.winfo_ismapped()
                        assert app.export_button.winfo_rooty()+app.export_button.winfo_height()<app.winfo_rooty()+app.winfo_height()
                        for view in [w for w in descendants(page) if isinstance(w,ScrollFrame)]:
                            view.canvas.yview_moveto(1);settle(app)
                            assert view.canvas.yview()[1]>.999
                            if args.screenshots:snapshot(app,args.output/f'{size}-export-settings.png')
                            view.canvas.yview_moveto(0)
                    for w in descendants(page):
                        if not isinstance(w,(ttk.Button,ttk.Entry,ttk.Combobox,ttk.Checkbutton)) or not w.winfo_ismapped():continue
                        p=w;scroll=False
                        while p is not app:
                            if isinstance(p,ScrollFrame):scroll=True;break
                            p=p.master
                        if scroll:continue
                        x=w.winfo_rootx()-app.winfo_rootx();y=w.winfo_rooty()-app.winfo_rooty()
                        if min(w.winfo_width(),w.winfo_height())<5 or x<0 or y<0 or x+w.winfo_width()>app.winfo_width()+2 or y+w.winfo_height()>app.winfo_height()+2:
                            issues.append([size,i,str(w),x,y,w.winfo_width(),w.winfo_height()])
            app.open_settings();settle(app);app.settings_window.destroy()
            app.open_parameters();settle(app);app.parameter_window.destroy()
            app.open_library();settle(app);app.library_window.destroy()
        report.update(errors=errors,layout_issues=issues)
        (args.output/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False))
        assert not errors,errors
        assert not issues,issues
    finally:app.close()


if __name__=='__main__':main()
