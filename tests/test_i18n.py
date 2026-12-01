"""Localization regressions. Run on a real Tk display (or xvfb-run)."""
import ast
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from tk_runtime import prepare_tk_runtime
prepare_tk_runtime()
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import i18n


class CatalogTests(unittest.TestCase):
    def test_templates_preserve_paths_parameters_numbers_and_existing_english(self):
        path = 'D:/计算/设置/KY=0.3/输入.npz'
        self.assertEqual(i18n.translate('工作目录：' + path), 'Data folder: ' + path)
        self.assertEqual(i18n.translate(path), path)
        self.assertEqual(i18n.translate('已选 0 页'), '0 pages selected')
        self.assertEqual(i18n.translate('显示 12 个算例  /  已选 3 个'), 'Showing 12 cases / 3 selected')
        self.assertEqual(i18n.translate('波数（输入值 0.3）'), 'Wavenumber (input: 0.3)')
        self.assertEqual(i18n.translate('绘制完成 / 4 页已加入导出列表 / 2 项未绘制'),
                         'Plot complete / 4 pages added to export / 2 plots skipped')
        self.assertEqual(i18n.translate('下载 1.2 / 20.0 MiB'), 'Downloading 1.2 / 20.0 MiB')
        self.assertEqual(i18n.translate('检查在线更新 / 完成'), 'Check online updates / complete')
        for value in ('KY', 'N_ENERGY', 'H / φ', 'symlog', '1e-4', 'Already English', 'v0.4.3'):
            self.assertEqual(i18n.translate(value), value)
        self.assertEqual(i18n.translate('设置', 'zh'), '设置')

    def test_parameter_labels_and_enum_keys_are_covered(self):
        import scan_parameters as sp
        from scan_ui import DIAG
        from desktop import MODES
        for value in list(sp.GROUPS) + list(sp.MODES) + list(sp.KY_MODES) + list(DIAG) + list(MODES):
            self.assertFalse(re.search('[\u4e00-\u9fff]', i18n.translate(value)), value)
        for spec in sp.REFERENCE['fields'].values():
            self.assertFalse(re.search('[\u4e00-\u9fff]', i18n.translate(spec['label'])), spec['label'])
            help_text = spec.get('help', [])
            for line in help_text[:1] + help_text[-1:]:
                self.assertFalse(re.search('[\u4e00-\u9fff]', i18n.translate(line)), line)

    def test_literal_ui_labels_and_errors_are_covered(self):
        for name in ('resource_ui.py', 'pdf_preview.py', 'retry_ui.py', 'project_actions.py', 'desktop.py', 'job_ui.py', 'workflow_ui.py', 'scan_ui.py', 'scan_parameters.py', 'updates.py', 'core.py', 'linear_workflow.py'):
            tree = ast.parse((APP / name).read_text(encoding='utf-8-sig'))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call): continue
                values = [kw.value for kw in node.keywords if kw.arg in ('text', 'label', 'title')]
                if isinstance(node.func, ast.Name) and node.func.id in ('ValueError','RuntimeError'):
                    values += node.args
                for value in values:
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        self.assertFalse(re.search('[\u4e00-\u9fff]', i18n.translate(value.value)), (name, value.value))


class TkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest('A Tk display is required: ' + str(error))
        self.root.withdraw()
        self.addCleanup(lambda: (self.root.update_idletasks(), self.root.destroy()))
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(args)
        self.manager = i18n.install(self.root, self.temp.name)

    def tearDown(self):
        if hasattr(self, 'errors'): self.assertEqual(self.errors, [])

    def display(self, widget):
        return str(self.root.globalgetvar(str(widget.cget('textvariable'))))

    def test_enum_selection_runs_existing_callbacks_with_canonical_values(self):
        import scan_parameters as sp
        from scan_ui import DIAG
        from desktop import MODES
        for choices in (sp.MODES, sp.KY_MODES, sp.GROUPS, DIAG, MODES):
            variable = tk.StringVar(self.root, value=next(iter(choices)))
            writes, callbacks = [], []
            variable.trace_add('write', lambda *_, v=variable: writes.append(v.get()))
            combo = ttk.Combobox(self.root, textvariable=variable, values=list(choices), state='readonly')
            combo.pack()
            combo.bind('<<ComboboxSelected>>', lambda _, v=variable, mapping=choices: callbacks.append(mapping[v.get()]))
            self.root.update()
            original = variable.get()
            for language in ('en','zh','en'):
                self.manager.set_language(language)
                self.assertEqual(variable.get(), original)
            self.assertEqual(writes, [])
            for index, value in enumerate(choices):
                combo.current(index)
                combo.event_generate('<<ComboboxSelected>>')
                self.root.update()
                self.assertEqual(variable.get(), value)
                self.assertEqual(combo.get(), value)
                self.assertEqual(self.display(combo), i18n.translate(value))
                self.assertEqual(callbacks[-1], choices[value])
            variable.set(original)
            self.assertEqual(self.display(combo), i18n.translate(original))
            combo.destroy()

    def test_label_proxy_late_dialogs_tooltips_and_dynamic_status(self):
        self.manager.set_language('en')
        top = tk.Toplevel(self.root); top.title('绘图参数')
        status = tk.StringVar(self.root, value='就绪')
        label = ttk.Label(top, textvariable=status)
        button = ttk.Button(top, text='完成')
        self.assertEqual(top.title(), 'Plot options')
        self.assertEqual(button.cget('text'), 'Done')
        self.assertEqual(status.get(), '就绪')
        self.assertEqual(self.display(label), 'Ready')
        status.set('已选 12 页')
        self.assertEqual(self.display(label), '12 pages selected')
        button.configure(text='关闭')
        self.assertEqual(button.cget('text'), 'Close')
        from ui_layout import Tooltip
        tip = Tooltip(button, lambda: '请先读取算例。')
        tip.show()
        tip_label = tip.window.winfo_children()[0]
        self.assertEqual(tip_label.cget('text'), 'Load a case first.')
        self.manager.set_language('zh')
        self.assertEqual(self.display(label), '已选 12 页')
        self.assertEqual(tip_label.cget('text'), '请先读取算例。')
        tip.hide(); top.destroy()
        status.set('就绪')  # Destroying a label must not delete its model variable.
        self.assertEqual(status.get(), '就绪')

    def test_late_combo_values_create_proxy_before_english_selection(self):
        variable = tk.StringVar(self.root, value='沿用输入')
        combo = ttk.Combobox(self.root, textvariable=variable, values=(), state='readonly')
        self.manager.set_language('en')
        combo.configure(values=('沿用输入','列表 / 表达式'))
        combo.current(1)
        self.assertEqual(variable.get(), '列表 / 表达式')
        self.assertEqual(combo.get(), '列表 / 表达式')
        self.assertEqual(self.display(combo), 'List / expression')
        combo.configure(values=('沿用输入','原值倍数'))
        combo.current(1)
        self.assertEqual(variable.get(), '原值倍数')
        self.manager.set_language('zh')
        self.assertEqual(variable.get(), '原值倍数')

    def test_tree_numeric_columns_and_short_rows(self):
        tree = ttk.Treeview(self.root, columns=('name','label','original','override'))
        tree.insert('', 'end', iid='row', values=('KY',))
        self.assertEqual(tree.set('row', 0), 'KY')
        self.assertEqual(tree.set('row', '0'), 'KY')
        self.assertEqual(tree.set('row', 'override'), '')
        self.assertEqual(tree.set('row')['original'], '')
        tree.set('row', 3, '沿用输入')
        self.manager.set_language('en')
        self.assertEqual(tree.set('row', '3'), '沿用输入')
        tree.configure(displaycolumns=('override','name','original','label'))
        self.assertEqual(tree.set('row', '#1'), '沿用输入')
        with self.assertRaises(tk.TclError): tree.set('row', 9)

    def test_raw_inputs_and_source_summary_are_separate_from_display(self):
        self.root.params = {key: tk.StringVar(self.root, value=value) for key,value in
                            {'axis':'KY','signed_scale':'symlog','theta':'0','path':'D:/设置/数据'}.items()}
        for variable in self.root.params.values(): ttk.Entry(self.root, textvariable=variable)
        raw = tk.Text(self.root); raw.insert('1.0', '# 设置\nKY=0.3\n')
        self.root.source = tk.StringVar(self.root, value='已选择 2 个算例（点击算例库调整）')
        entry = ttk.Entry(self.root, textvariable=self.root.source)
        snapshot = {k:v.get() for k,v in self.root.params.items()}
        source = self.root.source.get(); content = raw.get('1.0','end')
        for language in ('en','zh','en'):
            self.manager.set_language(language)
            self.assertEqual({k:v.get() for k,v in self.root.params.items()}, snapshot)
            self.assertEqual(self.root.source.get(), source)
            self.assertEqual(raw.get('1.0','end'), content)
        self.assertEqual(self.display(entry), '2 cases selected (edit in Case library)')
        for path in ('D:/输入/设置.npz','设置'):
            self.root.source.set(path)
            self.assertEqual(self.display(entry), path)

    def test_tree_values_getters_selection_and_cells_remain_canonical(self):
        tree = ttk.Treeview(self.root, columns=('name','label','original','override'))
        tree.heading('label', text='含义')
        tree.insert('', 'end', iid='FREQ_TOL', values=('FREQ_TOL','频率收敛容限','0.001','沿用输入'))
        tree.selection_set('FREQ_TOL')
        self.manager.set_language('en')
        self.assertEqual(tree.heading('label','text'), 'Description')
        self.assertEqual(tree.set('FREQ_TOL','override'), '沿用输入')
        self.assertEqual(tree.item('FREQ_TOL','values')[1], '频率收敛容限')
        displayed = self.root.tk.call(str(tree), 'item', 'FREQ_TOL', '-values')
        self.assertEqual(displayed[1], 'Frequency convergence tolerance')
        self.assertEqual(displayed[3], 'Use input')
        self.assertEqual(tree.selection(), ('FREQ_TOL',))
        tree.set('FREQ_TOL','override','0.002')
        self.manager.set_language('zh')
        self.assertEqual(tree.set('FREQ_TOL','override'), '0.002')
        tree.delete('FREQ_TOL')
        self.manager.set_language('en')

    def test_menus_tabs_canvas_and_explicit_prose(self):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label='设置'); menu.add_separator(); menu.add_command(label='关闭')
        tabs = ttk.Notebook(self.root); tab = ttk.Frame(tabs); tabs.add(tab, text='在线更新')
        canvas = tk.Canvas(self.root); key = canvas.create_text(1,1,text='尚未绘制图像')
        prose = tk.Text(self.root); prose.insert('1.0','更新说明'); prose.config(state='disabled')
        self.manager.register_text(prose)
        self.manager.set_language('en')
        self.assertEqual(menu.entrycget(0,'label'),'Settings')
        self.assertEqual(tabs.tab(tab,'text'),'Updates')
        self.assertEqual(canvas.itemcget(key,'text'),'No figures yet')
        self.assertEqual(prose.get('1.0','end-1c'),'Release notes')
        self.assertEqual(str(prose.cget('state')),'disabled')
        prose.configure(state='normal'); prose.delete('1.0','end'); prose.insert('1.0','无发布说明'); prose.configure(state='disabled')
        self.assertEqual(prose.get('1.0','end-1c'),'No release notes')
        self.manager.set_language('zh')
        self.assertEqual(prose.get('1.0','end-1c'),'无发布说明')
        canvas.delete('all'); menu.delete(0); self.manager.refresh()

    def test_messagebox_and_filedialog_translate_presentation_only(self):
        self.manager.set_language('en')
        calls = []
        def capture(dialog, **options):
            calls.append(dict(dialog.options, **options)); return 'yes'
        def capture_file(*args):
            calls.append(dict(zip(args[::2],args[1::2])))
            return 'yes'
        command = self.root.register(capture_file)
        with patch.object(messagebox.Message, 'show', capture), patch.object(filedialog.Open, 'command', command):
            self.assertTrue(messagebox.askyesno('设置','请选择算例',parent=self.root))
            result = filedialog.askopenfilename(parent=self.root,title='选择 input.cgyro',
                                               filetypes=[('CGYRO 输入','*cgyro*')],initialdir='D:/设置/输入')
            self.assertEqual(result, 'yes')
        self.assertEqual(calls[0]['title'],'Settings')
        self.assertEqual(calls[0]['message'],'Select a case')
        self.assertEqual(calls[1]['-title'],'Select input.cgyro')
        filetypes = self.root.tk.splitlist(calls[1]['-filetypes'])
        self.assertEqual(self.root.tk.splitlist(filetypes[0]),('CGYRO input','*cgyro*'))
        self.assertEqual(calls[1]['-initialdir'],'D:/设置/输入')

    def test_preference_is_durable_separate_and_handles_corrupt_file(self):
        physical = Path(self.temp.name) / 'connection.json'
        physical.write_text('{"mode":"ssh"}', encoding='utf-8')
        self.assertTrue(self.manager.set_language('en'))
        self.assertEqual(json.loads(self.manager.preference_path.read_text(encoding='utf-8'))['language'],'en')
        self.assertEqual(physical.read_text(encoding='utf-8'),'{"mode":"ssh"}')
        loaded = i18n.LanguageManager(self.root, self.temp.name)
        self.assertEqual(loaded.language, 'en')
        self.manager.preference_path.write_text('broken',encoding='utf-8')
        self.assertEqual(i18n.LanguageManager(self.root,self.temp.name).language,'zh')
        with self.assertRaises(ValueError): self.manager.set_language('fr')
        with patch.object(i18n.os,'replace',side_effect=PermissionError('read only')):
            self.assertFalse(self.manager.set_language('zh'))
            self.assertIsNotNone(self.manager.last_persistence_error)
        self.assertEqual(list(Path(self.temp.name).glob('*.tmp')), [])


if __name__ == '__main__':
    unittest.main()
