"""Flat desktop theme using Radix Colors' semantic scale.

Slate 1–2: surfaces; 3–5: controls; 6–8: dividers/focus;
Blue 9–10: actions; 11–12: text. No plot/data colors live here.
Source: https://github.com/radix-ui/colors (MIT, bundled notice).
"""
import os
from tkinter import ttk, font

FONT_SMALL = -12
FONT_BODY = -14
FONT_TITLE = -18
HAIRLINE = 0.5

SCALES = {
    'light': {
        'slate': ('#fcfcfd','#f9f9fb','#f0f0f3','#e8e8ec','#e0e1e6','#d9d9e0',
                  '#cdced6','#b9bbc6','#8b8d98','#80838d','#60646c','#1c2024'),
        'blue': ('#fbfdff','#f4faff','#e6f4fe','#d5efff','#c2e5ff','#acd8fc',
                 '#8ec8f6','#5eb1ef','#0090ff','#0588f0','#0d74ce','#113264'),
    },
    'dark': {
        'slate': ('#111113','#18191b','#212225','#272a2d','#2e3135','#363a3f',
                  '#43484e','#5a6169','#696e77','#777b84','#b0b4ba','#edeef0'),
        'blue': ('#0d1520','#111927','#0d2847','#003362','#004074','#104d87',
                 '#205d9e','#2870bd','#0090ff','#3b9eff','#70b8ff','#c2e6ff'),
    },
}


def palette(mode):
    s, b = SCALES[mode]['slate'], SCALES[mode]['blue']
    return dict(bg=s[0], surface=s[1], surface_alt=s[2], surface_hover=s[3],
                surface_active=s[4], fg=s[11], fg_secondary=s[11], muted=s[10],
                border=s[6], border_subtle=s[5], border_strong=s[7],
                accent=b[8], accent_hover=b[9], accent_pressed=b[9],
                accent_dark=b[10], accent_soft=b[2], select_bg=b[8],
                select_fg='#ffffff', tree_select_bg=b[4], tree_select_fg=b[11],
                disabled_bg=s[2], disabled_fg=s[8], trough=s[2],
                scroll_thumb=s[6], scroll_hover=s[7], scroll_pressed=s[8])


THEMES = {mode: palette(mode) for mode in SCALES}


def _indicators(root, style, p):
    """Antialiased 0.5 px outlines; avoid platform-dependent checkmark glyphs."""
    from PIL import Image, ImageDraw, ImageTk
    images = []
    for kind in ('Check', 'Radio'):
        variants = {}
        for state in ('normal', 'selected', 'disabled', 'disabled_selected'):
            scale, size = 4, 16
            im = Image.new('RGB', (size*scale, size*scale), p['bg'])
            draw = ImageDraw.Draw(im)
            selected = 'selected' in state
            disabled = 'disabled' in state
            fill = p['disabled_bg'] if disabled else p['accent'] if selected else p['surface_alt']
            outline = p['disabled_fg'] if disabled else p['accent'] if selected else p['border_strong']
            box = (2*scale, 2*scale, 14*scale, 14*scale)
            shape = draw.rectangle if kind == 'Check' else draw.ellipse
            shape(box, fill=fill, outline=outline, width=int(HAIRLINE*scale))
            if selected:
                ink = p['disabled_fg'] if disabled else p['select_fg']
                if kind == 'Check':
                    draw.line([(4*scale,8*scale),(7*scale,11*scale),(12*scale,5*scale)], fill=ink, width=scale+1)
                else:
                    draw.ellipse((6*scale,6*scale,10*scale,10*scale), fill=ink)
            photo = ImageTk.PhotoImage(im.resize((size,size),Image.Resampling.LANCZOS), master=root)
            images.append(photo); variants[state] = photo
        name = f'Flat.{kind}.indicator'
        if name not in style.element_names():
            style.element_create(name, 'image', variants['normal'],
                                 ('disabled','selected',variants['disabled_selected']),
                                 ('disabled',variants['disabled']), ('selected',variants['selected']), width=20, sticky='w')
        widget = 'Checkbutton' if kind == 'Check' else 'Radiobutton'
        style.layout('T'+widget, [(widget+'.padding', {'sticky':'nswe','children':[
            (name, {'side':'left','sticky':'w'}),
            (widget+'.label', {'side':'left','sticky':'nswe'})]})])
    root._indicator_images = images


def configure_theme(root, family, mode=None):
    key = str(mode or os.environ.get('CGYRO_UI_THEME','light')).lower().strip()
    mode = key if key in THEMES else 'light'
    p = THEMES[mode]
    root.configure(background=p['bg'])
    root.option_add('*background',p['bg'])
    for name in font.names(root):
        if name.startswith('Tk'):
            args = dict(size=FONT_SMALL if 'Tooltip' in name else FONT_BODY)
            if name != 'TkFixedFont': args['family'] = family
            font.nametofont(name,root=root).configure(**args)
    for widget in ('Listbox','Text','Menu'):
        for option, value in dict(background=p['surface'],foreground=p['fg'],
                selectBackground=p['select_bg'], selectForeground=p['select_fg'],
                activeBackground=p['accent_soft'], activeForeground=p['accent_dark'],
                highlightThickness=0, borderWidth=0, relief='flat').items():
            root.option_add(f'*{widget}.{option}', value)
    root.option_add('*Text.insertBackground',p['fg'])
    root.option_add('*Listbox.activestyle','none')
    for option, value in dict(background=p['surface_alt'],foreground=p['fg'],
            selectBackground=p['tree_select_bg'],selectForeground=p['tree_select_fg'],
            borderWidth=0,relief='flat',font='TkDefaultFont').items():
        root.option_add('*TCombobox*Listbox.'+option,value)
    style = ttk.Style(root)
    if 'clam' in style.theme_names(): style.theme_use('clam')
    style.configure('.',font=(family,FONT_BODY),background=p['bg'],foreground=p['fg'],
                    borderwidth=0,relief='flat',bordercolor=p['bg'],lightcolor=p['bg'],darkcolor=p['bg'],
                    fieldbackground=p['surface_alt'],troughcolor=p['trough'],focuscolor=p['accent_soft'])
    for name in ('TFrame','Card.TFrame'): style.configure(name,background=p['bg'])
    for name in ('TLabel','Card.TLabel'): style.configure(name,background=p['bg'],foreground=p['fg'])
    for name in ('Title.TLabel','PageTitle.TLabel'):
        style.configure(name,font=(family,FONT_TITLE,'bold'),foreground=p['fg'])
    for name in ('Section.TLabel','SectionLabel.TLabel'):
        style.configure(name,font=(family,FONT_BODY,'bold'),foreground=p['fg'])
    style.configure('Hint.TLabel',font=(family,FONT_SMALL),foreground=p['muted'])
    for name in ('TEntry','TCombobox','TSpinbox'):
        style.configure(name,padding=(9,6),borderwidth=0,relief='flat',
                        background=p['surface_alt'],fieldbackground=p['surface_alt'],
                        lightcolor=p['surface_alt'],darkcolor=p['surface_alt'],bordercolor=p['surface_alt'],
                        foreground=p['fg'],insertcolor=p['fg'],arrowsize=12,arrowcolor=p['muted'],
                        selectbackground=p['select_bg'],selectforeground=p['select_fg'])
        style.map(name,fieldbackground=[('disabled',p['disabled_bg']),('focus',p['accent_soft'])],
                  background=[('active',p['surface_hover'])],foreground=[('disabled',p['disabled_fg'])],
                  bordercolor=[('focus',p['accent_soft'])],lightcolor=[('focus',p['accent_soft'])],
                  darkcolor=[('focus',p['accent_soft'])],arrowcolor=[('disabled',p['disabled_fg'])])
    for name in ('TButton','Compact.TButton','Accent.TButton','Toolbutton','PrimaryNav.Toolbutton'):
        primary = name == 'Accent.TButton'
        bg = p['accent'] if primary else p['surface_alt']
        fg = p['select_fg'] if primary else p['fg']
        style.configure(name,font=(family,FONT_BODY,'bold' if primary or 'Toolbutton' in name else 'normal'),
                        background=bg,foreground=fg,borderwidth=0,relief='flat',
                        bordercolor=bg,lightcolor=bg,darkcolor=bg,focuscolor=bg,
                        padding=(10,6) if name=='Compact.TButton' else (14,7))
        style.map(name,background=[('disabled',p['disabled_bg']),('selected',p['accent']),
                                  ('pressed',p['accent_pressed'] if primary else p['surface_active']),
                                  ('active',p['accent_hover'] if primary else p['surface_hover']),
                                  ('focus',p['accent_hover'] if primary else p['accent_soft'])],
                  foreground=[('disabled',p['disabled_fg']),('selected',p['select_fg'])])
    style.configure('PrimaryNav.Toolbutton',padding=(22,8))
    # No native beveled border/focus rectangle; focus is shown through a surface change.
    for name, element in [('TButton','Button'),('Toolbutton','Toolbutton'),('PrimaryNav.Toolbutton','Toolbutton')]:
        style.layout(name,[(element+'.padding',{'sticky':'nswe','children':[(element+'.label',{'sticky':'nswe'})]})])
    for name in ('TCheckbutton','TRadiobutton'):
        style.configure(name,padding=(0,5),background=p['bg'],foreground=p['fg'])
        style.map(name,background=[('active',p['surface_alt']),('focus',p['accent_soft'])],
                  foreground=[('disabled',p['disabled_fg'])])
    _indicators(root,style,p)
    style.configure('TNotebook',borderwidth=0,tabmargins=(0,0,0,6),background=p['bg'])
    style.configure('TNotebook.Tab',font=(family,FONT_BODY,'bold'),padding=(16,8),
                    background=p['surface_alt'],foreground=p['muted'],borderwidth=0)
    style.layout('TNotebook.Tab',[('Notebook.padding',{'sticky':'nswe','children':[('Notebook.label',{'sticky':'nswe'})]})])
    style.map('TNotebook.Tab',background=[('selected',p['accent_soft']),('active',p['surface_hover'])],
              foreground=[('selected',p['accent_dark']),('active',p['fg'])])
    style.configure('Workflow.TNotebook',borderwidth=0,tabmargins=0)
    style.layout('Workflow.TNotebook.Tab',[])
    for name in ('TLabelframe','TLabelFrame','Card.TLabelframe','Inner.TLabelframe'):
        style.configure(name,background=p['bg'],borderwidth=0,relief='flat',padding=(0,10,0,8))
        style.configure(name+'.Label',font=(family,FONT_BODY,'bold'),foreground=p['fg'],padding=0)
    style.configure('Treeview',rowheight=30,background=p['surface'],fieldbackground=p['surface'],
                    foreground=p['fg'],borderwidth=0,relief='flat')
    style.map('Treeview',background=[('selected',p['tree_select_bg'])],foreground=[('selected',p['tree_select_fg'])])
    style.configure('Treeview.Heading',font=(family,FONT_SMALL,'bold'),padding=(10,8),
                    background=p['surface_alt'],foreground=p['muted'],borderwidth=0,relief='flat',
                    lightcolor=p['surface_alt'],darkcolor=p['surface_alt'],bordercolor=p['surface_alt'])
    for orientation in ('Vertical.TScrollbar','Horizontal.TScrollbar'):
        style.configure(orientation,background=p['scroll_thumb'],troughcolor=p['bg'],
                        lightcolor=p['scroll_thumb'],darkcolor=p['scroll_thumb'],bordercolor=p['bg'],
                        arrowcolor=p['muted'],borderwidth=0,width=10,arrowsize=10,gripcount=0)
        style.map(orientation,background=[('active',p['scroll_hover']),('pressed',p['scroll_pressed'])])
    style.configure('TPanedwindow',background=p['bg'])
    style.configure('Sash',sashthickness=12,gripcount=0,background=p['bg'])
    for orientation in ('Horizontal.TProgressbar','Vertical.TProgressbar'):
        style.configure(orientation,background=p['accent'],troughcolor=p['trough'],borderwidth=0,
                        bordercolor=p['bg'],lightcolor=p['accent'],darkcolor=p['accent'],thickness=4)
    style.configure('TScale',background=p['accent'],troughcolor=p['trough'],borderwidth=0)
    root._cgyro_theme = dict(style=style,background=p['bg'],palette=p,mode=mode)
    return root._cgyro_theme
