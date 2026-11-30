"""Presentation-only localization for the native desktop (stdlib + Tk).

Integration: ``self.i18n = install(self, data_dir=DATA)`` after theme setup,
before building widgets; ``self.i18n.refresh()`` after build. Put
``self.i18n.add_selector(header).pack(side='right')`` in the header.
No timer is installed. New widgets, configure calls, labels' model writes,
menus, tabs, canvas text, tooltips and native dialogs are event driven.
Call refresh() after application-specific display construction if necessary.

Only display labels and known localized dropdown choices get variable proxies.
Entries, input Text, parameter keys, selection IDs and model variables are not
translated. Tree getters retain original data. Text is opt-in; refresh opts in
the desktop's project_info/release_notes and prose-only text dialogs.
Native OS dialog buttons follow the OS language; titles/messages are localized.
Call Tk-facing methods on the Tk thread, as with all other widget operations.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import weakref

_CATALOG = json.loads((Path(__file__).parent / 'locales' / 'en.json').read_text(encoding='utf-8'))
_EXACT = _CATALOG['messages']
_TEMPLATES = []
for _item in _CATALOG.get('templates', []):
    _parts = re.split(r'(\{\w+\})', _item['source'])
    _pattern = ''.join('(?P<' + p[1:-1] + '>.*?)' if re.fullmatch(r'\{\w+\}', p)
                       else re.escape(p) for p in _parts)
    _TEMPLATES.append((re.compile(r'\A' + _pattern + r'\Z', re.S), _item))
_ACTIVE = None
_HOOKED = False


def translate(text, language='en'):
    """Translate known UI prose only; unknown/English text passes through.

    Template captures (paths, names, numbers) remain byte-for-byte unchanged,
    except explicitly declared prose captures. No substring substitution.
    """
    if language not in ('zh', 'en'):
        raise ValueError('language must be zh or en')
    if language == 'zh' or not isinstance(text, str) or not text:
        return text
    if text in _EXACT:
        return _EXACT[text]
    for pattern, item in _TEMPLATES:
        match = pattern.fullmatch(text)
        if match:
            fields = match.groupdict()
            for name in item.get('translate', []):
                # A malformed template must never recurse on the whole input.
                if fields[name] != text:
                    fields[name] = translate(fields[name], language)
            return item['target'].format_map(fields)
    if '\n' in text:
        return '\n'.join(translate(line, language) for line in text.split('\n'))
    return text


def tr(text):
    """Translate prose in the active UI language (Chinese before install)."""
    manager = _ACTIVE() if _ACTIVE else None
    return translate(text, manager.language if manager else 'zh')


def set_language(language):
    manager = _ACTIVE() if _ACTIVE else None
    if manager is None:
        raise RuntimeError('Call i18n.install(app) first')
    return manager.set_language(language)


def _manager(widget):
    if widget is None:
        return None
    try:
        return getattr(widget._root(), '_cgyro_i18n', None)
    except (AttributeError, tk.TclError):
        return None


class _Proxy:
    """Trace a variable by Tcl name: never own/unset an application StringVar."""
    def __init__(self, record, name, choices=None, editable=False, formatter=None):
        self.record, self.root, self.name = record, record.manager.app, str(name)
        self.choices, self.editable = choices, editable
        self.formatter = formatter or record.manager.tr
        self.display = tk.StringVar(master=self.root)
        self.lock = False
        self.command = self.root.register(self.from_model)
        self.root.tk.call('trace', 'add', 'variable', self.name, 'write', self.command)
        self.display_trace = self.display.trace_add('write', self.from_display)
        self.from_model()

    def value(self):
        return self.root.globalgetvar(self.name)

    def from_model(self, *_):
        if self.lock:
            return
        self.lock = True
        try:
            self.display.set(self.formatter(str(self.value())))
        finally:
            self.lock = False

    def from_display(self, *_):
        if self.lock or (self.choices is None and not self.editable):
            return
        value = self.display.get()
        mapping = {self.record.manager.tr(v): v for v in self.choices or ()}
        # Source values are also accepted by programmatic combo.set().
        original = mapping.get(value, value)
        if self.choices is not None and original not in self.choices and not self.editable:
            self.from_model()
            return
        if str(self.value()) != original:
            self.root.globalsetvar(self.name, original)

    def close(self):
        try:
            self.root.tk.call('trace', 'remove', 'variable', self.name, 'write', self.command)
            self.root.deletecommand(self.command)
            self.display.trace_remove('write', self.display_trace)
        except tk.TclError:
            pass


class _Record:
    def __init__(self, manager, widget):
        self.manager, self.widget = manager, widget
        self.configure = widget.configure
        self.text = None
        self.proxy = None
        self.choices = None
        self.refreshers = []

    def bind_variable(self, name, choices=None, editable=False, formatter=None):
        if self.proxy and str(name) == str(self.proxy.display):
            return
        if self.proxy:
            self.proxy.close()
            self.proxy = None
        if name:
            self.proxy = _Proxy(self, name, choices, editable, formatter)
            self.configure(textvariable=self.proxy.display)

    def render(self):
        if self.text is not None:
            self.configure(text=self.manager.tr(self.text))
        if self.choices is not None:
            self.configure(values=[self.manager.tr(v) for v in self.choices])
        if self.proxy:
            self.proxy.choices = self.choices if self.choices is not None else self.proxy.choices
            self.proxy.from_model()
        for callback in self.refreshers:
            callback()


class LanguageManager:
    def __init__(self, app, data_dir, language=None):
        self.app = app
        self.preference_path = Path(data_dir) / 'ui_language.json'
        self.records = {}
        self.language = 'zh'
        self.last_persistence_error = None
        self._selectors = []
        try:
            saved = json.loads(self.preference_path.read_text(encoding='utf-8'))
            if saved.get('language') in ('zh', 'en'):
                self.language = saved['language']
        except (OSError, ValueError, AttributeError):
            pass
        if language is not None:
            if language not in ('zh', 'en'):
                raise ValueError('language must be zh or en')
            self.language = language

    def tr(self, text):
        return translate(text, self.language)

    def _save(self):
        path = None
        try:
            self.preference_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                            dir=self.preference_path.parent,
                                            prefix='.ui_language-', suffix='.tmp', delete=False) as stream:
                path = Path(stream.name)
                json.dump({'schema': 1, 'language': self.language}, stream, ensure_ascii=False)
                stream.write('\n')
            os.replace(path, self.preference_path)
            self.last_persistence_error = None
            return True
        except OSError as error:
            self.last_persistence_error = error
            return False
        finally:
            if path is not None and path.exists():
                path.unlink(missing_ok=True)

    def set_language(self, language):
        """Switch immediately; return whether durable preference saving succeeded."""
        if language not in ('zh', 'en'):
            raise ValueError('language must be zh or en')
        self.language = language
        persisted = self._save()
        self.refresh()
        for selector, variable in list(self._selectors):
            if selector.winfo_exists():
                variable.set('中文' if language == 'zh' else 'English')
            else:
                self._selectors.remove((selector, variable))
        self.app.event_generate('<<LanguageChanged>>', when='tail')
        return persisted

    def add_selector(self, parent):
        """Compact (about 90 px) language selector; geometry is caller-owned."""
        from ui_controls import MenuSelect
        variable = tk.StringVar(master=self.app, value='中文' if self.language == 'zh' else 'English')
        widget = MenuSelect(parent, textvariable=variable, values=('中文', 'English'),
                              state='readonly', width=8)
        widget.bind('<<ComboboxSelected>>', lambda _: self.set_language('zh' if variable.get() == '中文' else 'en'))
        self._selectors.append((widget, variable))
        return widget

    def add_menu(self, parent):
        """Alternative selector: add a Chinese/English cascade to a Menu."""
        menu = tk.Menu(parent, tearoff=False)
        menu.add_command(label='中文', command=lambda: self.set_language('zh'))
        menu.add_command(label='English', command=lambda: self.set_language('en'))
        parent.add_cascade(label='语言', menu=menu)
        return menu

    def register(self, widget):
        """Register one widget, idempotently; creation hooks call this automatically."""
        if widget in self.records:
            return self.records[widget]
        record = _Record(self, widget)
        self.records[widget] = record
        options = widget.keys()
        labels = isinstance(widget, (tk.Label, ttk.Label, tk.Message))
        combo = isinstance(widget, ttk.Combobox)
        if 'text' in options:
            record.text = str(widget.cget('text'))
        if combo:
            values = tuple(str(v) for v in widget.cget('values'))
            # Numeric, scientific-key and filename dropdowns are untouched.
            if any(v in _EXACT for v in values):
                record.choices = values
        if (labels or record.choices is not None) and 'textvariable' in options:
            name = widget.cget('textvariable')
            if name:
                record.bind_variable(name, record.choices,
                                     combo and str(widget.cget('state')) != 'readonly')
        if combo and record.proxy:
            widget.get = lambda: str(record.proxy.value())

        def configure(cnf=None, **kw):
            if isinstance(cnf, str) or (cnf is None and not kw):
                return record.configure(cnf, **kw)
            opts = dict(cnf or {}, **kw)
            if 'text' in opts:
                record.text = str(opts['text'])
                opts['text'] = self.tr(record.text)
            if combo and 'values' in opts:
                values = tuple(str(v) for v in opts['values'])
                if record.choices is not None or any(v in _EXACT for v in values):
                    record.choices = values
                    opts['values'] = [self.tr(v) for v in values]
                    if record.proxy:
                        record.proxy.choices = values
                    else:
                        name = opts.get('textvariable', widget.cget('textvariable'))
                        if not name:
                            record.combo_model = tk.StringVar(master=self.app, value=widget.get())
                            name = record.combo_model
                        record.bind_variable(name, values, str(opts.get('state', widget.cget('state'))) != 'readonly')
                        widget.get = lambda: str(record.proxy.value())
            if 'textvariable' in opts and (labels or record.choices is not None):
                name = opts.pop('textvariable')
                record.bind_variable(name, record.choices, combo and str(widget.cget('state')) != 'readonly')
                if not name:
                    opts['textvariable'] = ''
            result = record.configure(**opts)
            return result

        widget.configure = widget.config = configure
        if isinstance(widget, (tk.Tk, tk.Toplevel)):
            self._title(record)
        if isinstance(widget, tk.Menu):
            self._menu(record)
        if isinstance(widget, ttk.Notebook):
            self._notebook(record)
        if isinstance(widget, ttk.Treeview):
            self._tree(record)
        if isinstance(widget, tk.Canvas):
            self._canvas(record)
        widget.bind('<Destroy>', lambda event: self._remove(widget) if event.widget is widget else None, add='+')
        record.render()
        return record

    def _remove(self, widget):
        if widget is self.app and getattr(self, '_idle_id', None):
            self.app.after_cancel(self._idle_id)
            self._idle_id = None
        record = self.records.pop(widget, None)
        if record and record.proxy:
            record.proxy.close()

    def _title(self, record):
        original = record.widget.title
        source = [original()]
        def title(value=None):
            if value is None:
                return original()
            source[0] = str(value)
            return original(self.tr(source[0]))
        record.widget.title = record.widget.wm_title = title
        record.refreshers.append(lambda: original(self.tr(source[0])))

    def _menu(self, record):
        widget = record.widget
        raw_add, raw_insert, raw_delete, raw_entry = widget.add, widget.insert, widget.delete, widget.entryconfigure
        sources = []
        end = widget.index('end')
        for index in range(0 if end is None else end + 1):
            sources.append(widget.entrycget(index, 'label') if widget.type(index) != 'tearoff' and widget.type(index) != 'separator' else None)
        def add(kind, cnf=None, **kw):
            opts = dict(cnf or {}, **kw); sources.append(opts.get('label'))
            if 'label' in opts: opts['label'] = self.tr(opts['label'])
            return raw_add(kind, **opts)
        def insert(index, kind, cnf=None, **kw):
            opts = dict(cnf or {}, **kw); pos = widget.index(index)
            sources.insert(pos, opts.get('label'))
            if 'label' in opts: opts['label'] = self.tr(opts['label'])
            return raw_insert(index, kind, **opts)
        def delete(first, last=None):
            a, b = widget.index(first), widget.index(last if last is not None else first)
            result = raw_delete(first, last)
            if a is not None and b is not None: del sources[a:b+1]
            return result
        def entry(index, cnf=None, **kw):
            if isinstance(cnf, str) or (cnf is None and not kw): return raw_entry(index, cnf, **kw)
            opts = dict(cnf or {}, **kw)
            if 'label' in opts:
                sources[widget.index(index)] = opts['label']; opts['label'] = self.tr(opts['label'])
            return raw_entry(index, **opts)
        widget.add, widget.insert, widget.delete = add, insert, delete
        widget.entryconfigure = widget.entryconfig = entry
        def refresh():
            for index, source in enumerate(sources):
                if source is not None: raw_entry(index, label=self.tr(source))
        record.refreshers.append(refresh)

    def _notebook(self, record):
        widget = record.widget
        raw_add, raw_insert, raw_tab = widget.add, widget.insert, widget.tab
        sources = {tab: raw_tab(tab, 'text') for tab in widget.tabs()}
        def add(child, **kw):
            if 'text' in kw: sources[str(child)] = kw['text']; kw['text'] = self.tr(kw['text'])
            return raw_add(child, **kw)
        def insert(pos, child, **kw):
            if 'text' in kw: sources[str(child)] = kw['text']; kw['text'] = self.tr(kw['text'])
            return raw_insert(pos, child, **kw)
        def tab(tab_id, option=None, **kw):
            if 'text' in kw:
                key = widget.tabs()[widget.index(tab_id)]; sources[key] = kw['text']; kw['text'] = self.tr(kw['text'])
            return raw_tab(tab_id, option, **kw)
        widget.add, widget.insert, widget.tab = add, insert, tab
        record.refreshers.append(lambda: [raw_tab(key, text=self.tr(sources[key])) for key in widget.tabs() if key in sources])

    def _tree(self, record):
        widget = record.widget
        raw_heading, raw_insert, raw_item, raw_set, raw_delete = widget.heading, widget.insert, widget.item, widget.set, widget.delete
        columns = tuple(str(c) for c in widget.cget('columns'))
        # Explicit schemas: never translate a user case/project label or numeric cell.
        safe = {'state', 'resource'} if columns == ('name','count','state','job','resource') else set()
        if columns == ('name','id','count','state','job','resource'): safe = {'state','resource'}
        if columns == ('case','ky','ne','nxi','state','elapsed','reason'): safe = {'state','reason'}
        if columns == ('label','grid','ky','gamma','omega','status','data'): safe = {'status','data'}
        if columns == ('name','label','original','override'): safe = {'label','override'}
        if columns == ('title',): safe = {'title'}
        headings, rows = {}, {}
        def display(values):
            return [self.tr(str(v)) if i < len(columns) and columns[i] in safe else v for i,v in enumerate(values)]
        def heading(column, option=None, **kw):
            if 'text' in kw: headings[str(column)] = kw['text']; kw['text'] = self.tr(kw['text'])
            return raw_heading(column, option, **kw)
        def insert(parent, index, iid=None, **kw):
            values = kw.get('values')
            if values is not None: kw['values'] = display(values)
            key = raw_insert(parent, index, iid=iid, **kw)
            if values is not None: rows[key] = tuple(values)
            return key
        def item(key, option=None, **kw):
            if 'values' in kw: rows[key] = tuple(kw['values']); kw['values'] = display(kw['values'])
            result = raw_item(key, option, **kw)
            if not kw and key in rows:
                if option == 'values': return rows[key]
                if option is None: result['values'] = rows[key]
            return result
        def set_cell(key, column=None, value=None):
            if key not in rows: return raw_set(key, column, value)
            values = list(rows[key]) + [''] * max(0, len(columns) - len(rows[key]))
            if column is None: return dict(zip(columns, values))
            # Let Tk resolve names, numeric indices and display column IDs,
            # including reordered displaycolumns, and validate invalid IDs.
            resolved = str(widget.column(column, 'id'))
            if resolved not in columns: return raw_set(key, column, value)
            index = columns.index(resolved)
            if value is None: return values[index]
            values[index] = value; rows[key] = tuple(values)
            return raw_set(key, column, self.tr(str(value)) if columns[index] in safe else value)
        def delete(*keys):
            def forget(key):
                for child in widget.get_children(key): forget(child)
                rows.pop(key, None)
            for key in keys: forget(key)
            return raw_delete(*keys)
        widget.heading, widget.insert, widget.item, widget.set, widget.delete = heading, insert, item, set_cell, delete
        def refresh():
            for key, source in headings.items(): raw_heading(key, text=self.tr(source))
            for key, source in rows.items():
                if widget.exists(key): raw_item(key, values=display(source))
        record.refreshers.append(refresh)

    def _canvas(self, record):
        widget = record.widget
        raw_create, raw_config, raw_delete = widget.create_text, widget.itemconfigure, widget.delete
        sources = {}
        def create(*args, **kw):
            source = kw.get('text', '')
            kw['text'] = self.tr(source)
            key = raw_create(*args, **kw); sources[key] = source
            return key
        def configure(tag, cnf=None, **kw):
            if isinstance(cnf, str) or (cnf is None and not kw): return raw_config(tag, cnf, **kw)
            opts = dict(cnf or {}, **kw)
            if 'text' in opts:
                for key in widget.find_withtag(tag): sources[key] = opts['text']
                opts['text'] = self.tr(opts['text'])
            return raw_config(tag, **opts)
        def delete(*tags):
            for tag in tags:
                for key in widget.find_withtag(tag): sources.pop(key, None)
            return raw_delete(*tags)
        widget.create_text, widget.itemconfigure, widget.itemconfig, widget.delete = create, configure, configure, delete
        record.refreshers.append(lambda: [raw_config(key, text=self.tr(value)) for key, value in sources.items()])

    def register_text(self, widget):
        """Opt in a prose-only Text display; never call for input.cgyro or code."""
        record = self.register(widget)
        if getattr(record, 'prose', False): return
        record.prose = True
        raw_insert, raw_delete = widget.insert, widget.delete
        source = [widget.get('1.0', 'end-1c')]
        def refresh():
            state, view = widget.cget('state'), widget.yview()
            record.configure(state='normal')
            raw_delete('1.0', 'end'); raw_insert('1.0', self.tr(source[0]))
            record.configure(state=state)
            if view: widget.yview_moveto(view[0])
        def insert(index, chars, *tags):
            # Current desktop always clears then inserts a complete display.
            if str(widget.cget('state')) == 'disabled': return raw_insert(index, chars, *tags)
            if str(index) in ('1.0', 'end', 'end-1c'):
                source[0] = str(chars) + source[0] if str(index) == '1.0' else source[0] + str(chars)
            result = raw_insert(index, self.tr(str(chars)), *tags)
            return result
        def delete(first, last=None):
            if str(widget.cget('state')) != 'disabled' and str(first) == '1.0' and str(last) in ('end','end-1c'):
                source[0] = ''
            return raw_delete(first, last)
        widget.insert, widget.delete = insert, delete
        record.refreshers.append(refresh)
        refresh()

    def refresh(self, parent=None):
        """Discover late controls and repaint from retained source text, without timers."""
        def walk(widget):
            self.register(widget)
            for child in widget.winfo_children(): walk(child)
        walk(parent or self.app)
        for name in ('project_info', 'release_notes'):
            widget = getattr(self.app, name, None)
            if widget is not None and widget.winfo_exists(): self.register_text(widget)
        # The source path Entry also contains a generated multi-case summary.
        # Its proxy is deliberately opt-in by the application's variable identity.
        source = getattr(self.app, 'source', None)
        if source is not None:
            for widget, record in list(self.records.items()):
                if isinstance(widget, ttk.Entry) and not isinstance(widget, ttk.Combobox) and not record.proxy:
                    if str(widget.cget('textvariable')) == str(source):
                        record.bind_variable(str(source), editable=True,
                                             formatter=lambda value: self.tr(value) if re.fullmatch(r'已选择 \d+ 个算例（点击算例库调整）', value) else value)
                        widget.get = lambda r=record: str(r.proxy.value())
        for record in list(self.records.values()): record.render()


def _install_hooks():
    global _HOOKED
    if _HOOKED: return
    _HOOKED = True
    original_init = tk.BaseWidget.__init__
    def init(widget, *args, **kwargs):
        original_init(widget, *args, **kwargs)
        manager = _manager(widget)
        if manager: manager.register(widget)
    tk.BaseWidget.__init__ = init
    # _show also covers helpers imported before install(), without replacing
    # askyesno/askyesnocancel result conversion or changing their return types.
    original_show = messagebox._show
    def show(title=None, message=None, *args, **options):
        manager = _manager(options.get('parent') or tk._default_root)
        if manager:
            title, message = manager.tr(title), manager.tr(message)
            if 'detail' in options: options['detail'] = manager.tr(options['detail'])
        return original_show(title, message, *args, **options)
    messagebox._show = show
    original_dialog = filedialog._Dialog.show
    def dialog(widget, **options):
        combined = dict(widget.options, **options)
        manager = _manager(combined.get('parent') or widget.master or tk._default_root)
        if manager:
            if 'title' in combined: combined['title'] = manager.tr(combined['title'])
            if 'filetypes' in combined:
                combined['filetypes'] = [(manager.tr(row[0]), *row[1:]) for row in combined['filetypes']]
        return original_dialog(widget, **combined)
    filedialog._Dialog.show = dialog


def install(app, data_dir=None, *, language=None):
    """Install once per root; defaults to core.DATA, returns LanguageManager.

    Does not write preferences at startup. Only set_language writes the separate
    UI preference file. Unknown persisted values fall back to Chinese.
    """
    global _ACTIVE
    existing = getattr(app, '_cgyro_i18n', None)
    if existing is not None:
        _ACTIVE = weakref.ref(existing)
        return existing
    if data_dir is None:
        from core import DATA
        data_dir = DATA
    manager = LanguageManager(app, data_dir, language)
    app._cgyro_i18n = manager
    _ACTIVE = weakref.ref(manager)
    _install_hooks()
    manager.refresh()
    # Defer discovery of attributes assigned after constructors (Text displays).
    # This runs once, not periodically.
    def first_refresh():
        manager._idle_id = None
        manager.refresh()
    manager._idle_id = app.after_idle(first_refresh)
    return manager
