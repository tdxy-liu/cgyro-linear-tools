"""Native H explorer: lightweight navigation, explicit bounded reads, shared preview/export.

Refactored multi-panel layout (v0.5.5+):
- Splits multi-species comparisons into dedicated per-species pages (`comparison_pages`),
  with Rows = cases (ky / grid) and Columns = components (e.g., phase | log10|R_s|).
- Replaces repetitive 3-line subplot titles with clean page suptitles, column headers,
  and left-side row labels.
- Tightens inter-row spacing, deduplicates x/y axis labels and inner ticks, and applies
  publication-grade typography, margins, and shared bottom legend placement.
"""
from collections import OrderedDict
import json
from pathlib import Path
import sys

try:
    from tk_runtime import prepare_tk_runtime
    prepare_tk_runtime()
except Exception:
    pass

try:
    import tkinter as tk
    from tkinter import ttk, filedialog
except Exception:
    tk = ttk = filedialog = None

import numpy as np
from core import DATA, HERE, dump
import hreader
try:
    from ui_layout import ScrollFrame, FlowRow
except Exception:
    ScrollFrame = FlowRow = None

from plot_style import (
    CMAP, DEFAULTS, add_shared_legend, configure, finish,
    panel_size, style_footnote, style_header,
)

VIEWS = {'幅角 + 对数幅值': 'phase_amplitude', '实部 + 虚部': 'real_imag', '四图对照': 'all'}
MODE_ORDER = ('phase', 'amplitude', 'real', 'imag')
MODE_LABELS = {
    'phase': '幅角 (rad)',
    'amplitude': r'$\log_{10}|R_s|$',
    'real': r'$\mathrm{Re}\,R_s$',
    'imag': r'$\mathrm{Im}\,R_s$',
}


def species_label(cfg, species_index):
    """Return human-readable Chinese label for a species index."""
    return '电子' if cfg.get(f'Z_{species_index + 1}', 1) < 0 else f'离子 {species_index + 1}'


def _case_key(prepared):
    """Stable grouping/sorting key identifying one (ky, grid, time, theta) case."""
    cfg = prepared['data']['cfg']
    meta = prepared['panel'].case.meta
    return (
        float(cfg.get('KY', 0.0)),
        int(cfg.get('N_ENERGY', 0)),
        int(cfg.get('N_XI', 0)),
        round(float(meta.get('t_end', 0.0)), 6),
        round(float(meta.get('theta', 0.0)), 6),
        str(prepared.get('source', '')),
    )


def _format_row_label(prepared, *, include_species=False, show_grid=True):
    """Concise multi-line row header placed to the left of each case row."""
    cfg = prepared['data']['cfg']
    meta = prepared['panel'].case.meta
    lines = []
    if include_species:
        lines.append(species_label(cfg, prepared['species']))
    lines.append(f"$k_y = {cfg['KY']:g}$")
    if show_grid:
        lines.append(f"{int(cfg['N_ENERGY'])} × {int(cfg['N_XI'])}")
    lines.append(f"$t = {meta['t_end']:g}$")
    lines.append(f"$\\theta = {meta['theta']:.4g}$")
    return '\n'.join(lines)


def describe(source):
    p = Path(source)
    if p.suffix == '.npz':
        with np.load(p, allow_pickle=False) as z:
            cfg = json.loads(z['config'].item())
            meta = json.loads(z['metadata'].item())
            if 'response' not in z.files:
                raise ValueError('NPZ 不含复响应')
            t = float(meta.get('t_end', meta.get('time', 0)))
        return dict(
            cfg=cfg, count=1, time=np.array([t]), theta=np.array([meta['theta']]),
            summary=dict(path=str(p), kind='已导出的单时刻复响应', bytes=p.stat().st_size),
            species=meta.get('species_indices', list(range(int(cfg['N_SPECIES'])))),
        )
    folder = hreader.folder_of(p)
    if not (folder / 'bin.cgyro.hb').exists() and (folder / 'hb_midplane_final.c8').exists():
        from diagnostics import load_result
        d = load_result(folder, load_velocity=False)
        cfg = d['cfg']
        geo = np.fromfile(folder / 'bin.cgyro.geo', '<f8').reshape(-1, int(cfg['N_THETA']))
        ith = int(np.argmin(abs(geo[0])))
        return dict(
            cfg=cfg, count=1, time=d['t'][-1:], theta=geo[0, ith:ith + 1],
            species=list(range(int(cfg['N_SPECIES']))),
            summary=dict(
                path=str(folder), kind='仅缓存末帧中平面',
                bytes=(folder / 'hb_midplane_final.c8').stat().st_size,
            ),
        )
    d = hreader.inspect(p)
    d['summary'] = hreader.public_info(d)
    d['species'] = list(range(int(d['cfg']['N_SPECIES'])))
    return d


def prepare(source, frame, theta, species, pixels):
    p = Path(source)
    folder = hreader.folder_of(p)
    if p.suffix == '.npz':
        with np.load(p, allow_pickle=False) as z:
            meta = json.loads(z['metadata'].item())
            cfg = json.loads(z['config'].item())
            mapping = meta.get('species_indices', list(range(int(cfg['N_SPECIES']))))
            d = dict(
                response=z['response'][[mapping.index(species)]].copy(),
                energy=z['energy'].copy(), xi=z['xi'].copy(), cfg=cfg,
                meta=dict(meta, species_indices=[species]),
                time=np.array([meta.get('t_end', 0)]),
            )
    elif not (folder / 'bin.cgyro.hb').exists() and (folder / 'hb_midplane_final.c8').exists():
        from diagnostics import load_result
        old = load_result(folder)
        if old['response'] is None:
            raise ValueError(old['meta'].get('velocity_error', '没有有效 H'))
        meta = dict(
            old['meta'], case=str(folder), ky=old['cfg']['KY'],
            t_end=float(old['t'][-1]), status=old['status'],
            species_indices=[species], frame_index=len(old['t']) - 1,
        )
        d = dict(
            response=old['response'][[species]], energy=old['energy'], xi=old['xi'],
            cfg=old['cfg'], meta=meta, time=old['t'][-1:],
        )
    else:
        d = hreader.read_slice(p, frame, theta, [species])
    if str(HERE / 'numerics') not in sys.path:
        sys.path.insert(0, str(HERE / 'numerics'))
    from velocity import Snapshot, snapshot_panel
    meta = dict(d['meta'])
    meta.setdefault('case', str(p))
    meta.setdefault('ky', d['cfg']['KY'])
    meta.setdefault('status', 'unknown')
    meta.setdefault('t_end', float(d['time'][0]))
    snap = Snapshot(meta, np.sqrt(d['energy']), d['xi'], d['response'])
    panel = snapshot_panel(snap, d['cfg']['E_MAX'], pixels, species=0)
    return dict(data=d, panel=panel, source=str(p), species=species, pixels=pixels)


def draw_component(
    fig, ax, prepared, mode, phase_lines=True, signed_scale='symlog', compact=False,
    *, show_title=True, show_xlabel=True, show_ylabel=True,
    show_xticklabels=True, show_yticklabels=True,
):
    """Draw one velocity-space component panel with publication-grade colorbar and labels."""
    from matplotlib.colors import Normalize, SymLogNorm
    from velocity import draw_panel, add_phase_lines, PHASE_CMAP, PHASE_NORM, log10_amplitude

    panel = prepared['panel']
    c = prepared['data']['cfg']
    z = panel.case.complex_image
    cap = max(float(np.nanmax(abs(z.real))), float(np.nanmax(abs(z.imag))), 1e-12)
    signed = (
        SymLogNorm(linthresh=cap * 0.01, vmin=-cap, vmax=cap)
        if signed_scale == 'symlog' else Normalize(-cap, cap)
    )
    if mode == 'phase':
        values = panel.phase
        norm = PHASE_NORM
        cmap = PHASE_CMAP
    elif mode == 'amplitude':
        values = log10_amplitude(abs(z))
        finite = values[np.isfinite(values)]
        hi = float(np.ceil(finite.max())) if len(finite) else 0.0
        lo = float(np.floor(finite.min())) if len(finite) else -1.0
        norm = Normalize(min(lo, hi - 1.0), hi)
        cmap = CMAP
    else:
        values = z.real if mode == 'real' else z.imag
        norm = signed
        cmap = CMAP

    label = MODE_LABELS[mode]
    im = draw_panel(
        ax, panel.case, 0, c['E_MAX'], panel.coordinates, norm,
        values=values, cmap=cmap, node_alpha=0.16,
    )
    if phase_lines:
        add_phase_lines(ax, im, panel)

    ax.set_xlabel(r'$v_\parallel/v_{\mathrm{th},s}$' if show_xlabel else '', fontsize=DEFAULTS['label_size'])
    ax.set_ylabel(r'$v_\perp/v_{\mathrm{th},s}$' if show_ylabel else '', fontsize=DEFAULTS['label_size'])
    ax.tick_params(labelbottom=show_xticklabels, labelleft=show_yticklabels)
    if show_title:
        ax.set_title(label, fontsize=DEFAULTS['panel_title_size'], fontweight='semibold', pad=7)
    else:
        ax.set_title('')

    cax = ax.inset_axes([1.028, 0.02, 0.036, 0.96]) if compact else ax.inset_axes([1.03, 0.02, 0.04, 0.96])
    bar = fig.colorbar(im, cax=cax)
    bar.outline.set_linewidth(0.75)
    bar.ax.tick_params(labelsize=DEFAULTS['tick_size'] - 0.5, length=2.5, width=0.75, pad=2.5)
    if mode == 'phase':
        bar.set_ticks(
            np.linspace(-np.pi, np.pi, 5),
            labels=[r'$-\pi$', r'$-\pi/2$', '0', r'$+\pi/2$', r'$+\pi$'],
        )
    elif mode in ('real', 'imag') and signed_scale == 'symlog':
        ticks = [-cap, -cap / 10, 0, cap / 10, cap]
        bar.set_ticks(ticks, labels=[f'{v:.3g}' for v in ticks])
        bar.minorticks_off()
    return im, bar


def _legend_handles(phase_lines=True):
    from matplotlib.lines import Line2D
    handles = (
        [
            Line2D([], [], c='#e5ac40', lw=1.6, label=r'$+\pi/2$'),
            Line2D([], [], c='#54b7d2', lw=1.6, ls='-.', label=r'$-\pi/2$'),
        ]
        if phase_lines else []
    )
    handles.append(Line2D([], [], c='#ce2684', lw=1.6, ls='--', label='原几何俘获-通行边界'))
    return handles


def figure(prepared, view='phase_amplitude', phase_lines=True, signed_scale='symlog'):
    """Single-case multi-component figure (used in Tk preview and PDF/PNG export)."""
    configure()
    from matplotlib.figure import Figure

    d = prepared['data']
    panel = prepared['panel']
    c = d['cfg']
    meta = panel.case.meta
    modes = (
        list(view) if isinstance(view, (list, tuple))
        else ['phase', 'amplitude'] if view == 'phase_amplitude'
        else ['real', 'imag'] if view == 'real_imag'
        else ['phase', 'amplitude', 'real', 'imag']
    )
    if not modes or not set(modes) <= set(MODE_ORDER):
        raise ValueError('未知 H 响应分量')

    nrows = 2 if len(modes) > 2 else 1
    ncols = 2 if len(modes) > 1 else 1
    fig = Figure(
        figsize=panel_size(nrows, ncols, report=True, velocity=True),
        dpi=DEFAULTS['figure_dpi'],
    )
    axes = np.asarray(fig.subplots(nrows, ncols, squeeze=False))
    fig.subplots_adjust(
        left=0.14 if ncols == 1 else 0.09,
        right=0.88 if ncols == 1 else 0.91,
        top=0.79 if nrows == 1 else 0.85,
        bottom=0.25 if nrows == 1 else 0.16,
        wspace=0.34,
        hspace=0.32,
    )

    s_name = species_label(c, prepared['species'])
    style_header(
        fig,
        s_name + r'  $H / \phi$ 速度空间响应  ($R_s = H_{s,\mathrm{code}}/\phi_{\mathrm{ref}}$)',
        f"$k_y={c['KY']:g}$   |   {int(c['N_ENERGY'])} × {int(c['N_XI'])}   |   "
        f"$E_{{\\max}}={c['E_MAX']:g}$   |   $t={meta['t_end']:g}$   |   "
        f"$\\theta={meta['theta']:.5g}\\ \\mathrm{{rad}}$   |   $x=0$",
        left=0.09 if ncols > 1 else 0.14,
    )

    flat_axes = axes.ravel()
    for idx, (ax, mode) in enumerate(zip(flat_axes, modes)):
        r, col = divmod(idx, ncols)
        is_bottom = (r == nrows - 1) or (idx + ncols >= len(modes))
        draw_component(
            fig, ax, prepared, mode, phase_lines, signed_scale, compact=True,
            show_title=True,
            show_xlabel=is_bottom,
            show_ylabel=(col == 0),
            show_xticklabels=is_bottom,
            show_yticklabels=(col == 0),
        )
    for unused in flat_axes[len(modes):]:
        unused.set_visible(False)

    add_shared_legend(fig, _legend_handles(phase_lines), y=0.075 if nrows == 1 else 0.055)
    note = '先重建复响应再取幅角/幅值；白点为原生节点。'
    if set(modes) & {'real', 'imag'}:
        note += ' 实虚部共用对称色标；' + (
            'symlog 线性阈值 = 最大绝对值的 1%。' if signed_scale == 'symlog' else '线性色标。'
        )
    style_footnote(fig, note, left=0.09 if ncols > 1 else 0.14, y=0.015)
    return finish(fig, preserve_lines=True)


def _render_matrix_figure(
    row_records, modes, *, title, subtitle=None, phase_lines=True,
    signed_scale='symlog', include_species_in_row=False, show_grid_in_row=True,
):
    """Render a clean publication matrix: Rows = cases (ky), Columns = components."""
    configure()
    from matplotlib.figure import Figure

    nrows = len(row_records)
    ncols = len(modes)
    left_margin = 0.17 if ncols <= 2 else 0.12
    right_margin = 0.915 if ncols <= 2 else 0.93
    top_margin = 0.80 if nrows == 1 else (0.86 if nrows == 2 else 0.885)
    bottom_margin = 0.23 if nrows == 1 else (0.145 if nrows == 2 else 0.115)

    fig = Figure(
        figsize=panel_size(
            nrows, ncols, report=True, velocity=True,
            extra_width=0.65,
            extra_height=0.20 if nrows >= 3 else 0.10,
        ),
        dpi=DEFAULTS['figure_dpi'],
    )
    axes = np.asarray(fig.subplots(nrows, ncols, squeeze=False))
    fig.subplots_adjust(
        left=left_margin,
        right=right_margin,
        top=top_margin,
        bottom=bottom_margin,
        wspace=0.28,
        hspace=0.12,
    )

    style_header(fig, title, subtitle, left=0.055, title_y=0.972)

    for r, (row_prepared, mode_map) in enumerate(row_records):
        is_top = (r == 0)
        is_bottom = (r == nrows - 1)
        for c_idx, mode in enumerate(modes):
            ax = axes[r, c_idx]
            prepared = mode_map.get(mode)
            if prepared is None:
                ax.set_visible(False)
                continue
            draw_component(
                fig, ax, prepared, mode, phase_lines, signed_scale, compact=True,
                show_title=is_top,
                show_xlabel=is_bottom,
                show_ylabel=(c_idx == 0),
                show_xticklabels=is_bottom,
                show_yticklabels=(c_idx == 0),
            )
        # Left-side row super-label aligned to row vertical center
        box = axes[r, 0].get_position()
        row_text = fig.text(
            0.032, 0.5 * (box.y0 + box.y1),
            _format_row_label(
                row_prepared,
                include_species=include_species_in_row,
                show_grid=show_grid_in_row,
            ),
            ha='left', va='center',
            fontsize=DEFAULTS['subtitle_size'],
            color=DEFAULTS['text_color'],
            linespacing=1.35,
        )
        row_text._cgyro_keep_size = True
        row_text._cgyro_no_wrap = True

    legend_y = 0.065 if nrows == 1 else (0.042 if nrows == 2 else 0.032)
    add_shared_legend(fig, _legend_handles(phase_lines), y=legend_y)
    note = '先重建复响应再取幅角/幅值；白点为原生节点。'
    if set(modes) & {'real', 'imag'}:
        note += ' 实虚部共用对称色标。'
    style_footnote(fig, note, left=0.055, y=0.008)
    return finish(fig, preserve_lines=True)


def comparison_pages(entries, phase_lines=True, signed_scale='symlog', max_rows=4):
    """Split multi-panel H/φ entries by species, arranging each page as Rows=cases(ky), Cols=components.

    Yields `(page_title, fig)` pairs so ions and electrons always occupy separate pages
    and a single case (ky) is never split across pages.
    """
    if not entries:
        return
    by_species = OrderedDict()
    for prepared, mode in entries:
        by_species.setdefault(prepared['species'], []).append((prepared, mode))

    for sp_idx, sp_entries in by_species.items():
        first_cfg = sp_entries[0][0]['data']['cfg']
        sp_name = species_label(first_cfg, sp_idx)

        # Group by case (ky, grid, t_end, theta, source) and preserve canonical component order
        cases = OrderedDict()
        modes_present = []
        for prepared, mode in sp_entries:
            ck = _case_key(prepared)
            if ck not in cases:
                cases[ck] = (prepared, {})
            cases[ck][1][mode] = prepared
            if mode not in modes_present:
                modes_present.append(mode)

        ordered_modes = [m for m in MODE_ORDER if m in modes_present]
        ordered_rows = [cases[k] for k in sorted(cases.keys())]

        # Check if all cases share the same velocity grid so it can be hoisted to the page subtitle
        grids = {(int(p['data']['cfg']['N_ENERGY']), int(p['data']['cfg']['N_XI'])) for p, _ in ordered_rows}
        shared_grid = next(iter(grids)) if len(grids) == 1 else None
        emaxs = {float(p['data']['cfg']['E_MAX']) for p, _ in ordered_rows}
        shared_emax = next(iter(emaxs)) if len(emaxs) == 1 else None

        total_pages = max(1, (len(ordered_rows) + max_rows - 1) // max_rows)
        for page_idx, offset in enumerate(range(0, len(ordered_rows), max_rows), 1):
            chunk = ordered_rows[offset:offset + max_rows]
            sub_parts = [f'共 {len(chunk)} 个算例']
            if shared_grid is not None:
                sub_parts.append(f'网格 {shared_grid[0]} × {shared_grid[1]}')
            if shared_emax is not None:
                sub_parts.append(f'$E_{{\\max}} = {shared_emax:g}$')
            if total_pages > 1:
                sub_parts.append(f'第 {page_idx}/{total_pages} 页')
            subtitle = '   |   '.join(sub_parts)

            title = f"{sp_name}  " + r'$H / \phi$ 速度空间响应  ($R_s = H_{s,\mathrm{code}}/\phi_{\mathrm{ref}}$)'
            fig = _render_matrix_figure(
                chunk, ordered_modes,
                title=title, subtitle=subtitle,
                phase_lines=phase_lines, signed_scale=signed_scale,
                include_species_in_row=False,
                show_grid_in_row=(shared_grid is None),
            )
            page_label = f'H / φ 速度空间 / {sp_name}' + (f' ({page_idx}/{total_pages})' if total_pages > 1 else '')
            yield page_label, fig


def comparison_figure(entries, phase_lines=True, signed_scale='symlog', columns=2):
    """Arrange selected species/components into a publication matrix (Rows=cases, Cols=components).

    Maintains backward compatibility with callers expecting a single `Figure`.
    When all entries belong to one species (recommended via `comparison_pages`),
    the species name is hoisted to the page title. If a legacy caller passes
    mixed species into a single figure, rows are cleanly grouped by `(species, ky)`
    so modes of the same case stay paired on the same row.
    """
    if not entries:
        raise ValueError('没有可绘制的 H 响应条目')

    species_set = list(OrderedDict.fromkeys(p['species'] for p, _ in entries))
    if len(species_set) == 1:
        # Delegate directly to the per-species matrix builder (single page)
        _, fig = next(comparison_pages(
            entries, phase_lines=phase_lines, signed_scale=signed_scale, max_rows=len(entries),
        ))
        return fig

    # Legacy multi-species single-figure fallback: group rows by (species, case), cols by component
    grouped = OrderedDict()
    modes_present = []
    for prepared, mode in entries:
        rk = (prepared['species'], _case_key(prepared))
        if rk not in grouped:
            grouped[rk] = (prepared, {})
        grouped[rk][1][mode] = prepared
        if mode not in modes_present:
            modes_present.append(mode)

    ordered_modes = [m for m in MODE_ORDER if m in modes_present]
    ordered_rows = [grouped[k] for k in sorted(grouped.keys())]
    grids = {(int(p['data']['cfg']['N_ENERGY']), int(p['data']['cfg']['N_XI'])) for p, _ in ordered_rows}
    shared_grid = next(iter(grids)) if len(grids) == 1 else None
    subtitle = (
        f"网格 {shared_grid[0]} × {shared_grid[1]}   |   按物种与算例分行，按分量分列"
        if shared_grid else '按物种与算例分行，按分量分列'
    )
    return _render_matrix_figure(
        ordered_rows, ordered_modes,
        title=r'$H / \phi$ 速度空间响应  ($R_s = H_{s,\mathrm{code}}/\phi_{\mathrm{ref}}$)',
        subtitle=subtitle,
        phase_lines=phase_lines, signed_scale=signed_scale,
        include_species_in_row=True,
        show_grid_in_row=(shared_grid is None),
    )


class HExplorer:
    def __init__(self, app, parent):
        self.app = app
        self.info = None
        self.prepared = None
        self.canvas = None
        self.toolbar = None
        self.fig = None
        self.pending_selection = None
        self.source = tk.StringVar()
        self.frame = tk.StringVar(value='-1')
        self.theta = tk.StringVar(value='0')
        self.species = tk.StringVar(value='0')
        self.view = tk.StringVar(value='四图对照')
        self.pixels = tk.StringVar(value='512')
        self.scale = tk.StringVar(value='symlog')
        self.lines = tk.BooleanVar(value=True)
        top = ttk.Frame(parent)
        top.pack(fill='x')
        ttk.Entry(top, textvariable=self.source).pack(side='left', fill='x', expand=True, padx=(0, 6))
        app.button(top, '算例目录', self.browse)
        app.button(top, '响应 NPZ', self.browse_npz)
        app.button(top, '读取目录信息', self.inspect)
        actions = FlowRow(parent)
        actions.pack(side='bottom', fill='x', pady=(6, 0))
        app.button(actions, '读取切片并绘图', self.draw, True)
        app.button(actions, '导出 PDF / PNG', self.export_figure)
        app.button(actions, '导出切片 NPZ', self.export_data)
        app.button(actions, '来源信息', self.provenance)
        app.button(actions, '清空内存缓存', self.clear)
        content = ttk.Frame(parent)
        content.pack(fill='both', expand=True, pady=7)
        content.columnconfigure(0, minsize=290)
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)
        sidebar = ScrollFrame(content, width=290)
        side = sidebar.body
        sidebar.grid(row=0, column=0, sticky='nsew')
        self.preview = ttk.Frame(content, width=1)
        self.preview.grid(row=0, column=1, sticky='nsew', padx=(10, 0))
        self.preview.pack_propagate(False)
        self.sidebar = sidebar
        ttk.Label(side, text='H / φ 速度空间', font=(app.family, 12, 'bold')).pack(anchor='w', pady=(0, 12))
        ttk.Label(side, text='打开目录只读取元数据。\n改变选项后点击下方绘图。', style='Hint.TLabel').pack(anchor='w', pady=(0, 10))
        self.summary = tk.StringVar(value='选择含 bin.cgyro.hb 的算例，\n也支持缓存末帧及响应 NPZ。')
        ttk.Label(side, textvariable=self.summary, wraplength=245, justify='left').pack(anchor='w', pady=8)
        self.frame_box = self.combo(side, '帧索引（从 0 开始；-1 为末帧）', self.frame, [])
        self.time_label = tk.StringVar()
        ttk.Label(side, textvariable=self.time_label, style='Hint.TLabel').pack(anchor='w')
        self.frame.trace_add('write', lambda *_: self.frame_hint())
        self.theta_box = self.combo(side, 'θ 节点', self.theta, [])
        self.species_box = self.combo(side, '物种索引（从 0 开始）', self.species, [])
        self.combo(side, '图像', self.view, list(VIEWS), True)
        self.combo(side, '采样宽度（不改变原生网格）', self.pixels, ['256', '512', '768'], True)
        self.combo(side, '实部 / 虚部色标', self.scale, ['symlog', 'linear'], True)
        ttk.Checkbutton(side, text='叠加 ±π/2 等相位线', variable=self.lines).pack(anchor='w', pady=10)
        ttk.Label(
            self.preview,
            text='按需读取单帧、单 θ、单物种\n\n支持大型 H 文件原位诊断，不导入 OMFIT 项目',
            justify='center', style='Hint.TLabel',
        ).pack(expand=True)

    def combo(self, parent, label, var, values, readonly=False):
        ttk.Label(parent, text=label).pack(anchor='w', pady=(9, 3))
        box = ttk.Combobox(parent, textvariable=var, values=values, width=28, state='readonly' if readonly else 'normal')
        box.pack(anchor='w', fill='x')
        return box

    def browse(self):
        p = filedialog.askdirectory(parent=self.app)
        if p:
            self.source.set(p)
            self.inspect()

    def browse_npz(self):
        p = filedialog.askopenfilename(parent=self.app, filetypes=[('复响应', '*.npz')])
        if p:
            self.source.set(p)
            self.inspect()

    def inspect(self):
        source = self.source.get().strip()
        if not source:
            raise ValueError('请先选择算例')

        def done(info):
            self.info = info
            self.loaded_source = source
            n = info['count']
            self.frame_box.configure(values=['-1', '0', str(n - 1)])
            self.frame.set('-1')
            self.theta_box.configure(values=[f'{i}: {v:.6g} rad' for i, v in enumerate(info['theta'])])
            i = int(np.argmin(abs(info['theta'])))
            self.theta.set(f'{i}: {info["theta"][i]:.6g} rad')
            values = [f'{s}: Z={info["cfg"].get(f"Z_{s + 1}", "?")}' for s in info['species']]
            self.species_box.configure(values=values)
            self.species.set(next(
                (v for s, v in zip(info['species'], values) if info['cfg'].get(f'Z_{s + 1}') == -1),
                values[0],
            ))
            text = (
                f"{n} 个完整可读时刻\nt={info['time'][0]:g} … {info['time'][n - 1]:g}\n"
                f"{info['cfg']['N_ENERGY']} × {info['cfg']['N_XI']}"
            )
            summary = info['summary']
            if 'H_GiB' in summary:
                text += f"\nH 文件 {summary['H_GiB']:.3f} GiB\nH: complex64 / 只读映射"
            if summary.get('ignored_partial_H_bytes') or summary.get('ignored_partial_field_bytes'):
                text += '\n末尾未完整写入的帧已排除'
            self.summary.set(text)
            if self.pending_selection and self.pending_selection.get('source') == source:
                saved = self.pending_selection
                for name in ('frame', 'theta', 'species'):
                    getattr(self, name).set(saved.get(name, getattr(self, name).get()))
            self.pending_selection = None
            self.frame_hint()

        self.app.run('读取 H 文件目录信息', lambda: describe(source), done)

    def frame_hint(self):
        try:
            f = int(self.frame.get())
            f = self.info['count'] - 1 if f == -1 else f
            self.time_label.set(f"t = {self.info['time'][f]:g}" if 0 <= f < self.info['count'] else '超出完整帧范围')
        except (ValueError, TypeError, KeyError):
            self.time_label.set('')

    def draw(self):
        if not self.info or self.source.get().strip() != self.loaded_source:
            raise ValueError('请先读取当前目录信息')
        frame = int(self.frame.get())
        theta = int(self.theta.get().split(':')[0])
        species = int(self.species.get().split(':')[0])
        pixels = int(self.pixels.get())
        if pixels not in (256, 512, 768):
            raise ValueError('请选择 256、512 或 768')
        opts = dict(view=VIEWS[self.view.get()], phase_lines=self.lines.get(), signed_scale=self.scale.get())
        source = self.loaded_source

        def done(prepared):
            self.prepared = prepared
            self.display_options = opts
            self.show(figure(prepared, **opts))

        self.app.run('读取并重建所选 H 切片', lambda: prepare(source, frame, theta, species, pixels), done)

    def show(self, fig):
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
        for child in self.preview.winfo_children():
            child.destroy()
        if self.fig:
            self.fig.clear()
        self.fig = fig
        self.canvas = FigureCanvasTkAgg(fig, master=self.preview)
        self.toolbar = NavigationToolbar2Tk(self.canvas, self.preview, pack_toolbar=False)
        self.toolbar.update()
        self.toolbar.pack(side='bottom', fill='x')
        self.canvas.get_tk_widget().pack(fill='both', expand=True)
        self.canvas.draw()

    def export_figure(self):
        if not self.fig:
            raise ValueError('请先绘图')
        p = filedialog.asksaveasfilename(
            parent=self.app, defaultextension='.pdf', initialfile='CGYRO_H_slice.pdf',
            filetypes=[('PDF', '*.pdf'), ('PNG', '*.png'), ('SVG', '*.svg')],
        )
        if p:
            self.fig.savefig(p, dpi=DEFAULTS['export_dpi'], facecolor='white')
            dump(
                Path(p).with_suffix('.provenance.json'),
                dict(**self.provenance_record(), display=self.display_options, pixels=self.prepared['pixels']),
            )
            self.app.status.set('已导出当前预览及来源信息：' + p)

    def provenance_record(self):
        if not self.prepared:
            raise ValueError('请先绘图')
        return dict(source=self.prepared['source'], metadata=self.prepared['data']['meta'], config=self.prepared['data']['cfg'])

    def provenance(self):
        self.app.text_dialog('当前图像的数据来源', self.provenance_record())

    def export_data(self):
        if not self.prepared:
            raise ValueError('请先绘图')
        p = filedialog.asksaveasfilename(
            parent=self.app, defaultextension='.npz', initialfile='CGYRO_H_slice.npz',
            filetypes=[('复响应切片', '*.npz')],
        )
        if p:
            hreader.export_slice(p, self.prepared['data'])
            self.app.status.set('已导出所选切片：' + p)

    def clear(self):
        hreader.CACHE.clear()
        self.app.status.set('H 切片缓存已清空')

    def workspace(self):
        return {k: getattr(self, k).get() for k in ('source', 'frame', 'theta', 'species', 'view', 'pixels', 'scale', 'lines')}

    def restore(self, record):
        for k in ('source', 'frame', 'theta', 'species', 'view', 'pixels', 'scale', 'lines'):
            if k in record:
                getattr(self, k).set(record[k])
        self.pending_selection = record
        self.info = None
        self.summary.set('已恢复路径和选项；点击读取目录信息以检查数据。')
