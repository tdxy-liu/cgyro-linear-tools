"""Submission controls: ky, independent axes, linked values and fixed settings."""
from pathlib import Path
import csv
import io
import json
import os
import tkinter as tk
from tkinter import ttk,filedialog
import scan_parameters as sp
from core import BASELINE,parse_input,replace_input,parser_path,plan,load_resource_preferences,save_resource_preferences
from ui_layout import ScrollFrame,FlowRow,Tooltip,split_size,ThinSeparator
from ui_controls import MenuSelect,Disclosure,action_menu
from resource_ui import MemorySetting

DIAG={'沿用输入 / 固定参数':'input','仅频率':'scalar','频率 + 场历史':'field','频率 + H + 场历史':'velocity'}


class ValueEditor(ttk.Frame):
    def __init__(self,parent,app,name='KY',removable=None):
        super().__init__(parent);self.app=app;self.name=name;self.ky=name=='KY';self.linked=[]
        self.modes=sp.KY_MODES if self.ky else sp.MODES
        self.mode=tk.StringVar(value='沿用输入')
        original=app.parameter_source()[1].get(name,1)
        self.values=tk.StringVar(value=str(original))
        self.start=tk.StringVar(value=str(original));self.end=tk.StringVar(value=str(original));self.count=tk.StringVar(value='1')
        self.factor_start=tk.StringVar(value='1');self.factor_end=tk.StringVar(value='3');self.factor_count=tk.StringVar(value='3')
        head=ttk.Frame(self);head.pack(fill='x')
        if self.ky:ttk.Label(head,text='KY 波数',style='Section.TLabel').pack(side='left')
        else:
            self.selector=ttk.Button(head,text=name+'  ▾',command=lambda:app.guard(lambda:app.parameter_browser(self.set_name)))
            self.selector.pack(side='left',fill='x',expand=True)
        if removable:ttk.Button(head,text='移除',width=4,command=removable).pack(side='right')
        self.hint=tk.StringVar();ttk.Label(self,textvariable=self.hint,style='Hint.TLabel',wraplength=290).pack(anchor='w',pady=(4,4))
        choice=MenuSelect(self,textvariable=self.mode,values=list(self.modes),state='readonly',width=22)
        choice.pack(fill='x');choice.bind('<<ComboboxSelected>>',lambda _:self.render_values())
        Tooltip(choice,lambda: {'list':'例：8, 10, 12 或 np.linspace(8, 12, 5)',
                                'factor':'生成倍数后，乘以当前输入值。',
                                'original':'取当前输入值。'}.get(self.modes[self.mode.get()],'按起点、终点和点数生成取值。'))
        self.body=ttk.Frame(self);self.body.pack(fill='x',pady=(6,0));self.render_values()

    def set_name(self,name):
        self.name=name;self.selector.configure(text=name+'  ▾')
        original=self.app.parameter_source()[1].get(name,1)
        self.values.set(str(original));self.start.set(str(original));self.end.set(str(original));self.count.set('1')
        self.factor_start.set('1');self.factor_end.set('3');self.factor_count.set('3')
        self.mode.set('沿用输入');self.render_values()

    def render_values(self):
        for w in self.body.winfo_children():w.destroy()
        mode=self.modes[self.mode.get()]
        try:
            fields,source=self.app.parameter_source();original=source.get(self.name,'—')
            label=fields.get(self.name,{}).get('label','波数')
            self.hint.set(f'{label}（输入值 {original}）')
        except Exception:self.hint.set('沿用 input.cgyro 输入值')
        if mode=='list':
            entry=ttk.Entry(self.body,textvariable=self.values,width=27);entry.pack(fill='x')
            Tooltip(entry,'例：8, 10, 12 或 np.linspace(8, 12, 5)')
        elif mode=='original':pass
        else:
            prefix='factor_' if mode=='factor' else ''
            for i,(label,key) in enumerate([('起点','start'),('终点','end'),('点数','count')]):
                var=getattr(self,prefix+key)
                self.body.columnconfigure(i,weight=1,uniform='scan_values')
                ttk.Label(self.body,text=label,style='Hint.TLabel').grid(row=0,column=i,sticky='w',pady=(0,3))
                entry=ttk.Entry(self.body,textvariable=var,width=7)
                entry.grid(row=1,column=i,sticky='ew',padx=(0,6 if i<2 else 0))
                if mode=='factor':Tooltip(entry,'生成倍数后，乘以当前输入值。')

    def definition(self):
        prefix='factor_' if self.modes[self.mode.get()]=='factor' else ''
        return dict(name=self.name,mode=self.modes[self.mode.get()],values=self.values.get(),
                    **{key:getattr(self,prefix+key).get() for key in ('start','end','count')})

    def load(self,spec):
        if not self.ky:self.set_name(spec['name'])
        self.mode.set(next(k for k,v in self.modes.items() if v==spec.get('mode','original')))
        for key in ('values','start','end','count'):
            attr=('factor_'+key) if spec.get('mode')=='factor' and key!='values' else key
            if key in spec:getattr(self,attr).set(str(spec[key]))
        self.render_values()


class ScanUI:
    def parameter_source(self):
        source=parse_input(self.input_text.get('1.0','end')) if hasattr(self,'input_text') else parse_input(BASELINE.read_text(encoding='utf-8'))
        defaults=sp.parser_defaults(parser_path())
        return sp.catalog(defaults,source),dict(defaults,**source)

    def build_scan(self):
        self.auxiliary={};self.fixed_parameters={};self.axis_editors=[]
        outer=ttk.Panedwindow(self.scan_tab,orient='horizontal');outer.pack(fill='both',expand=True)
        left_box=ttk.Frame(outer,padding=(0,0,8,0))
        scroll=ScrollFrame(left_box,width=335);scroll.pack(fill='both',expand=True)
        left=scroll.body;right=ttk.Frame(outer,padding=(12,0,0,0))
        outer.add(left_box,weight=0);outer.add(right,weight=1);split_size(outer,365,335,420)
        form=ttk.Frame(left,padding=(0,0,0,8));form.pack(fill='x')
        self.scan_vars={'name':tk.StringVar(value='CGYRO_linear_scan')}
        ttk.Label(form,text='项目名称',style='Section.TLabel').pack(anchor='w',pady=(0,6))
        ttk.Entry(form,textvariable=self.scan_vars['name']).pack(fill='x')
        self.ky_editor=ValueEditor(form,self);self.ky_editor.pack(fill='x',pady=(14,12))
        row=ttk.Frame(form);row.pack(fill='x')
        ttk.Label(row,text='独立参数轴',style='Section.TLabel').pack(side='left')
        self.scan_dimensions=tk.StringVar(value='0')
        cb=MenuSelect(row,textvariable=self.scan_dimensions,values=['0','1','2','3'],state='readonly',width=4)
        cb.pack(side='right');cb.bind('<<ComboboxSelected>>',lambda _:self.show_axes())
        Tooltip(cb,'0：仅扫描 KY。不同轴独立组合；同轴联动参数逐项对应。')
        for i,name in enumerate(['N_ENERGY','N_XI','NU_EE']):
            box=ttk.Frame(form)
            ttk.Label(box,text=f'参数轴 {i+1}',style='Hint.TLabel').pack(anchor='w',pady=(0,4))
            main=ValueEditor(box,self,name);main.pack(fill='x')
            linked=ttk.Frame(box)
            add=ttk.Button(box,text='添加联动参数',command=lambda i=i:self.add_linked(i));add.pack(anchor='w',pady=(8,0))
            Tooltip(add,'与本轴参数逐项配对。')
            self.axis_editors.append(dict(box=box,main=main,linked=[],container=linked))
        self.axis_anchor=ttk.Frame(form);self.axis_anchor.pack(fill='x')
        self.scale_time=tk.BooleanVar(value=False)
        ttk.Checkbutton(form,text='ky > 1：步长与时长除以 ky',variable=self.scale_time).pack(anchor='w',pady=(12,0))
        ttk.Label(form,text='诊断输出',style='Section.TLabel').pack(anchor='w',pady=(14,5))
        self.diag=tk.StringVar(value='沿用输入 / 固定参数')
        diag=MenuSelect(form,textvariable=self.diag,state='readonly',values=list(DIAG),width=25);diag.pack(fill='x')
        Tooltip(diag,'预设将统一覆盖 H、场与 θ 输出。')
        ThinSeparator(form).pack(fill='x',pady=(16,8))
        self.resource_section=Disclosure(form,'Slurm 资源',expanded=False);self.resource_section.pack(fill='x')
        resource=self.resource_section.body
        heading=ttk.Frame(resource);heading.grid(row=0,column=0,columnspan=2,sticky='ew',pady=(0,6))
        ttk.Label(heading,text='每例 1 MPI',style='Hint.TLabel').pack(side='right')
        self.resource_vars={};self._resource_save_after=None;defaults=load_resource_preferences()
        for i,(key,label) in enumerate([('partition','分区'),('threads','OMP 线程'),('memory_gb','内存'),('hours','时限 / 小时'),('parallel','最大并发')]):
            ttk.Label(resource,text=label).grid(row=i+1,column=0,sticky='w',pady=5)
            var=tk.StringVar(value=str(defaults[key]));self.resource_vars[key]=var
            var.trace_add('write',self.resource_values_changed)
            widget=MemorySetting(resource,var) if key=='memory_gb' else ttk.Entry(resource,textvariable=var,width=13)
            widget.grid(row=i+1,column=1,sticky='ew',padx=(12,0),pady=3)
        resource.columnconfigure(1,weight=1)
        toolbar=FlowRow(right);toolbar.pack(fill='x',pady=(0,8))
        ttk.Label(toolbar,text='input.cgyro',style='Section.TLabel').pack(side='left',padx=(0,12))
        Tooltip(self.button(toolbar,'打开输入',self.load_input),'读入 input.cgyro。')
        self.button(toolbar,'固定参数',self.parameter_browser)
        self.button(toolbar,'预览组合',self.preview_scan)
        from official import templates
        self.template_paths={p.parent.name:p for p in templates()};self.template=tk.StringVar(value='reg01')
        self.input_more=action_menu(toolbar,[('加载模板',self.template_dialog),('附加文件',self.add_auxiliary),
                                             (None,None),('保存配置',self.save_scan_config),('载入配置',self.load_scan_config)],guard=self.guard)
        self.input_more.pack(side='left')
        self.fixed_hint=tk.StringVar(value='固定参数：无')
        fixed=ttk.Label(right,textvariable=self.fixed_hint,style='Hint.TLabel',wraplength=550);fixed.pack(anchor='w',pady=(8,3))
        Tooltip(fixed,lambda: '固定参数：'+(', '.join(f'{k}={v}' for k,v in self.fixed_parameters.items()) or '无')+'\n未设置的参数沿用输入。')
        self.aux_label=ttk.Label(right,text='附属输入：无',style='Hint.TLabel',wraplength=550);self.aux_label.pack(anchor='w',pady=(0,8))
        wrap=ttk.Frame(right);wrap.pack(fill='both',expand=True)
        self.input_text=tk.Text(wrap,wrap='none',font=('Consolas' if os.name=='nt' else 'DejaVu Sans Mono',-14),undo=True,padx=10,pady=8,borderwidth=0,highlightthickness=0,relief='flat')
        vs=ttk.Scrollbar(wrap,command=self.input_text.yview);hs=ttk.Scrollbar(wrap,orient='horizontal',command=self.input_text.xview)
        self.input_text.configure(yscrollcommand=vs.set,xscrollcommand=hs.set)
        vs.pack(side='right',fill='y');hs.pack(side='bottom',fill='x');self.input_text.pack(fill='both',expand=True)
        self.preset('em')

    def template_dialog(self):
        win=tk.Toplevel(self);win.title('加载模板');win.transient(self)
        frame=ttk.Frame(win,padding=16);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='GACODE 模板',style='Section.TLabel').pack(anchor='w',pady=(0,8))
        MenuSelect(frame,textvariable=self.template,values=list(self.template_paths),width=24).pack(fill='x')
        self.button(frame,'加载模板',lambda:(self.apply_template(),win.destroy()),True).pack(side='right',pady=(12,0))

    def show_axes(self):
        for i,axis in enumerate(self.axis_editors):
            axis['box'].pack_forget()
            if i<int(self.scan_dimensions.get()):axis['box'].pack(fill='x',pady=(6,8),before=self.axis_anchor)

    def add_linked(self,index,spec=None):
        axis=self.axis_editors[index]
        def remove():
            axis['linked'].remove(editor);editor.destroy()
            self._layout_linked(axis)
        editor=ValueEditor(axis['container'],self,'SCALE_TRAP',remove);editor.pack(fill='x',pady=(10,0));axis['linked'].append(editor)
        if spec:editor.load(spec)
        self._layout_linked(axis)
        return editor

    def _layout_linked(self,axis):
        # Tk retains a frame's last requested height after its final child is destroyed.
        # Keep empty containers out of the layout so the card and scroll region shrink.
        if axis['linked']:axis['container'].pack(fill='x',after=axis['main'])
        else:axis['container'].pack_forget()

    def scan_definition(self):
        axes=[]
        for axis in self.axis_editors[:int(self.scan_dimensions.get())]:
            item=axis['main'].definition();item['linked']=[v.definition() for v in axis['linked']];axes.append(item)
        return dict(ky=self.ky_editor.definition(),axes=axes,fixed=dict(self.fixed_parameters),scale_time_with_ky=self.scale_time.get())

    def restore_scan_definition(self,definition):
        if len(definition.get('axes',[]))>3:raise ValueError('最多 3 个独立参数轴')
        self.ky_editor.load(definition.get('ky',dict(mode='original')))
        for axis in self.axis_editors:
            for e in axis['linked']:e.destroy()
            axis['linked']=[]
            self._layout_linked(axis)
        for i,spec in enumerate(definition.get('axes',[])):
            self.axis_editors[i]['main'].load(spec)
            for link in spec.get('linked',[]):self.add_linked(i,link)
        self.scan_dimensions.set(str(len(definition.get('axes',[]))));self.show_axes()
        self.fixed_parameters=dict(definition.get('fixed',{}));self.scale_time.set(bool(definition.get('scale_time_with_ky',False)));self.update_fixed_hint()

    def update_fixed_hint(self):
        text=', '.join(f'{k}={v}' for k,v in self.fixed_parameters.items())
        self.fixed_hint.set('固定参数：'+(text if len(text)<160 else text[:155]+'…') if text else '固定参数：无')

    def parameter_browser(self,select=None):
        fields,source=self.parameter_source()
        win=tk.Toplevel(self);self.scan_parameter_window=win;win.title('选择扫描参数' if select else '固定参数');win.geometry('940x660');win.transient(self)
        body=ttk.Frame(win,padding=18);body.pack(fill='both',expand=True)
        search=tk.StringVar();group=tk.StringVar(value='全部参数')
        row=ttk.Frame(body);row.pack(fill='x',pady=(0,10))
        ttk.Label(row,text='搜索').pack(side='left',padx=(0,8))
        search_entry=ttk.Entry(row,textvariable=search);search_entry.pack(side='left',fill='x',expand=True,padx=(0,10))
        Tooltip(search_entry,'搜索参数名或中文含义。')
        MenuSelect(row,textvariable=group,values=list(sp.GROUPS),state='readonly',width=19).pack(side='left')
        table=self.table(body,['name','label','original','override'],[210,230,130,130],['参数','含义','输入 / 默认值','固定值'])
        for key in ('name','label'):table.column(key,anchor='w')
        for key in ('original','override'):table.column(key,anchor='e')
        Tooltip(table,'未设置的参数沿用输入；固定值不改写原始文件。')
        note=tk.StringVar(value='')
        ttk.Label(body,textvariable=note,wraplength=860,style='Hint.TLabel',justify='left').pack(anchor='w',pady=8)
        value=tk.StringVar();row=FlowRow(body);row.pack(fill='x')
        if not select:
            ttk.Label(row,text='固定值').pack(side='left',padx=(0,8))
            ttk.Entry(row,textvariable=value,width=18).pack(side='left',padx=(0,12))
        def refresh(*_):
            old=table.selection();table.delete(*table.get_children());query=search.get().lower()
            for name,spec in fields.items():
                searchable=name+' '+spec['label']+' '+self.i18n.tr(spec['label'])
                if sp.GROUPS[group.get()] not in ('all',spec['group']) or query not in searchable.lower():continue
                table.insert('','end',iid=name,values=[name,spec['label'],source[name],self.fixed_parameters.get(name,'沿用输入')])
            if old and table.exists(old[0]):table.selection_set(old[0])
        def chosen():
            ids=table.selection()
            if not ids:raise ValueError('请选择一个参数')
            return ids[0]
        def changed(*_):
            if not table.selection():return
            name=chosen();spec=fields[name];value.set(str(self.fixed_parameters.get(name,source[name])))
            detail='整数' if spec['kind']=='int' else '实数'
            help_text=spec.get('help',[])
            note.set(name+'：'+detail+('，大于零' if spec.get('positive') else '')+'\n'+('\n'.join([help_text[0],help_text[-1]]) if help_text else spec['label']))
        def apply():
            name=chosen()
            if select:select(name);win.destroy();return
            self.fixed_parameters[name]=sp.parameter_value(name,value.get(),fields);self.update_fixed_hint();refresh()
        def restore():
            self.fixed_parameters.pop(chosen(),None);self.update_fixed_hint();refresh()
        self.button(row,'选择参数' if select else '设为固定值',apply,True)
        if not select:self.button(row,'恢复输入值',restore)
        self.button(row,'关闭',win.destroy)
        table.bind('<<TreeviewSelect>>',changed);table.bind('<Double-1>',lambda _:self.guard(apply))
        search.trace_add('write',refresh);group.trace_add('write',refresh);refresh()

    def resolve_scan(self):
        return sp.resolve(parse_input(self.input_text.get('1.0','end')),sp.parser_defaults(parser_path()),self.scan_definition(),DIAG[self.diag.get()])

    def preview_scan(self):
        resolved=self.resolve_scan();points=resolved['points'];keys=list(dict.fromkeys(k for p in points for k in p))
        win=tk.Toplevel(self);self.scan_preview_window=win;win.title('扫描组合预览');win.geometry('1020x630');win.transient(self)
        frame=ttk.Frame(win,padding=18);frame.pack(fill='both',expand=True)
        heading=ttk.Frame(frame);heading.pack(fill='x',pady=(0,12))
        ttk.Label(heading,text=f"{len(points)} 个算例",style='Title.TLabel').pack(side='left')
        ttk.Label(heading,text=f"{len(resolved['definition']['axes'])} 个独立轴 + KY",style='Hint.TLabel').pack(side='right')
        table=self.table(frame,['i']+keys,[65]+[130]*len(keys),['序号']+keys)
        Tooltip(table,'联动参数按同一行配对。')
        for i,p in enumerate(points):table.insert('','end',values=[i+1]+[f'{p[k]:.10g}' for k in keys])
        def save():
            path=filedialog.asksaveasfilename(parent=win,defaultextension='.csv',filetypes=[('CSV','*.csv')])
            if path:
                with open(path,'w',encoding='utf-8-sig',newline='') as f:
                    writer=csv.DictWriter(f,fieldnames=keys);writer.writeheader();writer.writerows(points)
        row=FlowRow(frame);row.pack(fill='x',pady=(10,0));self.button(row,'导出 CSV',save);self.button(row,'关闭',win.destroy)

    def make_plan(self):
        self.resolve_scan()
        spec=dict(name=self.scan_vars['name'].get(),input=self.input_text.get('1.0','end'),scan=self.scan_definition(),diagnostics=DIAG[self.diag.get()],resources={k:v.get() for k,v in self.resource_vars.items()},auxiliary=dict(self.auxiliary))
        def done(m):
            self.set_resource_values(m['resources']);self.persist_resources()
            self.show_submit_queue();self.jobs.selection_set(m['id']);self.jobs.see(m['id']);self.show_project()
            self.status.set(f"已生成 {len(m['cases'])} 个独立算例；尚未提交")
        self.run('校验参数并生成扫描清单',lambda:plan(spec),done)

    def resource_values_changed(self,*_):
        if self._resource_save_after:self.after_cancel(self._resource_save_after)
        self._resource_save_after=self.after(400,self.persist_resources)

    def persist_resources(self):
        if self._resource_save_after:self.after_cancel(self._resource_save_after)
        self._resource_save_after=None
        try:save_resource_preferences({k:v.get() for k,v in self.resource_vars.items()})
        except ValueError:pass  # A partially typed number is not a saved configuration.

    def set_resource_values(self,values):
        for key,var in self.resource_vars.items():var.set(str(values[key]))
        self.persist_resources()

    def set_scan_input(self,text):
        parse_input(text);self.input_text.delete('1.0','end');self.input_text.insert('1.0',text)
        self.restore_scan_definition(dict(ky=dict(mode='original'),axes=[],fixed={}))

    def preset(self,mode):
        self.auxiliary={};self.aux_label.configure(text='附属输入：无')
        text=BASELINE.read_text(encoding='utf-8')
        if mode=='lowbeta':text=replace_input(text,dict(BETAE_UNIT=.0001,N_FIELD=3))
        if mode=='es':text=replace_input(text,dict(N_FIELD=1))
        self.set_scan_input(text)

    def load_input(self):
        path=filedialog.askopenfilename(parent=self,title='选择 input.cgyro',filetypes=[('CGYRO 输入','*cgyro*'),('所有文件','*')])
        if path:self.set_input_path(Path(path))

    def set_input_path(self,path):
        self.set_scan_input(path.read_text(encoding='utf-8'))
        self.auxiliary={p.name:str(p) for p in path.parent.glob('input.*') if p.is_file() and p.name not in ('input.cgyro','input.cgyro.gen')}
        self.aux_label.configure(text='附属输入：'+(', '.join(self.auxiliary) or '无'))

    def apply_template(self):
        path=self.template_paths[self.template.get()];self.set_input_path(path);self.scan_vars['name'].set('CGYRO_'+path.parent.name)

    def add_auxiliary(self):
        for file in filedialog.askopenfilenames(parent=self,title='选择 input.gacode 等附属输入文件'):
            p=Path(file);self.auxiliary[p.name]=str(p)
        self.aux_label.configure(text='附属输入：'+(', '.join(self.auxiliary) or '无'))

    def save_scan_config(self):
        self.resolve_scan()
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.json',filetypes=[('扫描配置','*.json')])
        if path:Path(path).write_text(json.dumps(dict(schema=1,type='cgyro-linear-scan',name=self.scan_vars['name'].get(),input=self.input_text.get('1.0','end'),scan=self.scan_definition(),diagnostics=self.diag.get(),resources={k:v.get() for k,v in self.resource_vars.items()}),ensure_ascii=False,indent=2),encoding='utf-8')

    def load_scan_config(self):
        path=filedialog.askopenfilename(parent=self,filetypes=[('扫描配置','*.json')])
        if not path:return
        data=json.loads(Path(path).read_text(encoding='utf-8'))
        if data.get('type')!='cgyro-linear-scan' or data.get('schema')!=1:raise ValueError('不是受支持的扫描配置')
        sp.resolve(parse_input(data['input']),sp.parser_defaults(parser_path()),data['scan'],DIAG[data['diagnostics']])
        self.set_scan_input(data['input']);self.auxiliary={};self.aux_label.configure(text='附属输入：无（剖面文件需重新附加）')
        self.scan_vars['name'].set(data['name']);self.diag.set(data['diagnostics']);self.restore_scan_definition(data['scan'])
        self.set_resource_values(dict({k:v.get() for k,v in self.resource_vars.items()},**data.get('resources',{})))
