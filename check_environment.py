"""Read-only dependency check; does not connect to or submit on a cluster."""
import importlib
import json
import platform
import re
import sys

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
        from matplotlib.font_manager import fontManager
        names={f.name for f in fontManager.ttflist}
        result['chinese_fonts']=sorted(names.intersection({'Noto Sans CJK SC','Noto Sans SC','Microsoft YaHei','WenQuanYi Micro Hei','SimHei'}))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['supported_python'] and all(m['ok'] for m in result['modules'].values()) else 1

if __name__=='__main__':sys.exit(check())
