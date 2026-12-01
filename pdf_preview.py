"""Zoomable PDF preview; view changes never alter the generated figure."""
import math
import tkinter as tk
from tkinter import ttk
from ui_layout import FlowRow, Tooltip


class PDFPreview(ttk.Frame):
    MAX_PIXELS = 16_000_000

    def __init__(self, parent, detached=False):
        super().__init__(parent, style='Card.TFrame')
        self.doc = None
        self.path = None
        self.page = 0
        self.pending = None
        self.image = None
        self.scale = None  # None follows the viewport size.
        self.render_scale = 1.
        self.window = None
        self.palette = parent.winfo_toplevel()._cgyro_theme['palette']
        area = ttk.Frame(self)
        area.pack(fill='both', expand=True)
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(area, background=self.palette.get('page', self.palette['surface']),
                                highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        ybar = ttk.Scrollbar(area, command=self.canvas.yview)
        xbar = ttk.Scrollbar(area, orient='horizontal', command=self.canvas.xview)
        ybar.grid(row=0, column=1, sticky='ns')
        xbar.grid(row=1, column=0, sticky='ew')
        self.canvas.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        nav = FlowRow(self)
        nav.pack(fill='x', pady=(6, 0))
        ttk.Button(nav, text='‹', width=3, command=lambda: self.turn(-1)).pack(side='left')
        self.caption = tk.StringVar(value='预览')
        ttk.Label(nav, textvariable=self.caption, width=8).pack(side='left', padx=8)
        ttk.Button(nav, text='›', width=3, command=lambda: self.turn(1)).pack(side='left')
        for text, command in [('缩小', lambda: self.zoom(1/1.25)), ('放大', lambda: self.zoom(1.25)),
                              ('适应窗口', self.fit)]:
            ttk.Button(nav, text=text, command=command).pack(side='left', padx=(6, 0))
        self.percent = tk.StringVar(value='')
        ttk.Label(nav, textvariable=self.percent, width=6).pack(side='left', padx=8)
        if not detached:
            ttk.Button(nav, text='大图窗口', command=self.enlarge).pack(side='left')
            self.canvas.bind('<Double-Button-1>', lambda _: self.enlarge())
        Tooltip(self.canvas, 'Ctrl + 滚轮缩放，拖动图像平移')
        self.canvas.bind('<Configure>', self.resize)
        self.canvas.bind('<ButtonPress-1>', lambda e: self.canvas.scan_mark(e.x, e.y))
        self.canvas.bind('<B1-Motion>', lambda e: self.canvas.scan_dragto(e.x, e.y, gain=1))
        for sequence in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.canvas.bind(sequence, self.wheel)
        self.bind('<Destroy>', lambda e: self.close() if e.widget is self else None)

    def open(self, path, page=0):
        import fitz
        doc = fitz.open(path)
        if not len(doc):
            doc.close()
            raise ValueError('PDF 没有可显示的页面')
        self.close()
        self.path = str(path)
        self.doc = doc
        self.page = max(0, min(int(page), len(doc)-1))
        self.fit()

    def close(self):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        self.image = None

    def resize(self, event=None):
        if self.pending:
            self.after_cancel(self.pending)
        self.pending = self.after(100, self.render)

    def turn(self, delta):
        if self.doc is not None:
            self.page = max(0, min(len(self.doc)-1, self.page+delta))
            self.render(reset=True)

    def fit(self):
        self.scale = None
        self.render(reset=True)

    def zoom(self, factor):
        if self.doc is None:
            return
        p = self.doc[self.page]
        maximum = min(8., math.sqrt(self.MAX_PIXELS/(p.rect.width*p.rect.height)))
        self.scale = min(maximum, max(.05, self.render_scale*factor))
        self.render()

    def wheel(self, event):
        direction = 1 if getattr(event, 'num', 0) == 4 or getattr(event, 'delta', 0) > 0 else -1
        if event.state & 4:
            self.zoom(1.25 if direction > 0 else 1/1.25)
        else:
            scroll = self.canvas.xview_scroll if event.state & 1 else self.canvas.yview_scroll
            scroll(-direction*3, 'units')
        return 'break'

    def render(self, reset=False):
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        center = [(a+b)/2 for a,b in (self.canvas.xview(), self.canvas.yview())]
        self.canvas.delete('all')
        w, h = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        if self.doc is None:
            self.canvas.create_text(w/2, h/2, text='尚未绘制图像', fill=self.palette['muted'])
            return
        if w < 50 or h < 50:
            return
        import fitz
        from PIL import Image, ImageTk
        p = self.doc[self.page]
        scale = self.scale if self.scale is not None else min((w-24)/p.rect.width, (h-24)/p.rect.height)
        # Bound raster memory independently of the PDF page size and window DPI.
        scale = min(scale, math.sqrt(self.MAX_PIXELS/(p.rect.width*p.rect.height)))
        pix = p.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        self.render_scale = scale
        self.image = ImageTk.PhotoImage(Image.frombytes('RGB', (pix.width, pix.height), pix.samples), master=self)
        width, height = max(w, pix.width+24), max(h, pix.height+24)
        self.canvas.configure(scrollregion=(0, 0, width, height))
        self.canvas.create_image(width/2, height/2, image=self.image)
        self.canvas.xview_moveto(0 if reset else max(0, center[0]-w/width/2))
        self.canvas.yview_moveto(0 if reset else max(0, center[1]-h/height/2))
        self.caption.set(f'{self.page+1} / {len(self.doc)}')
        self.percent.set(f'{scale*100:.0f}%')

    def enlarge(self):
        if self.doc is None:
            return
        if self.window is not None and self.window.winfo_exists():
            self.window.preview.open(self.path, self.page)
            self.window.lift()
            return
        owner = self.winfo_toplevel()
        win = tk.Toplevel(owner)
        win._cgyro_theme = owner._cgyro_theme
        win.family = getattr(owner, 'family', 'sans-serif')
        win.title('图像预览')
        win.geometry(f'{min(1400,win.winfo_screenwidth()-80)}x{min(1000,win.winfo_screenheight()-100)}')
        win.minsize(600, 400)
        win.bind('<Escape>', lambda _: win.destroy())
        win.preview = PDFPreview(win, detached=True)
        win.preview.pack(fill='both', expand=True, padx=12, pady=12)
        win.preview.open(self.path, self.page)
        self.window = win
