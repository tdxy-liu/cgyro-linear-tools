"""Appearance shared by reports, H previews and the native-plot wrapper.

Aligned with nonlinear v0.3.0 (44611837622f454aef42eb0dcebb8253609ae92f).
No normalization, sampling, interpolation or diagnostic settings belong here.
"""
from functools import lru_cache
from pathlib import Path
import re

import matplotlib as mpl
from cycler import cycler
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap, to_hex, to_rgba
from matplotlib.lines import Line2D
from matplotlib.text import Text


DEFAULTS = {
    'font_families': ('Arial', 'Liberation Sans', 'DejaVu Sans'),
    'font_size': 14,
    'legend_size': 10,
    'line_width': 2,
    'marker_size': 4,
    'axes_width': 1.5,
    'grid_color': '#808080',
    'grid_width': .5,
    'grid_alpha': .5,
    'panel_size': (5, 4),
    'figure_dpi': 100,
    'export_dpi': 100,
    'report_padding': 2,
    'line_colors': (
        '#F14040', '#1A6FDF', '#37AD6B', '#B177DE', '#CC9900', '#00CBCC',
        '#7D4E4E', '#8E8E00', '#FB6501', '#6699CC', '#6FB802',
    ),
    'cmap_name': 'cgyro_cmp_contour',
    'cmap_levels': 256,
    'cmap_stops': (
        '#08306B', '#08519C', '#2171B5', '#4292C6', '#6BAED6', '#9ECAE1',
        '#C6DBEF', '#DEEBF7', '#FEE0D2', '#FCBBA1', '#FC9272', '#FB6A4A',
        '#EF3B2C', '#CB181D', '#A50F15', '#67000D',
    ),
}
COLORS = DEFAULTS['line_colors']
CMAP = LinearSegmentedColormap.from_list(
    DEFAULTS['cmap_name'], DEFAULTS['cmap_stops'], N=DEFAULTS['cmap_levels'])
if CMAP.name not in mpl.colormaps:
    mpl.colormaps.register(CMAP)


@lru_cache(maxsize=1)
def font_style():
    installed = {font.name for font in font_manager.fontManager.ttflist}
    latin = next(name for name in DEFAULTS['font_families'] if name in installed)
    families = [latin]
    if 'SimSun' in installed:
        families.append('SimSun')
        pdf_type = 42
    else:
        # Register the existing bundled fonts offline, independently of Tk.
        folder = Path(__file__).resolve().parent / 'third_party/fonts/noto-sans-cjk-sc'
        if 'Noto Sans CJK SC' not in installed:
            for path in sorted(folder.glob('*.otf')):
                font_manager.fontManager.addfont(str(path))
        families.append('Noto Sans CJK SC')
        # Bundled Noto has CFF outlines. Type 3 preserves digits and CJK in
        # older cluster PDF renderers where Type 42 embedding corrupts glyphs.
        pdf_type = 3
    families.append('STIXGeneral')
    style = {
        'font.family': families, 'font.sans-serif': families,
        'mathtext.fontset': 'custom', 'mathtext.default': 'it',
        'mathtext.rm': latin, 'mathtext.it': latin + ':italic',
        'mathtext.bf': latin + ':bold', 'mathtext.bfit': latin + ':bold:italic',
        'mathtext.sf': latin, 'mathtext.tt': latin,
        'mathtext.cal': 'STIXGeneral:italic', 'mathtext.fallback': 'stix',
        'axes.unicode_minus': True, 'text.usetex': False,
        'pdf.fonttype': pdf_type, 'ps.fonttype': pdf_type, 'svg.fonttype': 'none',
    }
    return {key: value for key, value in style.items() if key in mpl.rcParams}


def configure():
    """Set defaults before construction, including later Tk canvas redraws."""
    mpl.rcParams.update(font_style())
    mpl.rcParams.update({
        'font.size': DEFAULTS['font_size'],
        'axes.titlesize': DEFAULTS['font_size'],
        'axes.labelsize': DEFAULTS['font_size'],
        'xtick.labelsize': DEFAULTS['font_size'],
        'ytick.labelsize': DEFAULTS['font_size'],
        'figure.titlesize': DEFAULTS['font_size'],
        'legend.fontsize': DEFAULTS['legend_size'],
        'lines.linewidth': DEFAULTS['line_width'],
        'lines.markersize': DEFAULTS['marker_size'],
        'axes.linewidth': DEFAULTS['axes_width'],
        'axes.spines.top': True, 'axes.spines.right': True,
        'axes.axisbelow': True,
        'axes.prop_cycle': cycler(color=COLORS),
        'grid.color': DEFAULTS['grid_color'], 'grid.linewidth': DEFAULTS['grid_width'],
        'grid.alpha': DEFAULTS['grid_alpha'], 'grid.linestyle': '-',
        'figure.figsize': DEFAULTS['panel_size'],
        'figure.dpi': DEFAULTS['figure_dpi'], 'savefig.dpi': DEFAULTS['export_dpi'],
        'image.cmap': CMAP.name,
        'text.color': 'black', 'axes.labelcolor': 'black', 'axes.edgecolor': 'black',
        'xtick.color': 'black', 'ytick.color': 'black',
    })


def panel_size(nrows=1, ncols=1, *, report=False):
    width, height = DEFAULTS['panel_size']
    return width*ncols, height*nrows + (DEFAULTS['report_padding'] if report else 0)


def _native_panel_shape(fig):
    """Count subplot cells, excluding colorbars and nested colorbar grids."""
    rows = cols = 1
    for ax in fig.axes:
        if getattr(ax, '_colorbar', None) is not None:
            continue
        spec = ax.get_subplotspec()
        if spec is not None:
            grid = spec.get_topmost_subplotspec().get_gridspec()
            rows, cols = max(rows, grid.nrows), max(cols, grid.ncols)
    return rows, cols


def _wrap_caption(text, width, renderer):
    """Wrap CJK as well as words; never split a MathText expression."""
    lines = []
    for paragraph in text.get_text().split('\n'):
        line = ''
        for token in re.findall(r'\$[^$]*\$|[\u3400-\u9fff]|[^\s\u3400-\u9fff$]+|\s+', paragraph):
            candidate = line + token
            pixels = renderer.get_text_width_height_descent(
                candidate, text.get_fontproperties(), ismath='$' in candidate)[0]
            if pixels > width and line.strip():
                lines.append(line.rstrip())
                line = token.lstrip()
            else:
                line = candidate
        lines.append(line.rstrip())
    text.set_text('\n'.join(lines))
    text.set_wrap(False)


def finish(fig, *, native=False, preserve_lines=False, overrides=None):
    """Enforce appearance after local/vendor overrides, before preview/export.

    Scalar-map replacements keep norms, masks, explicit bad/over/under colors
    and image interpolation. Phase maps and contour/boundary artists are left
    intact. Native data extraction and plot calculations never pass here.
    """
    configure()
    overrides = overrides or {}
    font_size = overrides.get('fs', DEFAULTS['font_size'])
    fig.set_dpi(DEFAULTS['figure_dpi'])
    if native:
        width, height = panel_size(*_native_panel_shape(fig))
        fig.set_size_inches(overrides.get('lx', width), overrides.get('ly', height), forward=True)
    for text in fig.findobj(match=Text):
        families = font_style()['font.family']
        # MathText uses one font for the non-math portion of a mixed string,
        # unlike ordinary Text's per-glyph fallback. Keep Chinese prefixes
        # visible; the custom rm/it/bf mappings still use the Latin font.
        value = text.get_text()
        if '$' in value and any('\u3400' <= char <= '\u9fff' for char in value):
            families = families[1:]
        text.set_fontfamily(families)
        text.set_fontsize(font_size)
        text.set_math_fontfamily('custom')
        text.set_usetex(False)
    # Matplotlib's automatic wrapping only breaks on spaces, so Chinese report
    # captions need explicit word/glyph-aware line breaks at the final size.
    from matplotlib.backends.backend_agg import RendererAgg
    renderer = RendererAgg(int(fig.bbox.width), int(fig.bbox.height), fig.dpi)
    for text in fig.texts:
        if text.get_ha() == 'left':
            width = fig.bbox.width * (1 - text.get_position()[0] - .04)
            _wrap_caption(text, width, renderer)
    color_map = {}
    for ax in fig.axes:
        colorbar = getattr(ax, '_colorbar', None) is not None
        ax.set_axisbelow(True)
        ax.tick_params(which='both', labelsize=font_size)
        for spine in ax.spines.values():
            spine.set_linewidth(DEFAULTS['axes_width'])
            spine.set_edgecolor('black')
        if not colorbar:
            ax.spines['top'].set_visible(True)
            ax.spines['right'].set_visible(True)
            # Retain each plot's grid visibility; change only its appearance.
            for axis in (ax.xaxis, ax.yaxis):
                axis.set_tick_params(which='both', grid_color=DEFAULTS['grid_color'],
                                     grid_linewidth=DEFAULTS['grid_width'],
                                     grid_alpha=DEFAULTS['grid_alpha'], grid_linestyle='-')
        if not preserve_lines and not colorbar:
            for line in ax.get_lines():
                line.set_linewidth(DEFAULTS['line_width'])
                line.set_markersize(DEFAULTS['marker_size'])
                if native and 'color' not in overrides:
                    old = to_hex(line.get_color())
                    new = color_map.setdefault(old, COLORS[len(color_map) % len(COLORS)])
                    for getter, setter in ((line.get_markerfacecolor, line.set_markerfacecolor),
                                           (line.get_markeredgecolor, line.set_markeredgecolor)):
                        if to_rgba(getter()) == to_rgba(old):
                            setter(new)
                    line.set_color(new)
        # Only known continuous palettes are replaced. In particular, the
        # single-color contourf masks and twilight_shifted phase stay untouched.
        if native and 'color' not in overrides and not colorbar:
            for artist in [*ax.images, *ax.collections]:
                old = artist.get_cmap()
                if artist.get_array() is not None and old.name in {'viridis', 'RdBu_r', 'plasma', 'jet'}:
                    cmap = CMAP.with_extremes(bad=old.get_bad())
                    if old._rgba_under is not None:
                        cmap.set_under(old.get_under())
                    if old._rgba_over is not None:
                        cmap.set_over(old.get_over())
                    artist.set_cmap(cmap)
        legend = ax.get_legend()
        if legend is not None:
            for text in [*legend.get_texts(), legend.get_title()]:
                text.set_fontsize(DEFAULTS['legend_size'])
            if not preserve_lines:
                for line in legend.findobj(match=Line2D):
                    line.set_linewidth(DEFAULTS['line_width'])
                    line.set_markersize(DEFAULTS['marker_size'])
                    if native and to_hex(line.get_color()) in color_map:
                        old = to_hex(line.get_color())
                        new = color_map[old]
                        for getter, setter in ((line.get_markerfacecolor, line.set_markerfacecolor),
                                               (line.get_markeredgecolor, line.set_markeredgecolor)):
                            if to_rgba(getter()) == to_rgba(old):
                                setter(new)
                        line.set_color(new)
    if native:
        fig.tight_layout()
    return fig
