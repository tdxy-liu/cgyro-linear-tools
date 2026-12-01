"""Appearance and publication-grade layout helpers shared across all plots.

Refactored from cgyro-linear-tools v0.5.5 to preserve typographic hierarchy,
tighten multi-panel spacing, and standardize headers, row/column super-labels,
and shared bottom legends across hview.py, plots.py, and native-plot wrappers.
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
    # Publication-grade typographic hierarchy (pt)
    'font_size': 10.5,
    'title_size': 13.5,
    'subtitle_size': 9.5,
    'panel_title_size': 10.5,
    'label_size': 10.0,
    'tick_size': 9.0,
    'legend_size': 9.0,
    'note_size': 8.2,
    'line_width': 1.8,
    'marker_size': 4.5,
    'axes_width': 1.05,
    'grid_color': '#c7d2d9',
    'grid_width': 0.55,
    'grid_alpha': 0.65,
    'panel_size': (4.6, 3.5),
    'velocity_panel_size': (3.9, 2.02),
    'figure_dpi': 110,
    'export_dpi': 300,
    'report_padding': 1.35,
    'text_color': '#111827',
    'muted_color': '#4b5563',
    'axis_color': '#1f2937',
    'line_colors': (
        '#D93829', '#1A6FDF', '#2E9E5B', '#8E5AD1', '#C48A00', '#009FA3',
        '#7D4E4E', '#7A7A00', '#E85D04', '#4B7FB3', '#5C9E02',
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
    latin = next((name for name in DEFAULTS['font_families'] if name in installed), 'DejaVu Sans')
    families = [latin]
    if 'SimSun' in installed:
        families.append('SimSun')
        pdf_type = 42
    else:
        # Register bundled fonts offline when available, independently of Tk.
        folder = Path(__file__).resolve().parent / 'third_party/fonts/noto-sans-cjk-sc'
        cjk_candidates = ('Noto Sans CJK SC', 'Noto Sans CJK JP', 'Source Han Sans SC', 'WenQuanYi Micro Hei')
        found_cjk = next((name for name in cjk_candidates if name in installed), None)
        if found_cjk is None and folder.exists():
            for path in sorted(folder.glob('*.otf')):
                font_manager.fontManager.addfont(str(path))
            found_cjk = 'Noto Sans CJK SC'
        if found_cjk:
            families.append(found_cjk)
        pdf_type = 3 if found_cjk == 'Noto Sans CJK SC' else 42
    if 'STIXGeneral' in installed:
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
    """Set publication-grade defaults before figure construction."""
    mpl.rcParams.update(font_style())
    mpl.rcParams.update({
        'font.size': DEFAULTS['font_size'],
        'axes.titlesize': DEFAULTS['panel_title_size'],
        'axes.labelsize': DEFAULTS['label_size'],
        'xtick.labelsize': DEFAULTS['tick_size'],
        'ytick.labelsize': DEFAULTS['tick_size'],
        'figure.titlesize': DEFAULTS['title_size'],
        'legend.fontsize': DEFAULTS['legend_size'],
        'lines.linewidth': DEFAULTS['line_width'],
        'lines.markersize': DEFAULTS['marker_size'],
        'axes.linewidth': DEFAULTS['axes_width'],
        'axes.spines.top': True, 'axes.spines.right': True,
        'axes.axisbelow': True,
        'axes.prop_cycle': cycler(color=COLORS),
        'xtick.direction': 'in', 'ytick.direction': 'in',
        'xtick.major.width': 0.9, 'ytick.major.width': 0.9,
        'xtick.major.size': 3.5, 'ytick.major.size': 3.5,
        'grid.color': DEFAULTS['grid_color'],
        'grid.linewidth': DEFAULTS['grid_width'],
        'grid.alpha': DEFAULTS['grid_alpha'],
        'grid.linestyle': '-',
        'figure.figsize': DEFAULTS['panel_size'],
        'figure.dpi': DEFAULTS['figure_dpi'],
        'savefig.dpi': DEFAULTS['export_dpi'],
        'image.cmap': CMAP.name,
        'text.color': DEFAULTS['text_color'],
        'axes.labelcolor': DEFAULTS['text_color'],
        'axes.edgecolor': DEFAULTS['axis_color'],
        'xtick.color': DEFAULTS['axis_color'],
        'ytick.color': DEFAULTS['axis_color'],
    })


def panel_size(nrows=1, ncols=1, *, report=False, velocity=False, extra_width=0.0, extra_height=0.0):
    """Compute figure dimensions (inches) with balanced publication aspect ratios."""
    width, height = DEFAULTS['velocity_panel_size'] if velocity else DEFAULTS['panel_size']
    total_w = width * max(1, ncols) + (0.95 if velocity else 0.35) + extra_width
    total_h = height * max(1, nrows) + (DEFAULTS['report_padding'] if report else 0.75) + extra_height
    return (round(total_w, 2), round(total_h, 2))


def style_header(fig, title, subtitle=None, *, left=0.07, title_y=0.965, subtitle_y=None):
    """Place a consistent publication-grade title and optional muted subtitle."""
    t = fig.suptitle(
        title, x=left, y=title_y, ha='left', va='top',
        fontsize=DEFAULTS['title_size'], fontweight='bold',
        color=DEFAULTS['text_color'],
    )
    t._cgyro_keep_size = True
    if subtitle:
        if subtitle_y is None:
            fig_h = max(fig.get_figheight(), 3.0)
            subtitle_y = title_y - min(0.065, 0.30 / fig_h)
        st = fig.text(
            left, subtitle_y, subtitle, ha='left', va='top',
            fontsize=DEFAULTS['subtitle_size'], color=DEFAULTS['muted_color'],
        )
        st._cgyro_keep_size = True
        return t, st
    return t, None


def style_footnote(fig, note, *, left=0.07, y=0.018):
    """Place a concise, non-intrusive publication footnote along the bottom edge."""
    if not note:
        return None
    ft = fig.text(
        left, y, note, ha='left', va='bottom',
        fontsize=DEFAULTS['note_size'], color=DEFAULTS['muted_color'],
    )
    ft._cgyro_keep_size = True
    return ft


def add_shared_legend(fig, handles, *, y=0.048, ncol=None, fontsize=None):
    """Place a centered, frameless shared legend above the bottom footnote."""
    if not handles:
        return None
    leg = fig.legend(
        handles=handles,
        loc='lower center',
        bbox_to_anchor=(0.5, y),
        ncol=ncol or min(4, len(handles)),
        frameon=False,
        fontsize=fontsize or DEFAULTS['legend_size'],
        handlelength=2.0,
        columnspacing=1.6,
        handletextpad=0.55,
    )
    for txt in leg.get_texts():
        txt._cgyro_keep_size = True
    return leg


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
    """Enforce publication appearance while preserving explicit typographic hierarchy.

    Unlike v0.5.5 which flattened all text sizes to a single 14pt value, this
    implementation preserves role-specific font sizes (suptitles, column/row
    headers, tick labels, legends, and footnotes) and scales proportionally
    only when an explicit `overrides['fs']` is supplied.
    """
    configure()
    overrides = overrides or {}
    base_fs = DEFAULTS['font_size']
    override_fs = overrides.get('fs')
    scale = (override_fs / base_fs) if override_fs else 1.0

    fig.set_dpi(DEFAULTS['figure_dpi'])
    if native:
        width, height = panel_size(*_native_panel_shape(fig))
        fig.set_size_inches(overrides.get('lx', width), overrides.get('ly', height), forward=True)

    base_families = font_style()['font.family']
    for text in fig.findobj(match=Text):
        families = base_families
        value = text.get_text()
        if '$' in value and any('\u3400' <= char <= '\u9fff' for char in value):
            families = families[1:] if len(families) > 1 else families
        text.set_fontfamily(families)
        if native and not getattr(text, '_cgyro_keep_size', False):
            text.set_fontsize(override_fs or base_fs)
        elif override_fs is not None:
            text.set_fontsize(max(6.5, text.get_fontsize() * scale))
        text.set_math_fontfamily('custom')
        text.set_usetex(False)

    # Word/CJK-aware wrapping for left-aligned figure captions (skip explicit single-line headers)
    from matplotlib.backends.backend_agg import RendererAgg
    renderer = RendererAgg(int(fig.bbox.width), int(fig.bbox.height), fig.dpi)
    for text in fig.texts:
        if text.get_ha() == 'left' and not getattr(text, '_cgyro_no_wrap', False):
            avail_width = fig.bbox.width * max(0.2, 1.0 - text.get_position()[0] - 0.04)
            _wrap_caption(text, avail_width, renderer)

    color_map = {}
    tick_fs = (DEFAULTS['tick_size'] * scale) if override_fs else DEFAULTS['tick_size']
    for ax in fig.axes:
        colorbar = getattr(ax, '_colorbar', None) is not None
        ax.set_axisbelow(True)
        ax.tick_params(
            which='both',
            labelsize=tick_fs - 0.5 if colorbar else tick_fs,
            direction='out' if colorbar else 'in',
            width=0.8 if colorbar else 0.9,
            length=2.8 if colorbar else 3.5,
        )
        for spine in ax.spines.values():
            spine.set_linewidth(0.8 if colorbar else DEFAULTS['axes_width'])
            spine.set_edgecolor(DEFAULTS['axis_color'])
        if not colorbar:
            ax.spines['top'].set_visible(True)
            ax.spines['right'].set_visible(True)
            for axis in (ax.xaxis, ax.yaxis):
                axis.set_tick_params(
                    which='both',
                    grid_color=DEFAULTS['grid_color'],
                    grid_linewidth=DEFAULTS['grid_width'],
                    grid_alpha=DEFAULTS['grid_alpha'],
                    grid_linestyle='-',
                )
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
            leg_fs = DEFAULTS['legend_size'] * scale
            for txt in [*legend.get_texts(), legend.get_title()]:
                txt.set_fontsize(leg_fs)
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
