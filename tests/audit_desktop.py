"""Audit actual Tk rendering, every tab at two sizes, H actions and export.

Run against a real DISPLAY. Xwd screenshots are pixels from the X server,
not reconstructed mockups. No cluster submission occurs.
"""
import argparse,json,os,shutil,struct,subprocess,sys,time,traceback
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop import Workbench
from tkinter import font,ttk
from ui_layout import ScrollFrame
import numpy as np
from PIL import Image


def snapshot(app,path):
    raw=path.with_suffix('.xwd')
    app.deiconify();app.lift();app.update();time.sleep(.15)
    for attempt in range(3):
        result=subprocess.run(['xwd','-silent','-id',str(app.winfo_id()),'-out',str(raw)],capture_output=True,timeout=15)
        if result.returncode==0:break
        app.update();time.sleep(.2)
    if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace'))
    data=raw.read_bytes();h=struct.unpack('>25I',data[:100])
    start=h[0]+12*h[19];w,height=h[4:6];bpp=h[11];stride=h[12]
    assert h[2]==2 and bpp in (24,32),h
    rows=np.frombuffer(data,dtype=np.uint8,offset=start,count=height*stride).reshape(height,stride)
    pixels=rows[:,:w*(bpp//8)].reshape(height,w,bpp//8).astype(np.uint32)
    shifts=range(0,bpp,8) if h[7]==0 else range(bpp-8,-1,-8)
    value=sum(pixels[:,:,k]<<shift for k,shift in enumerate(shifts))
    channels=[]
    for mask in h[14:17]:
        shift=(mask & -mask).bit_length()-1
        channels.append(((value & mask)>>shift)*255/(mask>>shift))
    Image.fromarray(np.stack(channels,axis=-1).astype(np.uint8)).save(path)
    raw.unlink()


def descendants(widget):
    for child in widget.winfo_children():
        yield child;yield from descendants(child)


def settle(app,timeout=20):
    stop=time.monotonic()+timeout
    for _ in range(5):app.update();time.sleep(.03)
    while app.busy:
        assert time.monotonic()<stop,'background task timeout'
        app.update();time.sleep(.03)
    for _ in range(3):app.update();time.sleep(.03)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);ap.add_argument('--fixture',type=Path);ap.add_argument('--screenshots',action='store_true')
    args=ap.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    errors=[];issues=[];app=Workbench()
    app.report_callback_exception=lambda *exc:errors.append(''.join(traceback.format_exception(*exc)))
    report={'tabs':[],'sizes':[],'exports':False,'scale':app.ui_scale}
    try:
        settle(app)
        ft=font.Font(root=app,family=app.family,size=10)
        report['font']=app.family;report['cjk']=app.cjk
        report['glyph_width']=ft.measure('中');report['escape_width']=ft.measure(r'\u4e2d')
        assert app.cjk and 0<report['glyph_width']<report['escape_width']/2,'Chinese glyph not rendered'
        if args.fixture:
            h=app.h_explorer;h.source.set(str(args.fixture));h.inspect();settle(app)
            h.species.set(str(h.info['species'][0]));h.pixels.set('256')
            buttons=[w for w in descendants(app.h_tab) if isinstance(w,ttk.Button) and w.cget('text')=='读取切片并绘图']
            with patch('desktop.messagebox.showerror',side_effect=lambda title,msg,**kw:errors.append(title+': '+msg)):
                buttons[0].invoke();settle(app)
            assert h.fig is not None and h.canvas is not None
            for suffix in ['.pdf','.png']:
                with patch('hview.filedialog.asksaveasfilename',return_value=str(out/('H-preview'+suffix))):h.export_figure()
            with patch('hview.filedialog.asksaveasfilename',return_value=str(out/'slice.npz')):h.export_data()
            with patch('desktop.filedialog.asksaveasfilename',return_value=str(out/'workspace.json')):app.save_workspace()
            app.restore_workspace(json.loads((out/'workspace.json').read_text()));settle(app)
            app.show_pdf(out/'H-preview.pdf');app.tabs.select(app.pdf_tab);settle(app);app.render_pdf();settle(app)
            assert app.preview_image.width()>100
            report['exports']=all((out/name).stat().st_size>100 for name in ['H-preview.pdf','H-preview.png','slice.npz','workspace.json'])
        for size in ['1280x900','1120x760']:
            app.geometry(size+'+20+20');settle(app);report['sizes'].append([app.winfo_width(),app.winfo_height()])
            for i,tab in enumerate(app.tabs.tabs()):
                app.tabs.select(tab);settle(app)
                page=app.nametowidget(tab);label=app.tabs.tab(tab,'text')
                if label not in report['tabs']:report['tabs'].append(label)
                for view in [w for w in descendants(page) if isinstance(w,ScrollFrame)]:
                    if view.winfo_width()<200:issues.append([size,label,'collapsed form',view.winfo_width()])
                    for control in descendants(view.body):
                        if isinstance(control,(ttk.Entry,ttk.Combobox)) and control.winfo_width()<65:
                            issues.append([size,label,'narrow input',control.winfo_width()])
                for w in descendants(page):
                    if not isinstance(w,(ttk.Button,ttk.Checkbutton,ttk.Combobox,ttk.Entry)):continue
                    p=w;scroll=False
                    while p is not app:
                        if isinstance(p,ScrollFrame):scroll=True;break
                        p=p.master
                    if scroll:continue
                    if not w.winfo_ismapped():issues.append([size,label,'hidden',str(w)]);continue
                    x,y=w.winfo_rootx()-app.winfo_rootx(),w.winfo_rooty()-app.winfo_rooty()
                    if x<0 or y<0 or x+w.winfo_width()>app.winfo_width()+2 or y+w.winfo_height()>app.winfo_height()+2:
                        issues.append([size,label,'outside',str(w),x,y,w.winfo_width(),w.winfo_height()])
                if args.screenshots:snapshot(app,out/(size+'-'+str(i+1)+'.png'))
                for view in [w for w in descendants(page) if isinstance(w,ScrollFrame)]:
                    view.canvas.yview_moveto(1);settle(app)
                    if view.canvas.yview()[1]<.999:issues.append([size,label,'scroll cannot reach bottom'])
                    view.canvas.yview_moveto(0)
        report['callbacks']=errors;report['layout_issues']=issues
        (out/'display-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=False))
        assert not errors,errors
        assert not issues,issues
    finally:app.close()


if __name__=='__main__':main()
