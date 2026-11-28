"""Read-only dependency check; does not connect to or submit on a cluster."""
import importlib
import json
import platform
import re
import sys
from tk_runtime import prepare_tk_runtime
prepare_tk_runtime()

def check():
    result={'os':platform.system(),'python':platform.python_version(),'supported_python':sys.version_info>=(3,10),'modules':{}}
    for name in ['tkinter','numpy','scipy','matplotlib','fitz','PIL']:
        try:
            m=importlib.import_module(name)
            result['modules'][name]={'ok':True,'version':str(getattr(m,'__version__',getattr(m,'TkVersion','installed')))}
        except ImportError as e:result['modules'][name]={'ok':False,'error':str(e)}
    for name,minimum in {'numpy':(1,26),'scipy':(1,14,1),'matplotlib':(3,9,2),'fitz':(1,24),'PIL':(10,)}.items():
        item=result['modules'][name]
        if item['ok']:
            version=tuple(int(v) for v in re.findall(r'\d+',item['version'])[:3])
            if version<minimum:item.update(ok=False,error='Requires '+'.'.join(map(str,minimum))+' or newer')
    if result['modules']['matplotlib']['ok']:
        from ui_fonts import _register_matplotlib_gui_fonts
        _register_matplotlib_gui_fonts()
        from matplotlib.font_manager import fontManager
        names={f.name for f in fontManager.ttflist}
        result['chinese_fonts']=sorted(names.intersection({'Noto Sans CJK SC','Noto Sans SC','Microsoft YaHei','WenQuanYi Micro Hei','SimHei'}))
    if '--gui' in sys.argv and result['modules']['tkinter']['ok']:
        try:
            import tkinter as tk
            from tkinter import font
            from ui_fonts import gui_font_family
            root=tk.Tk();root.withdraw()
            try:
                family,cjk=gui_font_family(root)
                sample=font.Font(root=root,family=family,size=10)
                width=sample.measure('中');escaped=sample.measure(r'\u4e2d')
                ok=cjk and width>0 and width<escaped/2
                result['gui']={'ok':ok,'font':family,'chinese_width':width,'escaped_width':escaped,'tk':root.tk.call('package','provide','Tk')}
            finally:root.destroy()
        except Exception as e:result['gui']={'ok':False,'error':str(e)}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['supported_python'] and all(m['ok'] for m in result['modules'].values()) and result.get('gui',{'ok':True})['ok'] else 1

if __name__=='__main__':sys.exit(check())
