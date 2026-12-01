"""Exercise queue-to-plot, editable retries, both species and PDF zoom in real Tk."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        os.environ['CGYRO_WORKBENCH_HOME']=str(Path(temporary)/'workspace')
        import core
        from desktop import Workbench
        from audit_desktop import settle,snapshot,descendants
        from resource_ui import MemorySetting
        import test_h_and_updates as fixtures
        from project_actions import create_retry
        fixture=fixtures.HReaderTests();fixture.setUp()
        app=None
        try:
            connection=dict(core.connection(),mode='local',remote_base=str(Path(temporary)/'server'))
            with patch.object(core,'connection',return_value=connection):
                manifest=core.plan(dict(input=core.BASELINE.read_text(encoding='utf-8'),axes={'KY':[.2,.3,.4]},diagnostics='velocity'))
            pid=manifest['id'];manifest.update(status='submitted',job_id='123')
            core.dump(core.project(pid)/'manifest.json',manifest)
            run=Path(manifest['remote_root'])/'runs/123/case_0000'
            shutil.copytree(fixture.p,run)
            state=dict(receipt=dict(job_id='123'),scheduler='123_0|COMPLETED|0:0|00:10:00\n123_1|OUT_OF_MEMORY|0:125|00:00:20\n123_2|FAILED|1:0|00:00:21',
                       cases=[dict(case=c['id'],run=str(run.parent/c['id'])) for c in manifest['cases']])
            core.dump(core.project(pid)/'status.json',state)
            original={str(p):core.sha(p) for p in core.project(pid).rglob('*') if p.is_file()}
            errors=[]
            app=Workbench();app.geometry('1280x900+10+10');app.i18n.set_language('zh')
            app.report_callback_exception=lambda *exc:errors.append(str(exc))
            with patch('desktop.messagebox.showerror',side_effect=lambda *a,**k:errors.append(str(a))),patch.object(core,'remote',return_value=state):
                settle(app)
                memory=next(w for w in descendants(app.scan_tab) if isinstance(w,MemorySetting))
                assert memory.mode.get()=='服务器默认'
                assert app.options()  # Memory selection does not change plotting options.
                app.resource_section.toggle();settle(app)
                scroll=app.resource_section.master
                while not hasattr(scroll,'canvas'):scroll=scroll.master
                scroll.canvas.yview_moveto(1);settle(app)
                snapshot(app,args.output/'memory-default-zh.png')
                memory.mode.set('手动设置');memory.amount.set('28');settle(app)
                assert app.resource_vars['memory_gb'].get()=='28'
                memory.mode.set('服务器默认');settle(app)
                assert app.resource_vars['memory_gb'].get()=='default'
                app.i18n.set_language('en');settle(app)
                snapshot(app,args.output/'memory-default-en.png')
                app.i18n.set_language('zh');app.show_submit_queue();app.jobs.selection_set(pid);app.show_project();settle(app)
                app.case_table.selection_set('case_0000');app.job_action('download');settle(app,60)
                assert app.tabs.select()==str(app.plot_page),errors
                assert app.sources==[str(run)] and not (core.project(pid)/'downloads').exists()
                assert not any(v.get() for v in app.plot_choices.values())
                app.plot_choices['h_amplitude'].set(True);app.params['pixels'].set('64')
                app.draw_selected();settle(app,120)
                preview=app.plot_preview
                assert preview.doc is not None and len(preview.doc)==1,errors
                assert ['离子' in preview.doc.get_toc()[0][1],'电子' in preview.doc.get_toc()[0][1]]==[True,True]
                pdf=Path(preview.path);before=hashlib.sha256(pdf.read_bytes()).hexdigest()
                preview.doc[0].get_pixmap(dpi=100).save(str(args.output/'h-ion-electron.png'))
                snapshot(app,args.output/'plot-fit-zh.png')
                fitted=preview.render_scale
                preview.zoom(2);settle(app)
                assert preview.render_scale>fitted
                region=list(map(float,preview.canvas.cget('scrollregion').split()))
                assert region[2]>preview.canvas.winfo_width() or region[3]>preview.canvas.winfo_height()
                preview.canvas.yview_moveto(.25);assert preview.canvas.yview()[0]>0
                snapshot(app,args.output/'plot-zoom-zh.png')
                preview.enlarge();settle(app)
                assert preview.window.preview.page==preview.page
                preview.window.preview.turn(1);settle(app)
                assert preview.window.preview.page==0 and preview.page==0
                preview.window.destroy();preview.fit();settle(app)
                assert preview.scale is None
                assert hashlib.sha256(pdf.read_bytes()).hexdigest()==before
                app.i18n.set_language('en');app.geometry('1120x760+10+10');settle(app)
                snapshot(app,args.output/'plot-en.png')
                app.i18n.set_language('zh');app.geometry('1280x900+10+10')
                app.show_submit_queue();app.jobs.selection_set(pid);app.show_project();settle(app)
                app.case_table.selection_set(('case_0001','case_0002'));app.retry_failed_cases();settle(app)
                win=app.retry_window;fields=win.retry_fields
                assert list(fields['inputs'])==['case_0001','case_0002']
                fields['resources']['threads'].set('32');fields['resources']['memory_gb'].set('96')
                editor=fields['editor'];edited=core.replace_input(editor.get('1.0','end-1c'),{'MAX_TIME':900})
                editor.delete('1.0','end');editor.insert('1.0',edited)
                for lang in ('zh','en'):
                    app.i18n.set_language(lang);settle(app)
                    snapshot(win,args.output/('retry-'+lang+'.png'))
                    assert editor.get('1.0','end-1c')==edited
                fields['generate']();settle(app,60)
                assert not win.winfo_exists(),errors
                child=core.read(core.project(app.jobs.selection()[0])/'manifest.json')
                assert child['parent_project']==pid and child['status']=='prepared' and 'job_id' not in child
                assert [c['id'] for c in child['cases']]==['case_0001','case_0002']
                assert child['resources']['threads']==32 and child['resources']['memory_gb']==96
                assert child['cases'][0]['config']['MAX_TIME']==900
                assert child['cases'][1]['config']['MAX_TIME']==manifest['cases'][2]['config']['MAX_TIME']
                assert original=={str(p):core.sha(p) for p in core.project(pid).rglob('*') if p.is_file()}
                assert not errors,errors
                (args.output/'result.json').write_text(json.dumps(dict(queue_link=True,selected_retry=True,
                    original_unchanged=True,both_species=True,zoom=True,detached_preview=True,bilingual=True,
                    server_default_memory=True,job_submitted=False),indent=2))
        finally:
            if app is not None:app.close()
            fixture.tearDown()


if __name__=='__main__':main()
