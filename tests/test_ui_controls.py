"""Exercise native menu selectors without changing scientific model values."""
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tk_runtime import prepare_tk_runtime
prepare_tk_runtime()
import tkinter as tk
from ui_controls import MenuSelect, EditableSelect, Disclosure
from ui_theme import configure_theme
from i18n import install


class MenuTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.geometry('480x280')
        configure_theme(self.root, 'DejaVu Sans')
        self.language = install(self.root, data_dir=self.temp.name, language='zh')
        self.addCleanup(self.root.destroy)

    def test_translated_selection_and_dynamic_choices_keep_model_tokens(self):
        variable = tk.StringVar(self.root, '沿用输入')
        selector = MenuSelect(self.root, textvariable=variable, values=['沿用输入','仅频率'])
        selector.pack()
        events = []
        selector.bind('<<ComboboxSelected>>', lambda _: events.append(variable.get()))
        self.language.set_language('en')
        self.root.update()
        self.assertEqual(variable.get(), '沿用输入')
        self.assertNotEqual(selector.display.get(), variable.get())
        selector.choice_menu.invoke(1)
        self.root.update()
        self.assertEqual(variable.get(), '仅频率')
        self.assertEqual(events, ['仅频率'])
        selector.configure(values=['KY','N_ENERGY'])
        selector.current(1)
        self.assertEqual(variable.get(), 'N_ENERGY')
        self.language.set_language('zh')
        self.root.update()
        self.assertEqual(selector.get(), 'N_ENERGY')

    def test_native_keyboard_open_select_and_escape(self):
        selector = MenuSelect(self.root, values=['8','12','24'])
        selector.set('8');selector.pack();self.root.update()
        selector.focus_force()
        selector.event_generate('<F4>');self.root.update()
        menu = selector.choice_menu
        self.assertTrue(menu.winfo_ismapped())
        menu.event_generate('<Down>');self.root.update()
        menu.event_generate('<Return>');self.root.update()
        self.assertEqual(selector.get(), '12')
        selector.focus_force();selector.event_generate('<space>');self.root.update()
        self.assertTrue(menu.winfo_ismapped())
        menu.event_generate('<Escape>');self.root.update()
        self.assertFalse(menu.winfo_ismapped())
        self.assertEqual(selector.get(), '12')

    def test_empty_disabled_and_destroyed_selectors(self):
        selector = MenuSelect(self.root, values=['a','b'], state='disabled')
        selector.set('a');selector.pack();self.root.update()
        selector._select('b');selector._open();self.root.update()
        self.assertEqual(selector.get(), 'a')
        self.assertFalse(selector.choice_menu.winfo_ismapped())
        selector.configure(state='normal', values=[])
        selector._open();self.root.update()
        self.assertFalse(selector.choice_menu.winfo_ismapped())
        selector.destroy()
        self.language.set_language('en');self.root.update()

    def test_custom_values_survive_menu_and_language(self):
        value = tk.StringVar(self.root, '275')
        selector = EditableSelect(self.root, textvariable=value, values=['100','300'], width=6)
        selector.pack();self.root.update()
        selector.entry.delete(0,'end');selector.entry.insert(0,'450')
        self.language.set_language('en');self.root.update()
        self.assertEqual(value.get(),'450')
        selector.selector.choice_menu.invoke(1);self.root.update()
        self.assertEqual(value.get(),'300')

    def test_collapsing_does_not_recreate_or_reset_fields(self):
        section=Disclosure(self.root,'Slurm 资源')
        value=tk.StringVar(self.root,'16')
        entry=tk.Entry(section.body,textvariable=value);entry.pack()
        section.pack();self.root.update()
        section.toggle();self.root.update()
        value.set('32')
        section.toggle();section.toggle();self.root.update()
        self.assertTrue(entry.winfo_ismapped())
        self.assertEqual(value.get(),'32')


if __name__ == '__main__':
    unittest.main()
