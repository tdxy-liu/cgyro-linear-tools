"""Local scrolling and wrapping actions, following the nonlinear desktop tool."""
import tkinter as tk
import os
import sys
from tkinter import ttk


def fit_window(root):
    # Remote X servers can report 200+ DPI for ordinary pixel-sized desktops.
    # Set the scale before creating any fonts/widgets; allow an explicit override.
    native=float(root.tk.call('tk','scaling'))
    requested=os.environ.get('CGYRO_UI_SCALE')
    scale=float(requested) if requested else (min(native,1.5) if sys.platform.startswith('linux') else native)
    if not 0.75<=scale<=4:raise ValueError('CGYRO_UI_SCALE must be between 0.75 and 4')
    root.tk.call('tk','scaling',scale)
    root.ui_scale={'native':native,'effective':float(root.tk.call('tk','scaling'))}
    width=min(1460,max(800,root.winfo_screenwidth()-80))
    height=min(960,max(560,root.winfo_screenheight()-100))
    root.geometry(f'{width}x{height}')
    root.minsize(min(1024,width),min(680,height))


def split_size(pane,initial,left_min=320,right_min=350):
    initialized=False
    def resize(event=None):
        nonlocal initialized
        width=pane.winfo_width()
        if width<left_min+right_min:return
        position=pane.sashpos(0) if initialized else initial
        pane.sashpos(0,max(left_min,min(position,width-right_min)))
        initialized=True
    pane.bind('<Configure>',resize,add='+')
    pane.bind('<Map>',lambda e:pane.after_idle(resize),add='+')


def _theme_background(widget, fallback='#fcfcfd'):
    top=widget.winfo_toplevel()
    theme=getattr(top,'_cgyro_theme',None)
    if isinstance(theme,dict) and theme.get('background'):
        return theme['background']
    return ttk.Style(widget).lookup('.','background') or fallback


class ThinSeparator(tk.Canvas):
    """A 0.5 logical-pixel divider instead of Tk's beveled separator."""
    def __init__(self,parent,orient='horizontal',**kwargs):
        self.orient=orient
        super().__init__(parent,height=1,width=1,highlightthickness=0,borderwidth=0,
                         background=_theme_background(parent),takefocus=False,**kwargs)
        self.bind('<Configure>',self.draw)

    def draw(self,event=None):
        from ui_theme import HAIRLINE,THEMES
        p=getattr(self._root(),'_cgyro_theme',{}).get('palette',THEMES['light'])
        self.delete('all')
        points=(0,0.5,self.winfo_width(),0.5) if self.orient=='horizontal' else (0.5,0,0.5,self.winfo_height())
        self.create_line(*points,fill=p['border_subtle'],width=HAIRLINE)


class Tooltip:
    """On-demand help, also accessible from keyboard focus. No animation."""
    def __init__(self,widget,text):
        self.widget,self.text,self.window,self.pending=widget,text,None,None
        for event in ('<Enter>','<FocusIn>'):widget.bind(event,self.schedule,add='+')
        for event in ('<Leave>','<FocusOut>','<ButtonPress>','<Destroy>'):widget.bind(event,self.hide,add='+')

    def schedule(self,event=None):
        self.hide()
        self.pending=self.widget.after(600,self.show)

    def hide(self,event=None):
        if self.pending:self.widget.after_cancel(self.pending);self.pending=None
        if self.window:self.window.destroy();self.window=None

    def show(self):
        self.pending=None
        if not self.widget.winfo_exists():return
        text=self.text() if callable(self.text) else self.text
        if not text:return
        from ui_theme import THEMES,FONT_SMALL
        p=getattr(self.widget._root(),'_cgyro_theme',{}).get('palette',THEMES['light'])
        self.window=win=tk.Toplevel(self.widget);win.overrideredirect(True)
        label=tk.Label(win,text=text,justify='left',wraplength=380,padx=10,pady=8,
                       background=p['surface_alt'],foreground=p['fg'],borderwidth=0,
                       font=(font_family(self.widget),FONT_SMALL))
        label.pack();win.update_idletasks()
        x=min(self.widget.winfo_rootx(),self.widget.winfo_screenwidth()-win.winfo_reqwidth()-12)
        y=min(self.widget.winfo_rooty()+self.widget.winfo_height()+4,self.widget.winfo_screenheight()-win.winfo_reqheight()-12)
        win.geometry(f'+{max(0,x)}+{max(0,y)}')


def font_family(widget):
    from tkinter import font
    return font.nametofont('TkDefaultFont',root=widget).actual('family')


class ScrollFrame(ttk.Frame):
    """A form scrolls locally; it never steals wheel input from plot canvases."""
    def __init__(self,parent,width=None):
        super().__init__(parent,width=width or 1)
        bg=_theme_background(self)
        self.canvas=tk.Canvas(self,highlightthickness=0,borderwidth=0,background=bg,width=width or 1)
        self.bar=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side='left',fill='both',expand=True);self.bar.pack(side='right',fill='y')
        self.body=ttk.Frame(self.canvas,padding=(6,6,12,6))
        self.window=self.canvas.create_window((0,0),window=self.body,anchor='nw')
        self.canvas.bind('<Configure>',self.resize)
        self.body.bind('<Configure>',self.content_changed)
        self.tag='LocalScroll'+str(id(self))
        for sequence in ('<MouseWheel>','<Button-4>','<Button-5>'):
            self.bind_class(self.tag,sequence,self.scroll)
        self.bind('<Destroy>',self.cleanup,add='+')

    def sync_theme(self,bg=None):
        self.canvas.configure(background=bg or _theme_background(self))

    def cleanup(self,event):
        if event.widget is self:
            for sequence in ('<MouseWheel>','<Button-4>','<Button-5>'):self.unbind_class(self.tag,sequence)

    def resize(self,event):
        self.canvas.itemconfigure(self.window,width=event.width)
        self.content_changed()

    def content_changed(self,event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))
        def attach(widget):
            if isinstance(widget,(tk.Text,tk.Canvas,ttk.Treeview)):return
            tags=widget.bindtags()
            if self.tag not in tags:widget.bindtags((tags[0],self.tag,*tags[1:]))
            for child in widget.winfo_children():attach(child)
        attach(self.body)

    def scroll(self,event):
        if self.canvas.yview()!=(0.,1.):
            up=getattr(event,'num',None)==4 or getattr(event,'delta',0)>0
            self.canvas.yview_scroll(-2 if up else 2,'units')
        return 'break'


class FlowRow(ttk.Frame):
    """Wrap complete action buttons without changing callbacks or state."""
    def __init__(self,parent,**kwargs):
        super().__init__(parent,**kwargs)
        self.pending=None
        self.bind('<Configure>',self.schedule)
        self.bind('<Map>',self.schedule)
        self._language_binding=self._root().bind('<<LanguageChanged>>',self.schedule,add='+')
        self.bind('<Destroy>',self._release_language_binding,add='+')
        self.schedule()

    def _release_language_binding(self,event):
        if event.widget is self:
            self._root().unbind('<<LanguageChanged>>',self._language_binding)
            if self.pending is not None:self.after_cancel(self.pending)

    def schedule(self,event=None):
        if self.pending is None:self.pending=self.after_idle(self.layout)

    def layout(self):
        self.pending=None
        if not self.winfo_exists() or self.winfo_width()<20:return
        width=self.winfo_width();x=y=row_height=0
        for child in self.winfo_children():
            w=min(width,child.winfo_reqwidth());h=child.winfo_reqheight()
            if x and x+w>width:x=0;y+=row_height+6;row_height=0
            child.pack_forget();child.place(x=x,y=y,width=w,height=h)
            x+=w+8;row_height=max(row_height,h)
        height=y+row_height
        if height and int(str(self.cget('height')))!=height:self.configure(height=height)
            
