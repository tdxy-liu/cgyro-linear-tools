"""Adapted from cgyro-plot-tools v0.3.7 (tdxy-liu).

Paper-style UI tokens and native ttk surfaces; never used by plot renderers."""

import math
import tkinter as tk


PAPER = {
    "ink": "#37352f", "paper": "#f7f6f3", "page": "#ffffff",
    "hover": "#efedea", "pressed": "#e3e1db", "hairline": "#e9e7e4",
    "link": "#2eaadc", "error": "#eb5757",
}


def blend(foreground, background, opacity):
    channels = [round(int(foreground[i:i + 2], 16) * opacity +
                      int(background[i:i + 2], 16) * (1 - opacity)) for i in (1, 3, 5)]
    return '#' + ''.join(f'{value:02x}' for value in channels)


def paper_palette():
    ink, bg = PAPER['ink'], PAPER['paper']
    muted = blend(ink, bg, .72)
    return dict(bg=bg, surface=bg, surface_alt=PAPER['hover'], surface_hover=PAPER['hover'],
                surface_active=PAPER['pressed'], page=PAPER['page'], fg=ink, fg_secondary=ink,
                muted=muted, placeholder=blend(ink, bg, .6), border=blend(ink, bg, .20),
                border_subtle=PAPER['hairline'], border_strong=blend(ink, bg, .45),
                accent=PAPER['link'], accent_hover=PAPER['link'], accent_pressed=PAPER['link'],
                accent_dark=PAPER['link'], accent_soft=PAPER['hover'],
                select_bg=PAPER['hover'], select_fg=ink,
                tree_select_bg=PAPER['hover'], tree_select_fg=ink,
                disabled_bg=bg, disabled_fg=muted, trough=bg,
                scroll_thumb=PAPER['hairline'], scroll_hover=PAPER['pressed'], scroll_pressed=muted,
                disclosure_bg=bg, disclosure_hover=PAPER['hover'],
                code_bg=PAPER['hover'], code_fg=ink,
                warning_bg=PAPER['hover'], warning_fg=ink, error=PAPER['error'],
                on_accent=PAPER['page'])


def install_surfaces(root, style, palette):
    """Draw outlined controls and tick indicators using native ttk image elements.

    Widgets, keyboard handling and sizing remain native ttk. Images are owned by the
    Tcl interpreter and repainted on theme changes; no event animation or plot state.
    """
    if not hasattr(root, '_cgyro_paper_images'):
        root._cgyro_paper_images = {}
        root._cgyro_native_layouts = {name: style.layout(name) for name in
                                     ('TButton', 'TMenubutton', 'TEntry', 'TCombobox',
                                      'TSpinbox', 'TNotebook.Tab', 'TCheckbutton')}
    images = root._cgyro_paper_images

    def surface(name, color, *, outline=None):
        width = height = 12
        if name not in images:
            images[name] = tk.PhotoImage(master=root, width=width, height=height)
        photo = images[name]
        photo.blank()
        for y in range(height):
            edge = 1 if y in (0, height - 1) else 0
            photo.put(color, to=(edge, y, width - edge, y + 1))
            if outline:
                if y in (0, height - 1):
                    photo.put(outline, to=(edge, y, width - edge, y + 1))
                else:
                    photo.put(outline, to=(edge, y, edge + 1, y + 1))
                    photo.put(outline, to=(width - edge - 1, y, width - edge, y + 1))
        return photo

    for kind, normal, selected in (
            ('Control', palette['bg'], palette['surface_hover']),
            ('Primary', palette['surface_alt'], palette['surface_hover']),
            ('Bare', palette['bg'], palette['surface_hover']),
            ('Tab', palette['bg'], palette['surface_hover']),
            ('Field', palette['bg'], palette['bg'])):
        field = kind == 'Field'
        outlined = kind in ('Control', 'Primary', 'Field')
        border = palette['border'] if outlined else None
        emphasis = palette['border_strong'] if outlined else None
        normal_image = surface(kind + '.normal', normal, outline=blend(border, normal, .5) if border else None)
        hover_image = surface(kind + '.hover', selected, outline=blend(border, selected, .5) if border else None)
        active_image = surface(kind + '.pressed', palette['bg'] if field else palette['surface_active'], outline=blend(border, palette['bg'] if field else palette['surface_active'], .5) if border else None)
        focus_image = surface(kind + '.focus', selected, outline=blend(emphasis, selected, .5) if emphasis else None)
        disabled_image = surface(kind + '.disabled', palette['disabled_bg'],
                                 outline=blend(palette['border'], palette['bg'], .5) if outlined else None)
        element = 'Paper.' + kind
        if element not in style.element_names():
            states = [('disabled', disabled_image)]
            if field:
                states.extend([('focus', focus_image), ('active', hover_image)])
            else:
                states.extend([('pressed', active_image), ('selected', hover_image),
                               ('active', hover_image), ('focus', focus_image)])
            style.element_create(element, 'image', normal_image, *states,
                                 border=4, padding=0, sticky='nswe')

    # Clam's built-in selected indicator is an X on Linux. Draw a font-independent
    # tick instead, while retaining ttk's variable, mouse and keyboard behavior.
    scale = max(1., float(root.tk.call('tk', 'scaling')) / (4 / 3))
    size, gap = round(16 * scale), round(4 * scale)

    def segment_distance(x, y, first, second):
        ax, ay = first
        dx, dy = second[0] - ax, second[1] - ay
        t = max(0., min(1., ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        return math.hypot(x - ax - t * dx, y - ay - t * dy)

    def indicator(name, mark, disabled=False, active=False):
        fill = palette['disabled_bg'] if disabled else palette['surface_hover'] if active else palette['bg']
        edge = blend(palette['border'], fill, .5)
        ink = palette['disabled_fg'] if disabled else blend(palette['fg'], fill, .85)
        if disabled:
            edge = blend(edge, fill, .5)
        segments = (((3.5, 8.), (6.5, 11.)), ((6.5, 11.), (12.5, 4.5))) if mark == 'tick' else (
            (((4., 8.), (12., 8.)),) if mark == 'mixed' else ())
        rows = []
        for py in range(size):
            row = []
            for px in range(size):
                x, y = (px + .5) * 16 / size, (py + .5) * 16 / size
                color = edge if min(x, y, 16 - x, 16 - y) < 1 else fill
                if segments:
                    distance = min(segment_distance(x, y, *segment) for segment in segments)
                    coverage = max(0., min(1., (.9 - distance) * size / 16 + .5))
                    if coverage:
                        color = blend(ink, color, coverage)
                row.append(color)
            rows.append('{' + ' '.join(row) + '}')
        if name not in images:
            images[name] = tk.PhotoImage(master=root)
        photo = images[name]
        photo.configure(width=size + gap, height=size)
        photo.blank()
        photo.put(' '.join(rows), to=(0, 0))
        return photo

    normal_check = indicator('Check.normal', '')
    check_states = []
    for disabled, active in ((True, False), (False, True), (False, False)):
        prefix = ('disabled',) if disabled else ('active',) if active else ()
        for state, mark in (('selected', 'tick'), ('alternate', 'mixed'), ('', '')):
            states = prefix + ((state,) if state else ())
            if states:
                check_states.append((*states, indicator('Check.' + '.'.join(states), mark, disabled, active)))
    if 'Paper.Check' not in style.element_names():
        style.element_create('Paper.Check', 'image', normal_check, *check_states, sticky='w')

    # Use the same light chevron and hit area for action menus and value selectors.
    # Keep the textarea element name so editable comboboxes retain native editing.
    for disabled in (False, True):
        name = 'Arrow.disabled' if disabled else 'Arrow.normal'
        ink = palette['disabled_fg'] if disabled else blend(palette['fg'], palette['bg'], .65)
        rows = []
        transparent = []
        for py in range(size):
            row = []
            for px in range(size):
                x, y = (px + .5) * 16 / size, (py + .5) * 16 / size
                distance = min(segment_distance(x, y, (4., 6.), (8., 10.)),
                               segment_distance(x, y, (8., 10.), (12., 6.)))
                coverage = max(0., min(1., (.6 - distance) * size / 16 + .5))
                row.append(blend(ink, palette['bg'], coverage))
                if not coverage:
                    transparent.append((px, py))
            rows.append('{' + ' '.join(row) + '}')
        if name not in images:
            images[name] = tk.PhotoImage(master=root)
        images[name].configure(width=size, height=size)
        images[name].blank()
        images[name].put(' '.join(rows))
        for px, py in transparent:
            images[name].transparency_set(px, py, True)
    if 'Paper.downarrow' not in style.element_names():
        style.element_create('Paper.downarrow', 'image', images['Arrow.normal'],
                             ('disabled', images['Arrow.disabled']), sticky='')

    def replace(layout, substitutions):
        result = []
        for name, options in layout:
            options = dict(options)
            if name in substitutions:
                # Native border elements may paint after their children. Our image
                # fills the surface, so draw it first or it covers button labels.
                options.pop('border', None)
            if 'children' in options:
                options['children'] = replace(options['children'], substitutions)
            result.append((substitutions.get(name, name), options))
        return result

    for name, substitutions in (
            ('TButton', {'Button.border': 'Paper.Control'}),
            ('TMenubutton', {'Menubutton.border': 'Paper.Control'}),
            ('TEntry', {'Entry.field': 'Paper.Field'}),
            ('TCombobox', {'Combobox.field': 'Paper.Field'}),
            ('TSpinbox', {'Spinbox.field': 'Paper.Field'}),
            ('TNotebook.Tab', {'Notebook.tab': 'Paper.Tab'}),
            ('TCheckbutton', {'Checkbutton.indicator': 'Paper.Check'})):
        style.layout(name, replace(root._cgyro_native_layouts[name], substitutions))
    style.layout('Accent.TButton', replace(root._cgyro_native_layouts['TButton'],
                                           {'Button.border': 'Paper.Primary'}))
    style.layout('Disclosure.TButton', replace(root._cgyro_native_layouts['TButton'],
                                               {'Button.border': 'Paper.Bare'}))
    for name, surface_name, prefix in (('TCombobox', 'Paper.Field', 'Combobox'),
                                        ('TMenubutton', 'Paper.Control', 'Menubutton')):
        content = 'textarea' if prefix == 'Combobox' else 'label'
        style.layout(name, [(surface_name, {'sticky': 'nswe', 'children': [
            (prefix + '.padding', {'sticky': 'nswe', 'children': [
                ('Paper.downarrow', {'side': 'right', 'sticky': 'ns'}),
                (prefix + '.' + content, {'sticky': 'nswe'})]})]})])
