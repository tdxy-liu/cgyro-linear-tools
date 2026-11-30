"""Native menu controls and disclosure groups; models retain their original values."""
import tkinter as tk
from tkinter import ttk
from ui_dropdown import attach_action_menu
from ui_layout import ThinSeparator


def action_menu(parent, actions, *, text='更多', guard=None):
    button = ttk.Menubutton(parent, text=text)
    menu = tk.Menu(button, tearoff=False)
    for label, command in actions:
        if label is None:
            menu.add_separator()
        else:
            menu.add_command(label=label, command=(lambda fn=command: guard(fn)) if guard else command)
    attach_action_menu(button, menu)
    button.action_menu = menu
    return button


class MenuSelect(ttk.Menubutton):
    """Read-only value selection with native menus, keyboard navigation and i18n."""
    def __init__(self, parent, *, textvariable=None, values=(), state='readonly', **kwargs):
        self.model = textvariable if textvariable is not None else tk.StringVar(parent)
        self.display = tk.StringVar(parent)
        self._values = tuple(str(value) for value in values)
        super().__init__(parent, textvariable=self.display,
                         state='disabled' if state == 'disabled' else 'normal', **kwargs)
        self.choice_menu = tk.Menu(self, tearoff=False)
        attach_action_menu(self, self.choice_menu)
        self._trace = self.model.trace_add('write', self._from_model)
        self._language_binding = self._root().bind('<<LanguageChanged>>', self._refresh, add='+')
        self.bind('<ButtonPress-1>', self._before_mouse_open)
        for event in ('<Down>', '<space>', '<Return>', '<F4>'):
            self.bind(event, self._open)
        self.choice_menu.bind('<Map>', self._activate_current, add='+')
        self.bind('<Destroy>', self._cleanup, add='+')
        self._refresh()

    def _from_model(self, *_):
        manager = getattr(self._root(), '_cgyro_i18n', None)
        value = str(self.model.get())
        self.display.set(manager.tr(value) if manager else value)

    def _refresh(self, *_):
        self.choice_menu.delete(0, 'end')
        for value in self._values:
            self.choice_menu.add_command(label=value, command=lambda v=value: self._select(v))
        self._from_model()

    def _select(self, value):
        if self.instate(['disabled']) or value not in self._values:
            return
        self.model.set(value)
        self.event_generate('<<ComboboxSelected>>', when='tail')

    def _before_mouse_open(self, _event):
        if self.instate(['disabled']) or not self._values:
            return 'break'
        self.focus_set()

    def _open(self, _event=None):
        if not self.instate(['disabled']) and self._values:
            self.focus_set()
            self.tk.call('ttk::menubutton::Popdown', str(self))
        return 'break'

    def _activate_current(self, _event):
        def activate():
            if self.winfo_exists() and self.choice_menu.winfo_ismapped():
                self.choice_menu.activate(max(0, self.current()))
        self.after_idle(activate)

    def _cleanup(self, event):
        if event.widget is self:
            self.model.trace_remove('write', self._trace)
            self._root().unbind('<<LanguageChanged>>', self._language_binding)

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, dict):
            kwargs = dict(cnf, **kwargs)
            cnf = None
        if 'values' in kwargs:
            self._values = tuple(str(v) for v in kwargs.pop('values'))
            self._refresh()
        if kwargs.get('state') == 'readonly':
            kwargs['state'] = 'normal'
        if cnf == 'values':
            return ('values', 'values', 'Values', '', self._values)
        return super().configure(cnf, **kwargs)

    config = configure

    def get(self):
        return str(self.model.get())

    def set(self, value):
        self.model.set(value)

    def current(self, index=None):
        if index is None:
            return self._values.index(self.get()) if self.get() in self._values else -1
        index = int(index)
        if not 0 <= index < len(self._values):
            raise tk.TclError('Index out of range')
        self.set(self._values[index])

    def cget(self, key):
        return self._values if key == 'values' else super().cget(key)

    __getitem__ = cget


class EditableSelect(ttk.Frame):
    """Keep free-form scientific entries and provide the same optional menu."""
    def __init__(self, parent, *, textvariable, values, width=14, **kwargs):
        super().__init__(parent, **kwargs)
        self.model = textvariable
        self.columnconfigure(0, weight=1)
        self.entry = ttk.Entry(self, textvariable=textvariable, width=width)
        self.entry.grid(row=0, column=0, sticky='ew')
        self.selector = MenuSelect(self, textvariable=textvariable, values=values, width=0)
        self.selector.configure(textvariable='', text='')
        self.selector.grid(row=0, column=1, sticky='ns', padx=(2,0))
        self.selector.bind('<<ComboboxSelected>>',
                           lambda _: self.event_generate('<<ComboboxSelected>>', when='tail'))
        self.entry.bind('<Down>', self.selector._open)
        self.entry.bind('<F4>', self.selector._open)

    def get(self):
        return self.model.get()

    def set(self, value):
        self.model.set(value)


class Disclosure(ttk.Frame):
    """Collapse optional settings without recreating controls or their state."""
    def __init__(self, parent, title, *, expanded=False):
        super().__init__(parent)
        self.expanded = expanded
        self.header = ttk.Frame(self)
        self.header.pack(fill='x')
        self.toggle_button = ttk.Button(self.header, text='−' if expanded else '+',
                                        width=2, style='Disclosure.TButton', command=self.toggle)
        self.toggle_button.pack(side='left')
        self.title_button = ttk.Button(self.header, text=title, style='Section.Disclosure.TButton', command=self.toggle)
        self.title_button.pack(side='left', fill='x', expand=True)
        self.body = ttk.Frame(self, padding=(0,8,0,4))
        if expanded:
            self.body.pack(fill='x')

    def toggle(self):
        self.expanded = not self.expanded
        self.toggle_button.configure(text='−' if self.expanded else '+')
        if self.expanded:
            self.body.pack(fill='x')
        else:
            self.body.pack_forget()
