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
            app.tabs.select(app.pdf_tab);app.show_pdf(pdf);app.update();app.render_pdf();app.update()
            assert app.preview_image.width()>100
        print(json.dumps(dict(tabs=[app.tabs.tab(t,'text') for t in app.tabs.tabs()],font=app.family,official_plots=len(app.official_plots.get_children()),templates=len(app.template_paths),pdf_preview=bool(pdf)),ensure_ascii=False))
    finally:app.close()

if __name__=='__main__':main()
