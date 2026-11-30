"""Adapted from cgyro-plot-tools v0.3.7 (tdxy-liu).

Shared native popup presentation; commands and selection remain Tk-managed."""

import tkinter as tk


def install_popup_style(root, style, fonts, palette):
    root._cgyro_popup_theme = (fonts, palette)
    page = palette.get('page', palette['surface'])
    for key, value in dict(background=page, foreground=palette['fg'],
                           font=fonts['body'], borderWidth=0, relief='flat').items():
        root.option_add('*Menu.' + key, value)
    root.option_add('*Menu.activeBorderWidth', 0)
    # A flat, same-color native menu border is inset spacing, not an outline.
    root.option_add('*Menu.borderWidth', 8)

    if getattr(root, '_cgyro_popup_bindings', False):
        return
    root._cgyro_popup_bindings = True

    def on_map(event):
        widget = str(event.widget)
        fonts, p = root._cgyro_popup_theme
        try:
            options = dict(background=p.get('page', p['surface']), foreground=p['fg'],
                           font=fonts['body'], borderwidth=0, relief='flat')
            if root.tk.call(widget, 'cget', '-type') == 'menubar':
                options['background'] = p['bg']
            else:
                options['borderwidth'] = 8
            options.update(activebackground=p['surface_hover'], activeforeground=p['fg'],
                           disabledforeground=p['disabled_fg'], activeborderwidth=0)
            root.tk.call(widget, 'configure', *[item for key, value in options.items()
                                                for item in ('-' + key, value)])
        except tk.TclError:
            # Native menu implementations may own their colors on some platforms.
            pass

    root.bind_class('Menu', '<Map>', on_map, add='+')


def attach_action_menu(button, menu):
    """Align the native action menu to its trigger without replacing menu bindings."""
    button.configure(menu=menu, direction='below', takefocus=True)

    def fit():
        if not menu.winfo_exists() or not button.winfo_exists() or not menu.winfo_ismapped():
            return
        # Keep Tk's natural menu width so its item hit areas and hover fill the
        # whole popup. Resizing only the window leaves empty, unclickable space.
        width = menu.winfo_reqwidth()
        height = menu.winfo_reqheight()
        x = min(button.winfo_rootx(), max(0, menu.winfo_screenwidth() - width))
        y = button.winfo_rooty() + button.winfo_height()
        if y + height > menu.winfo_screenheight():
            y = max(0, button.winfo_rooty() - height)
        try:
            menu.tk.call('wm', 'geometry', str(menu), f'{width}x{height}+{x}+{y}')
        except tk.TclError:
            pass  # Keep OS-managed positioning where menu windows are not exposed.

    menu.bind('<Map>', lambda _event: button.after_idle(fit), add='+')
