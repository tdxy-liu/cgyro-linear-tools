"""Scheduler-default memory, with an explicit manual override."""
import tkinter as tk
from tkinter import ttk
from ui_controls import MenuSelect


class MemorySetting(ttk.Frame):
    def __init__(self,parent,variable):
        super().__init__(parent)
        self.variable=variable;self.syncing=False
        self.mode=tk.StringVar(value='服务器默认')
        self.amount=tk.StringVar(value='')
        MenuSelect(self,textvariable=self.mode,values=['服务器默认','手动设置'],state='readonly',width=14).pack(fill='x')
        self.manual=ttk.Frame(self)
        ttk.Entry(self.manual,textvariable=self.amount,width=9).pack(side='left',fill='x',expand=True)
        ttk.Label(self.manual,text='GB').pack(side='left',padx=(6,0))
        self.trace=variable.trace_add('write',self.read_value)
        self.mode.trace_add('write',self.write_value)
        self.amount.trace_add('write',self.write_value)
        self.bind('<Destroy>',self.release,add='+')
        self.read_value()

    def release(self,event):
        if event.widget is self:self.variable.trace_remove('write',self.trace)

    def read_value(self,*_):
        if self.syncing:return
        self.syncing=True
        try:
            value=self.variable.get()
            if value=='None':self.variable.set('default')
            self.mode.set('服务器默认' if value in ('default','None') else '手动设置')
            if self.mode.get()=='手动设置':self.amount.set(value)
            self.layout()
        finally:self.syncing=False

    def write_value(self,*_):
        if self.syncing:return
        self.syncing=True
        try:
            self.variable.set('default' if self.mode.get()=='服务器默认' else self.amount.get())
            self.layout()
        finally:self.syncing=False

    def layout(self):
        if self.mode.get()=='服务器默认':self.manual.pack_forget()
        else:self.manual.pack(fill='x',pady=(5,0))
