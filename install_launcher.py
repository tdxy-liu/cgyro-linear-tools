"""Run explicitly on Linux to add the application to the user's application menu."""
from pathlib import Path
import os

if __name__=='__main__':
    if os.name=='nt':raise SystemExit('This installer is for Linux application menus.')
    here=Path(__file__).resolve().parent
    def quote(s):return '"'+str(s).replace('\\','\\\\').replace('"','\\"').replace('`','\\`').replace('$','\\$').replace('%','%%')+'"'
    target=Path.home()/'.local/share/applications/cgyro-linear-workbench.desktop'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text('[Desktop Entry]\nType=Application\nName=CGYRO Linear Workbench\nName[zh_CN]=CGYRO 线性工作台\nComment=Linear scans and velocity-space diagnostics\nExec=bash '+quote(here/'start_linux.sh')+'\nTerminal=false\nCategories=Science;Education;\n',encoding='utf-8')
    print(target)
