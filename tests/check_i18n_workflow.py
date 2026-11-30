"""Exercise language switching in the actual desktop without submitting jobs."""
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]


def main():
    with tempfile.TemporaryDirectory(prefix='cgyro-language-') as folder, \
            patch.dict(os.environ, {'CGYRO_WORKBENCH_HOME': folder}):
        from desktop import Workbench
        from audit_desktop import descendants, settle
        from tkinter import ttk
        app = Workbench()
        errors = []
        app.report_callback_exception = lambda *exc: errors.append(''.join(traceback.format_exception(*exc)))
        try:
            original = app.scan_definition()
            raw = app.input_text.get('1.0', 'end')
            parameters = {key: value.get() for key, value in app.params.items()}
            for language in ('en', 'zh', 'en'):
                assert app.i18n.set_language(language)
                settle(app)
                assert app.scan_definition() == original
                assert app.input_text.get('1.0', 'end') == raw
                assert {key: value.get() for key, value in app.params.items()} == parameters
            # English descriptions are searchable and apply to the canonical key.
            app.parameter_browser()
            settle(app)
            dialog = app.scan_parameter_window
            entries = [w for w in descendants(dialog) if isinstance(w, ttk.Entry) and not isinstance(w, ttk.Combobox)]
            entries[0].insert(0, 'frequency convergence')
            settle(app)
            tree = next(w for w in descendants(dialog) if isinstance(w, ttk.Treeview))
            assert tree.get_children() == ('FREQ_TOL',), tree.get_children()
            tree.selection_set('FREQ_TOL')
            settle(app)
            entries[-1].delete(0, 'end'); entries[-1].insert(0, '0.002')
            apply = next(w for w in descendants(dialog) if isinstance(w, ttk.Button) and w.cget('text') == app.i18n.tr('设为固定值'))
            with patch('desktop.messagebox.showerror', side_effect=lambda *args, **kw: errors.append(str(args))):
                apply.invoke(); settle(app)
            assert app.fixed_parameters == {'FREQ_TOL': .002}, (app.fixed_parameters, errors)
            dialog.destroy()
            app.restore_scan_definition(original)
            assert app.scan_definition() == original
            assert not errors, errors
        finally:
            app.close()
        # A new application instance reads the durable UI preference.
        restarted = Workbench()
        try:
            assert restarted.i18n.language == 'en'
            assert restarted.navigation_buttons[0].cget('text') == restarted.i18n.tr('01  提交')
            assert not any(value.get() for value in restarted.plot_choices.values())
        finally:
            restarted.close()
        print(json.dumps(dict(language_roundtrip=True, parameters_unchanged=True,
                              english_parameter_search=True, fixed_parameter_apply=True,
                              preference_restart=True, errors=errors)))


if __name__ == '__main__':
    main()
