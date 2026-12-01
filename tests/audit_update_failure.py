"""Real Tk update-error audit using isolated data and a simulated DNS failure."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
from unittest.mock import patch


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    output=Path(args.output).resolve();output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='update-ui-') as folder:
        os.environ['CGYRO_WORKBENCH_HOME']=folder
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        from tk_runtime import prepare_tk_runtime
        prepare_tk_runtime()
        from desktop import Workbench
        from tkinter import messagebox,ttk
        from audit_desktop import settle,snapshot,descendants
        import updates
        app=Workbench();errors=[];messages={}
        app.report_callback_exception=lambda *error:errors.append(''.join(traceback.format_exception(*error)))
        try:
            app.geometry('1280x900+20+20');app.open_settings();settle(app)
            tabs=next(w for w in descendants(app.settings_window) if isinstance(w,ttk.Notebook))
            tabs.select(1)
            source=app.input_text.get('1.0','end')
            parameters={k:v.get() for k,v in app.params.items()}
            for language in ('zh','en'):
                app.i18n.set_language(language)
                with patch.object(updates,'check',side_effect=updates.UpdateError('dns','api.github.com','manifest')), \
                        patch.object(messagebox,'showerror') as modal:
                    app.check_update();settle(app)
                assert not modal.called,'DNS error must stay inline'
                assert not app.busy and app.release_candidate is None
                needle='无法解析' if language=='zh' else 'resolve'
                displayed=[]
                for widget in descendants(app.settings_window):
                    if isinstance(widget,ttk.Label):
                        variable=widget.tk.call(widget._w,'cget','-textvariable')
                        if variable:displayed.append(str(widget.getvar(variable)))
                messages[language]=next((text for text in displayed if needle in text),'')
                assert messages[language],displayed
                assert 'Traceback' not in messages[language]
                snapshot(app.settings_window,output/('update-dns-'+language+'.png'))
            assert source==app.input_text.get('1.0','end')
            assert parameters=={k:v.get() for k,v in app.params.items()}
            assert not errors,errors
            print(json.dumps(dict(inline_dns=True,languages=messages,callback_errors=errors,
                                  input_and_plot_parameters_unchanged=True),ensure_ascii=False),flush=True)
        finally:
            app.close()


if __name__=='__main__':main()
