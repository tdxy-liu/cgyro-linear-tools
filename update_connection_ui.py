"""Update connection settings; the transport is separate from calculation hosts."""
from dataclasses import asdict
import tkinter as tk
from tkinter import ttk
from ui_controls import MenuSelect
import update_connection

MODES = {
    'HTTP 代理（默认）': 'http',
    '直连（系统网络）': 'direct',
    'SOCKS5 代理': 'socks5',
    'SSH 中转': 'ssh-socks',
}


class UpdateConnectionEditor(ttk.LabelFrame):
    def __init__(self, parent):
        super().__init__(parent, text='更新连接')
        config = asdict(update_connection.load_update_proxy_config())
        self.values = {key: tk.StringVar(self, value=value) for key, value in config.items() if key != 'mode'}
        self.mode = tk.StringVar(self, value=next(label for label, key in MODES.items() if key == config['mode']))
        self.columnconfigure(1, weight=1)
        ttk.Label(self, text='连接方式', width=38).grid(row=0, column=0, sticky='w', pady=6)
        MenuSelect(self, textvariable=self.mode, values=list(MODES)).grid(row=0, column=1, sticky='ew', pady=6)
        self.rows = []
        fields = [
            ('http', 'HTTP 代理地址', 'http_proxy'),
            ('socks5', 'SOCKS5 代理地址', 'socks_proxy'),
            ('ssh-socks', 'SSH 主机', 'ssh_host'),
            ('ssh-socks', 'SSH 用户名（可选）', 'ssh_user'),
            ('ssh-socks', 'SSH 端口', 'ssh_port'),
            ('ssh-socks', 'SSH 私钥（可选）', 'identity_file'),
            ('ssh-socks', '本地端口（0 自动）', 'local_socks_port'),
        ]
        for row, (mode, label, key) in enumerate(fields, 1):
            title = ttk.Label(self, text=label, width=38)
            entry = ttk.Entry(self, textvariable=self.values[key])
            title.grid(row=row, column=0, sticky='w', pady=6)
            entry.grid(row=row, column=1, sticky='ew', pady=6)
            self.rows.append((mode, title, entry))
        self.trace = self.mode.trace_add('write', self.layout)
        self.bind('<Destroy>', self.cleanup, add='+')
        self.layout()

    def layout(self, *_):
        selected = MODES[self.mode.get()]
        for mode, label, entry in self.rows:
            for widget in (label, entry):
                if mode == selected:
                    widget.grid()
                else:
                    widget.grid_remove()

    def config_value(self):
        return update_connection._validate_update_proxy_config(dict(
            mode=MODES[self.mode.get()], **{key: value.get().strip() for key, value in self.values.items()}))

    def save(self):
        return update_connection.save_update_proxy_config(self.config_value())

    def cleanup(self, event):
        if event.widget is self:
            self.mode.trace_remove('write', self.trace)
