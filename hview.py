"""Native H explorer: lightweight navigation, explicit bounded reads, shared preview/export.

Unified multi-panel layout (v0.5.7):
- Paginates strictly by distinct `ky` (`comparison_pages`): different `ky` values
  never share a page, and a single parameter case is never split across pages.
- Within each `ky` page, Columns = different parameter cases for that `ky`.
- Rows = species × component in canonical order:
    Row 0: 离子幅值 (log10|R_s|)
    Row 1: 离子幅角 (幅角 rad)
    Row 2: 电子幅值 (log10|R_s|)
    Row 3: 电子幅角 (幅角 rad)
  (and additional ion species or real/imag components follow the same order).
"""
from collections import OrderedDict
import json
from pathlib import Path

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
from numerics.velocity import (
    PHASE_CMAP, PHASE_NORM, Snapshot, add_phase_lines,
    draw_panel, log10_amplitude, snapshot_panel,
)
try:
    from ui_layout import ScrollFrame, FlowRow
except Exception:
    ScrollFrame = FlowRow = None

from plot_style import (
    CMAP, DEFAULTS, add_shared_legend, configure, finish,
    panel_size, style_footnote, style_header,
)

VIEWS = {'对数幅值 + 幅角': 'phase_amplitude', '实部 + 虚部': 'real_imag', '四图对照': 'all'}
MODE_ORDER = ('amplitude', 'phase', 'real', 'imag')
MODE_LABELS = {
    'amplitude': r'$\log_{10}|R_s|$',
    'phase': '幅角 (rad)',
    'real': r'$\mathrm{Re}\,R_s$',
    'imag': r'$\mathrm{Im}\,R_s$',
}
MODE_SHORT_LABELS = {
    'amplitude': '幅值',
    'phase': '幅角',
    'real': '实部',
    'imag': '虚部',
}
DEFAULT_MAX_COLS = 4


def species_label(cfg: dict, species_index: int) -> str:
    """Return human-readable Chinese label for a species index."""
    return '电子' if cfg.get(f'Z_{species_index + 1}', 1) < 0 else f'离子 {species_index + 1}'


def _species_sort_key(cfg: dict, species_index: int) -> tuple[int, int]:
    """Order ions (Z > 0) before electrons (Z < 0), preserving species index within each group."""
    is_electron = 1 if cfg.get(f'Z_{species_index + 1}', 1) < 0 else 0
    return (is_electron, int(species_index))


def _ky_key(prepared: dict) -> float:
    return round(float(prepared['data']['cfg'].get('KY', 0.0)), 6)


def _column_key(prepared: dict) -> tuple:
    """Stable sorting/grouping key for one parameter column within a fixed `ky` page."""
    cfg = prepared['data']['cfg']
    meta = prepared['data'].get('meta', {})
    return (
        int(cfg.get('N_ENERGY', 0)),
        int(cfg.get('N_XI', 0)),
        round(float(cfg.get('E_MAX', 0.0)), 6),
        round(float(cfg.get('BETAE_UNIT', 0.0)), 8),
        round(float(cfg.get('NU_EE', 0.0)), 8),
        round(float(cfg.get('SCALE_TRAP', 1.0)), 6),
        round(float(meta.get('t_end', 0.0)), 6),
        round(float(meta.get('theta', 0.0)), 6),
        prepared.get('case_index', -1),
        str(prepared.get('source', '')),
    )


def _extract_case_params(prepared: dict) -> dict:
    cfg = prepared['data']['cfg']
    meta = prepared['panel'].case.meta
    return {
        'grid': (int(cfg.get('N_ENERGY', 0)), int(cfg.get('N_XI', 0))),
        'emax': float(cfg.get('E_MAX', 0.0)),
        'beta': float(cfg.get('BETAE_UNIT', 0.0)),
        'nu': float(cfg.get('NU_EE', 0.0)),
        'trap': float(cfg.get('SCALE_TRAP', 1.0)),
        't_end': float(meta.get('t_end', 0.0)),
        'theta': float(meta.get('theta', 0.0)),
        'gamma': meta.get('gamma'),
    }


def _varying_input_keys(records):
    """Compare lightweight configs across a whole ky group, including other pages."""
    configs = [record['data']['cfg'] for record in records]
    names = set().union(*(cfg.keys() for cfg in configs))
    return sorted(
        name for name in names if name != 'KY' and len({
            json.dumps(cfg.get(name), sort_keys=True, default=str) for cfg in configs
        }) > 1
    )


def _case_label(prepared):
    meta = prepared['data'].get('meta', {})
    source = str(meta.get('case') or prepared.get('source', ''))
    name = Path(source).name
    index = prepared.get('case_index')
    return f'#{index + 1} {name}' if index is not None and index >= 0 else name


def _input_value(value):
    if value is None:
        return '—'
    return format(value, '.12g') if isinstance(value, (int, float)) else str(value)


def _shared_and_column_headers(col_samples: list[dict], varying_keys=None) -> tuple[list[str], list[str]]:
    """Hoist parameters shared by all columns to the subtitle; put differing parameters in column headers."""
    params = [_extract_case_params(sample) for sample in col_samples]
    varying = {
        key: len({p[key] for p in params}) > 1
        for key in ('grid', 'emax', 'beta', 'nu', 'trap', 't_end', 'theta')
    }
    varying_keys = set(_varying_input_keys(col_samples) if varying_keys is None else varying_keys)
    displayed_keys = {
        'grid': {'N_ENERGY', 'N_XI'}, 'emax': {'E_MAX'},
        'beta': {'BETAE_UNIT'}, 'nu': {'NU_EE'}, 'trap': {'SCALE_TRAP'},
    }
    for key, names in displayed_keys.items():
        varying[key] |= bool(names & varying_keys)
    extra_keys = sorted(varying_keys - set().union(*displayed_keys.values()))
    p0 = params[0]
    shared_parts = []
    if not varying['grid']:
        shared_parts.append(f"网格 {p0['grid'][0]} × {p0['grid'][1]}")
    if not varying['emax'] and p0['emax']:
        shared_parts.append(f"$E_{{\\max}} = {p0['emax']:g}$")
    if not varying['beta']:
        shared_parts.append(f"$\\beta = {p0['beta']:g}$")
    if not varying['nu']:
        shared_parts.append(f"$\\nu_{{ee}} = {p0['nu']:g}$")
    if not varying['trap'] and abs(p0['trap'] - 1.0) > 1e-12:
        shared_parts.append(f"SCALE_TRAP = {p0['trap']:g}")
    if not varying['theta']:
        shared_parts.append(f"$\\theta = {p0['theta']:.4g}$")

    headers = []
    for idx, (p, sample) in enumerate(zip(params, col_samples), 1):
        line1 = []
        line2 = []
        if varying['grid']:
            line1.append(f"网格 {p['grid'][0]}×{p['grid'][1]}")
        if varying['emax']:
            line1.append(f"$E_{{\\max}}={p['emax']:g}$")
        if varying['beta']:
            line1.append(f"$\\beta={p['beta']:g}$")
        if varying['nu']:
            line1.append(f"$\\nu_{{ee}}={p['nu']:g}$")
        if varying['trap']:
            line1.append(f"TRAP={p['trap']:g}")
        if varying['t_end'] or not line1:
            line2.append(f"$t={p['t_end']:g}$")
        if varying['theta']:
            line2.append(f"$\\theta={p['theta']:.4g}$")
        if p['gamma'] is not None:
            line2.append(f"$\\gamma={float(p['gamma']):.4f}$")
        line1.extend(f"{key}={_input_value(sample['data']['cfg'].get(key))}" for key in extra_keys)
        parts = [_case_label(sample) or f'算例 {idx}']
        parts.extend(', '.join(line1[start:start + 2]) for start in range(0, len(line1), 2))
        if line2:
            parts.append(', '.join(line2))
        headers.append('\n'.join(parts))
    return shared_parts, headers


def _format_row_superlabel(cfg: dict, species_index: int, mode: str) -> str:
    """Format left-side row header such as '离子 1\\n幅值\\nlog10|R_s|'."""
    sp_name = species_label(cfg, species_index)
    short = MODE_SHORT_LABELS.get(mode, mode)
    unit = MODE_LABELS[mode]
    return f'{sp_name}{short}\n{unit}'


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


def prepare(source, frame, theta, species, pixels, *, case_index=None):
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
    meta = dict(d['meta'])
    meta.setdefault('case', str(p))
    meta.setdefault('ky', d['cfg']['KY'])
    meta.setdefault('status', 'unknown')
    meta.setdefault('t_end', float(d['time'][0]))
    snap = Snapshot(meta, np.sqrt(d['energy']), d['xi'], d['response'])
    panel = snapshot_panel(snap, d['cfg']['E_MAX'], pixels, species=0)
    record = dict(data=d, panel=panel, source=str(p), species=species, pixels=pixels)
    if case_index is not None:
        record['case_index'] = case_index
    return record


def draw_component(
    fig, ax, prepared, mode, phase_lines=True, signed_scale='symlog', compact=False,
    *, show_title=True, title_text=None, show_xlabel=True, show_ylabel=True,
    show_xticklabels=True, show_yticklabels=True,
):
    """Draw one velocity-space component panel with publication-grade colorbar and labels."""
    from matplotlib.colors import Normalize, SymLogNorm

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
        ax.set_title(
            MODE_LABELS[mode] if title_text is None else title_text,
            fontsize=DEFAULTS['panel_title_size'], fontweight='semibold', pad=7,
        )
    else:
        ax.set_title('')

    cax = ax.inset_axes([1.028, 0.02, 0.038, 0.96]) if compact else ax.inset_axes([1.03, 0.02, 0.042, 0.96])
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
        else ['amplitude', 'phase'] if view == 'phase_amplitude'
        else ['real', 'imag'] if view == 'real_imag'
        else ['amplitude', 'phase', 'real', 'imag']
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
        wspace=0.36,
        hspace=0.32,
    )

    s_name = species_label(c, prepared['species'])
    style_header(
        fig,
        s_name + r' $H / \phi$ 速度空间响应 ($R_s = H_{s,\mathrm{code}}/\phi_{\mathrm{ref}}$)',
        f"$k_y={c['KY']:g}$  |  {int(c['N_ENERGY'])} × {int(c['N_XI'])}  |  "
        f"$E_{{\\max}}={c['E_MAX']:g}$  |  $t={meta['t_end']:g}$  |  "
        f"$\\theta={meta['theta']:.5g}\\ \\mathrm{{rad}}$  |  $x=0$",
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
    note = '先重建复响应再取幅值/幅角；白点为原生节点。'
    if set(modes) & {'real', 'imag'}:
        note += ' 实虚部共用对称色标；' + (
            'symlog 线性阈值 = 最大绝对值的 1‰。' if signed_scale == 'symlog' else '线性色标。'
        )
    style_footnote(fig, note, left=0.09 if ncols > 1 else 0.14, y=0.015)
    return finish(fig, preserve_lines=True)


def _matrix_margins(nrows: int, ncols: int) -> dict:
    """Compute clean publication margins for a (species×mode) × (parameter-case) matrix."""
    left = 0.25 if ncols == 1 else (0.155 if ncols == 2 else (0.125 if ncols == 3 else 0.105))
    right = 0.875 if ncols == 1 else (0.915 if ncols == 2 else 0.935)
    top = 0.76 if nrows == 1 else (0.835 if nrows == 2 else (0.865 if nrows == 3 else 0.885))
    bottom = 0.24 if nrows == 1 else (0.155 if nrows == 2 else (0.125 if nrows == 3 else 0.105))
    wspace = 0.36 if ncols <= 2 else 0.38
    hspace = 0.14 if nrows <= 3 else 0.13
    return dict(left=left, right=right, top=top, bottom=bottom, wspace=wspace, hspace=hspace)


def _render_ky_matrix_figure(
    row_specs: list[tuple[int, str, dict]],
    col_records: list[dict],
    col_headers: list[str],
    *,
    title: str,
    subtitle: str,
    phase_lines: bool = True,
    signed_scale: str = 'symlog',
    footnote: str | None = None,
):
    """Render one `ky` page: Rows = (ion amp, ion phase, electron amp, electron phase), Cols = parameter cases."""
    configure()
    from matplotlib.figure import Figure

    nrows = len(row_specs)
    ncols = len(col_records)
    margins = _matrix_margins(nrows, ncols)
    extra_w = 0.75 if ncols == 1 else 0.55
    extra_h = 0.35 if nrows >= 4 else 0.20

    width, height = panel_size(nrows, ncols, report=True, velocity=True, extra_width=extra_w, extra_height=extra_h)
    header_lines = max(len(text.splitlines()) for text in col_headers)
    header_space = 0.18 * max(0, header_lines - 2)
    # Keep the data panels at their original size when parameter labels need more room.
    for edge in ('top', 'bottom'):
        margins[edge] *= height / (height + header_space)
    fig = Figure(
        figsize=(width, height + header_space),
        dpi=DEFAULTS['figure_dpi'],
    )
    axes = np.asarray(fig.subplots(nrows, ncols, squeeze=False))
    fig.subplots_adjust(**margins)

    header_left = 0.045 if ncols > 1 else 0.06
    style_header(fig, title, subtitle, left=header_left, title_y=0.975)

    for r, (sp_idx, mode, sp_cfg) in enumerate(row_specs):
        is_top = (r == 0)
        is_bottom = (r == nrows - 1)
        for c_idx, cell_map in enumerate(col_records):
            ax = axes[r, c_idx]
            prepared = cell_map.get((sp_idx, mode))
            if prepared is None:
                ax.set_visible(False)
                continue
            draw_component(
                fig, ax, prepared, mode, phase_lines, signed_scale, compact=True,
                show_title=is_top,
                title_text=col_headers[c_idx] if is_top else None,
                show_xlabel=is_bottom,
                show_ylabel=(c_idx == 0),
                show_xticklabels=is_bottom,
                show_yticklabels=(c_idx == 0),
            )

        # Left-side row super-label aligned to the row's vertical center
        box = axes[r, 0].get_position()
        row_text = fig.text(
            0.025 if ncols > 1 else 0.035,
            0.5 * (box.y0 + box.y1),
            _format_row_superlabel(sp_cfg, sp_idx, mode),
            ha='left', va='center',
            fontsize=DEFAULTS['subtitle_size'],
            fontweight='semibold',
            color=DEFAULTS['text_color'],
            linespacing=1.35,
        )
        row_text._cgyro_keep_size = True
        row_text._cgyro_no_wrap = True

    legend_y = 0.065 if nrows == 1 else (0.044 if nrows == 2 else (0.034 if nrows == 3 else 0.028))
    add_shared_legend(fig, _legend_handles(phase_lines), y=legend_y)
    modes_used = {mode for _, mode, _ in row_specs}
    note = footnote or '先重建复响应再取幅值/幅角；白点为原生节点。'
    if modes_used & {'real', 'imag'}:
        note += ' 实虚部共用对称色标。'
    style_footnote(fig, note, left=header_left, y=0.007)
    return finish(fig, preserve_lines=True)


def _paginate_columns(columns: list, max_cols: int) -> list[list]:
    """Split columns into balanced chunks of at most `max_cols` without creating 1-column orphans."""
    max_cols = max(1, int(max_cols))
    n = len(columns)
    if n <= max_cols:
        return [columns]
    npages = (n + max_cols - 1) // max_cols
    base, rem = divmod(n, npages)
    chunks = []
    start = 0
    for i in range(npages):
        size = base + (1 if i < rem else 0)
        chunks.append(columns[start:start + size])
        start += size
    return chunks


def _prepare_page_columns(columns, prepare_entry):
    """Load each case/species once on this page, shared by its component rows."""
    cache = {}
    loaded = []
    for cells in columns:
        page_cells = {}
        for key, record in cells.items():
            identity = id(record)
            if identity not in cache:
                cache[identity] = prepare_entry(record)
            page_cells[key] = cache[identity]
        loaded.append(page_cells)
    return loaded


def comparison_pages(
    entries, phase_lines=True, signed_scale='symlog', max_cols=DEFAULT_MAX_COLS, footnote=None,
    *, prepare_entry=None,
):
    """Paginate H/φ velocity-space entries by distinct `ky`.

    Layout contract:
    - Each distinct `ky` starts on a new page (paginated horizontally only when
      a single `ky` has more than `max_cols` parameter cases).
    - Columns = different parameter cases sharing that `ky`.
    - Rows = species × component in canonical order:
      离子幅值 -> 离子幅角 -> 电子幅值 -> 电子幅角 (plus real/imag if requested).
    When prepare_entry is supplied, entries contain only metadata until their page
    is rendered. The consumer must save/release each figure before requesting another.
    """
    if not entries:
        return

    by_ky = OrderedDict()
    for prepared, mode in entries:
        by_ky.setdefault(_ky_key(prepared), []).append((prepared, mode))

    for ky_val in sorted(by_ky.keys()):
        ky_entries = by_ky[ky_val]
        cols_map = OrderedDict()
        row_keys = {}
        for prepared, mode in ky_entries:
            ck = _column_key(prepared)
            cols_map.setdefault(ck, {})[(prepared['species'], mode)] = prepared
            rk = (prepared['species'], mode)
            if rk not in row_keys:
                row_keys[rk] = prepared['data']['cfg']

        ordered_cols = [cols_map[k] for k in sorted(cols_map.keys())]
        varying_keys = _varying_input_keys([next(iter(cells.values())) for cells in ordered_cols])
        mode_rank = {m: i for i, m in enumerate(MODE_ORDER)}
        ordered_rows = [
            (sp_idx, mode, row_keys[(sp_idx, mode)])
            for sp_idx, mode in sorted(
                row_keys.keys(),
                key=lambda item: (_species_sort_key(row_keys[item], item[0]), mode_rank.get(item[1], 99)),
            )
        ]

        col_chunks = _paginate_columns(ordered_cols, max_cols)
        total_pages = len(col_chunks)
        for page_idx, chunk in enumerate(col_chunks, 1):
            page_columns = _prepare_page_columns(chunk, prepare_entry) if prepare_entry else chunk
            samples = [next(iter(cell_map.values())) for cell_map in page_columns]
            shared_parts, col_headers = _shared_and_column_headers(samples, varying_keys)
            sub_parts = [f"$k_y = {ky_val:g}$"]
            if len(chunk) > 1:
                sub_parts.append(f'共 {len(chunk)} 组参数（按列对比）')
            sub_parts.extend(shared_parts)
            if total_pages > 1:
                sub_parts.append(f'第 {page_idx}/{total_pages} 页')

            title = r'$H / \phi$ 速度空间响应 ($R_s = H_{s,\mathrm{code}}/\phi_{\mathrm{ref}}$)'
            fig = _render_ky_matrix_figure(
                ordered_rows,
                page_columns,
                col_headers,
                title=title,
                subtitle='  |  '.join(sub_parts),
                phase_lines=phase_lines,
                signed_scale=signed_scale,
                footnote=footnote,
            )
            page_label = f'H / φ 速度空间 / ky={ky_val:g}' + (
                f' ({page_idx}/{total_pages})' if total_pages > 1 else ''
            )
            yield page_label, fig
            del page_columns, samples, fig


def comparison_figure(entries, phase_lines=True, signed_scale='symlog', columns=DEFAULT_MAX_COLS):
    """Single-page convenience wrapper around `comparison_pages` for backward compatibility."""
    if not entries:
        raise ValueError('没有可绘制的 H 响应条目')
    ky_values = {_ky_key(p) for p, _ in entries}
    if len(ky_values) > 1:
        cols_map = OrderedDict()
        row_keys = {}
        for prepared, mode in entries:
            ck = (_ky_key(prepared), _column_key(prepared))
            cols_map.setdefault(ck, {})[(prepared['species'], mode)] = prepared
            rk = (prepared['species'], mode)
            if rk not in row_keys:
                row_keys[rk] = prepared['data']['cfg']
        ordered_cols = [cols_map[k] for k in sorted(cols_map.keys())]
        mode_rank = {m: i for i, m in enumerate(MODE_ORDER)}
        ordered_rows = [
            (sp_idx, mode, row_keys[(sp_idx, mode)])
            for sp_idx, mode in sorted(
                row_keys.keys(),
                key=lambda item: (_species_sort_key(row_keys[item], item[0]), mode_rank.get(item[1], 99)),
            )
        ]
        samples = [next(iter(cell_map.values())) for cell_map in ordered_cols]
        shared_parts, base_headers = _shared_and_column_headers(samples)
        col_headers = [
            f"$k_y={s['data']['cfg']['KY']:g}$\n{h}" for s, h in zip(samples, base_headers)
        ]
        return _render_ky_matrix_figure(
            ordered_rows,
            ordered_cols,
            col_headers,
            title=r'$H / \phi$ 速度空间响应 ($R_s = H_{s,\mathrm{code}}/\phi_{\mathrm{ref}}$)',
            subtitle='  |  '.join(shared_parts) if shared_parts else '按算例分列，按物种与分量分行',
            phase_lines=phase_lines,
            signed_scale=signed_scale,
        )
    _, fig = next(comparison_pages(
        entries, phase_lines=phase_lines, signed_scale=signed_scale, max_cols=max(len(entries), columns),
    ))
    return fig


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
                f"{n} 个完整可读时刻\nt={info['time'][0]:g} ... {info['time'][n - 1]:g}\n"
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
