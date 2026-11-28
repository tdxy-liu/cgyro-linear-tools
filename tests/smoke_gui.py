"""Exercise desktop construction and embedded PDF renderer on a real DISPLAY."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop import Workbench
from core import DATA

def main():
    app=Workbench();app.update()
    try:
        for tab in app.tabs.tabs():
            app.tabs.select(tab);app.update()
        pdf=next((DATA/'reports').glob('*/report.pdf'),None)
        if pdf:
            app.tabs.select(app.export_page);app.export_preview.open(pdf);app.update();app.export_preview.render();app.update()
            assert app.export_preview.image.width()>100
        assert len(app.tabs.tabs())==3
        print(json.dumps(dict(tabs=[app.tabs.tab(t,'text') for t in app.tabs.tabs()],font=app.family,linear_diagnostics=len(app.plot_choices),templates=len(app.template_paths),pdf_preview=bool(pdf)),ensure_ascii=False))
    finally:app.close()

if __name__=='__main__':main()
