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
    from audit_workflow import main as workflow_audit
    workflow_audit()


if __name__=='__main__':main()
