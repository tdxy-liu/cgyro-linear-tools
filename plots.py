"""Report contract: native-data comparisons, explicit statistics, editable PDF.

Unified multi-panel layouts (v0.5.7):
- `velocity_pages`: delegates to `hview.comparison_pages`, paginating strictly by
  distinct `ky` with Columns = parameter cases sharing that `ky`, and Rows =
  离子幅值 -> 离子幅角 -> 电子幅值 -> 电子幅角.
- `frequency_pages`, `heatmaps`, `time_pages`, `dmd_page`: unified publication margins,
  tightened subplot spacing, MathText axis labels, and shared legends.
- No import-time matplotlib backend mutation or rcParams side effects.
"""
import csv
import io
import math
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from matplotlib.figure import Figure

from plot_style import (
    COLORS, CMAP, DEFAULTS, add_shared_legend, configure, finish,
    panel_size, style_footnote, style_header,
)
from core import DATA, dump
from diagnostics import load_result, summarize, physical_key, dmd
from numerics.velocity import Snapshot, snapshot_panel
import hview

STATUS = {
    'freq_stop': '频率停止',
    'time_limit': '达到时间上限',
    'incomplete': '尚未结束',
    'unknown': '停止原因未知',
}
TOC_ITEMS_PER_PAGE = 18
DEFAULT_VELOCITY_MAX_COLS = 4


def settings(cfg):
    return (
        f"$k_y={cfg['KY']:g}$  |  $E_{{\\max}}={cfg['E_MAX']:g}$  |  "
        f"$\\beta={cfg['BETAE_UNIT']:g}$  |  $\\nu_{{ee}}={cfg['NU_EE']:g}$  |  "
        f"SCALE_TRAP={cfg.get('SCALE_TRAP', 1):g}"
    )


def header(fig, title, sub, *, left=0.07):
    return style_header(fig, title, sub, left=left)


def refs(data, grid=(24, 48)):
    result = {}
    for d in data:
        if d['status'] == 'freq_stop' and (d['cfg']['N_ENERGY'], d['cfg']['N_XI']) == tuple(grid):
            key = physical_key(d['cfg'])
            if key in result:
                raise ValueError(f'同一物理设置有多份 {grid[0]}×{grid[1]} 参考；请选择其中一份')
            result[key] = d
    return result


def frequency_pages(data, axis):
    configure()
    groups = defaultdict(list)
    for d in data:
        groups[physical_key(d['cfg'], [axis])].append(d)
    for entries in groups.values():
        fig = Figure(figsize=panel_size(1, 2, report=True), dpi=DEFAULTS['figure_dpi'])
        axes = fig.subplots(1, 2)
        fig.subplots_adjust(left=0.09, right=0.97, bottom=0.24, top=0.77, wspace=0.28)
        c = entries[0]['cfg']
        subtitle = settings(c) + f'  |  横轴：{axis}'
        header(fig, '线性实频与增长率', subtitle, left=0.09)
        lines = defaultdict(list)
        for d in entries:
            key = tuple((k, d['cfg'][k]) for k in ('N_ENERGY', 'N_XI') if k != axis)
            lines[key].append(d)
        legend_handles = []
        for j, (key, ds) in enumerate(sorted(lines.items())):
            ds.sort(key=lambda d: d['cfg'][axis])
            color = COLORS[j % len(COLORS)]
            label = ' × '.join(f'{k}={v:g}' for k, v in key) if key else '算例'
            x = [d['cfg'][axis] for d in ds]
            unique = len(x) == len(set(x))
            # Compute summary statistics once per series rather than once per subplot axis.
            rows = [summarize(d) for d in ds]
            for k, ax in enumerate(axes):
                metric = ('omega', 'gamma')[k]
                y = [r[metric] for r in rows]
                line, = ax.plot(
                    x, y, color=color, ls='-' if unique and len(x) > 1 else '',
                    label=label, lw=DEFAULTS['line_width'],
                )
                if k == 0:
                    legend_handles.append(line)
                for xx, yy, row in zip(x, y, rows):
                    solid = row['status'] == 'freq_stop'
                    ax.errorbar(
                        xx, yy,
                        yerr=[[yy - row[metric + '_min']], [row[metric + '_max'] - yy]],
                        fmt='o', color=color, mfc=color if solid else 'white',
                        ms=DEFAULTS['marker_size'], capsize=3, lw=DEFAULTS['line_width'],
                    )
        for ax, ylabel, ptitle in zip(
            axes,
            (r'$\omega_r a / c_{sD}$', r'$\gamma a / c_{sD}$'),
            ('实频', '增长率'),
        ):
            ax.set_title(ptitle, fontsize=DEFAULTS['panel_title_size'], fontweight='semibold', pad=6)
            ax.set_xlabel(axis, fontsize=DEFAULTS['label_size'])
            ax.set_ylabel(ylabel, fontsize=DEFAULTS['label_size'])
            ax.grid(axis='y')
        if legend_handles:
            add_shared_legend(fig, legend_handles, y=0.068, ncol=min(5, len(legend_handles)))
        style_footnote(
            fig,
            '实心：频率停止，取末帧；空心：未频率收敛，取末 20 次输出均值；误差棒为该窗口最小-最大范围。',
            left=0.09, y=0.015,
        )
        yield '实频 / 增长率 / ' + settings(c), finish(fig)


def heatmaps(data, reference):
    configure()
    groups = defaultdict(list)
    for d in data:
        groups[physical_key(d['cfg'])].append(d)
    for key, ds in groups.items():
        ref = reference.get(key)
        if ref is None or abs(ref['freq'][-1, 1]) < 1e-12:
            continue
        es = sorted({d['cfg']['N_ENERGY'] for d in ds})
        xs = sorted({d['cfg']['N_XI'] for d in ds})
        mat = np.full((len(es), len(xs)), np.nan)
        seen = set()
        for d in ds:
            cell = es.index(d['cfg']['N_ENERGY']), xs.index(d['cfg']['N_XI'])
            if cell in seen:
                raise ValueError('同一网格有重复结果，请取消重复选择')
            seen.add(cell)
            mat[cell] = 100 * (summarize(d)['gamma'] / ref['freq'][-1, 1] - 1)
        fig = Figure(figsize=panel_size(1, 1, report=True, extra_width=0.6), dpi=DEFAULTS['figure_dpi'])
        ax = fig.subplots(1, 1)
        fig.subplots_adjust(left=0.14, right=0.86, top=0.78, bottom=0.22)
        header(fig, '相对细网格末帧的增长率偏差', settings(ds[0]['cfg']), left=0.14)
        cap = max(1.0, float(np.nanmax(abs(mat))))
        im = ax.imshow(mat, cmap=CMAP, vmin=-cap, vmax=cap, aspect='auto')
        ax.set_xticks(range(len(xs)), [str(int(x)) for x in xs])
        ax.set_yticks(range(len(es)), [str(int(e)) for e in es])
        ax.set_xlabel(r'$N_\xi$', fontsize=DEFAULTS['label_size'])
        ax.set_ylabel(r'$N_E$', fontsize=DEFAULTS['label_size'])
        for (i, j), v in np.ndenumerate(mat):
            if np.isfinite(v):
                txt = ax.text(
                    j, i, f'{v:+.1f}%', ha='center', va='center',
                    color='white' if abs(v) > 0.55 * cap else DEFAULTS['text_color'],
                    fontsize=DEFAULTS['tick_size'], fontweight='semibold',
                )
                txt._cgyro_keep_size = True
        bar = fig.colorbar(im, ax=ax, fraction=0.048, pad=0.035)
        bar.set_label('相对偏差（%）', fontsize=DEFAULTS['label_size'])
        style_footnote(
            fig,
            f"参考：同物理设置 {int(ref['cfg']['N_ENERGY'])}×{int(ref['cfg']['N_XI'])}，"
            f"t={ref['t'][-1]:g}，γ={ref['freq'][-1, 1]:.6f}；空白格无所选数据。",
            left=0.14, y=0.02,
        )
        yield '网格误差 / ' + settings(ds[0]['cfg']), finish(fig)


def time_pages(data, reference, start):
    configure()
    from scipy.signal import find_peaks
    for d in data:
        if d['status'] == 'freq_stop':
            continue
        use = d['t'] >= start
        if not np.any(use):
            continue
        t = d['t'][use]
        f = d['freq'][use]
        fig = Figure(figsize=panel_size(2, 1, report=True, extra_width=0.9), dpi=DEFAULTS['figure_dpi'])
        axes = fig.subplots(2, 1, sharex=True)
        fig.subplots_adjust(left=0.15, right=0.96, top=0.84, bottom=0.14, hspace=0.14)
        c = d['cfg']
        header(
            fig, '未收敛算例的频率时间演化',
            settings(c) + f"  |  {int(c['N_ENERGY'])}×{int(c['N_XI'])}",
            left=0.15,
        )
        ylabels = (r'$\omega_r a / c_{sD}$', r'$\gamma a / c_{sD}$')
        for k, ax in enumerate(axes):
            ax.plot(t, f[:, k], c=COLORS[0], lw=DEFAULTS['line_width'], label='当前算例')
            ax.grid(axis='y')
            ax.set_ylabel(ylabels[k], fontsize=DEFAULTS['label_size'])
        ref = reference.get(physical_key(c))
        if ref is not None:
            ref_lbl = f"{int(ref['cfg']['N_ENERGY'])}×{int(ref['cfg']['N_XI'])} 末帧"
            for k, ax in enumerate(axes):
                ax.axhline(ref['freq'][-1, k], color=COLORS[1], ls='--', lw=1.4, label=ref_lbl)
        axes[0].legend(loc='upper right', frameon=False, fontsize=DEFAULTS['legend_size'])
        peaks, _ = find_peaks(-f[:, 1], prominence=max(float(np.ptp(f[:, 1])) * 0.05, 1e-10))
        axes[1].plot(
            t[peaks], f[peaks, 1], 'v--', color=COLORS[2],
            lw=1.3, ms=DEFAULTS['marker_size'], label='局部谷底',
        )
        for j in peaks[:12]:
            ann = axes[1].annotate(
                f't={t[j]:g}', (t[j], f[j, 1]), xytext=(0, 7),
                textcoords='offset points', ha='center', va='bottom',
                fontsize=DEFAULTS['note_size'], color=DEFAULTS['text_color'],
            )
            ann._cgyro_keep_size = True
        axes[1].set_xlabel(r'$t c_{sD} / a$', fontsize=DEFAULTS['label_size'])
        style_footnote(
            fig,
            '谷底检测：显著性 ≥ 当前展示区间增长率极差的 5%；仅标记，不平滑原始数据。',
            left=0.15, y=0.018,
        )
        yield f"时间演化 / {int(c['N_ENERGY'])}×{int(c['N_XI'])} / " + settings(c), finish(fig)


def _velocity_entries(data, ion_species):
    """Plan columns and species without allocating reconstructed velocity images."""
    entries = []
    for case_index, d in enumerate(data):
        if d['response'] is None:
            continue
        c = d['cfg']
        if not 0 <= ion_species < int(c['N_SPECIES']) or c.get(f'Z_{ion_species + 1}', 0) <= 0:
            raise ValueError('所选离子索引必须存在且电荷为正（索引从 0 开始）')
        electrons = [i for i in range(int(c['N_SPECIES'])) if c.get(f'Z_{i + 1}', 0) < 0]
        if len(electrons) > 1:
            raise ValueError('发现多个负电荷物种，不能自动确定电子')
        species_list = [ion_species] + electrons
        for sp_idx in species_list:
            m = dict(d['meta'])
            m.update(
                case=d['source'],
                ky=c['KY'],
                t_end=float(d['t'][-1]),
                status=d['status'],
                gamma=float(d['freq'][-1, 1]) if 'freq' in d and len(d['freq']) else None,
            )
            if not all(k in m for k in ('theta', 'xi_tp')):
                raise ValueError('速度空间 NPZ 缺少 theta / xi_tp')
            record = dict(
                data=dict(meta=m, cfg=c),
                source=str(d['source']),
                species=sp_idx,
                case_index=case_index,
            )
            for mode in ('amplitude', 'phase'):
                entries.append((record, mode))
    return entries


def velocity_pages(data, pixels=512, ion_species=0, phase_lines=True, max_cols=DEFAULT_VELOCITY_MAX_COLS, max_rows=None):
    """Render velocity-space response pages via the shared ky-paginated matrix layout.

    Paginates strictly by distinct `ky`, arranging different parameter cases for
    the same `ky` as columns and rows as:
    离子幅值 -> 离子幅角 -> 电子幅值 -> 电子幅角.
    """
    effective_max_cols = max_cols if max_rows is None else max_rows
    entries = _velocity_entries(data, ion_species)
    if not entries:
        return

    def load_entry(record):
        d = data[record['case_index']]
        response = d['response'][[record['species']]]
        m, c = record['data']['meta'], record['data']['cfg']
        snap = Snapshot(m, np.sqrt(d['energy']), d['xi'], response)
        panel = snapshot_panel(snap, c['E_MAX'], pixels, species=0)
        return dict(
            record, pixels=pixels, panel=panel,
            data=dict(response=response, energy=d['energy'], xi=d['xi'], meta=m, cfg=c, time=d['t'][-1:]),
        )

    footnote = '末帧瞬时响应；先重建复响应再取幅值/幅角。白点为原生节点；SCALE_TRAP 改变时品红虚线仅作原几何参考。'
    for title, fig in hview.comparison_pages(
        entries, phase_lines=phase_lines, max_cols=effective_max_cols, footnote=footnote,
        prepare_entry=load_entry,
    ):
        yield title.replace('H / φ 速度空间', '速度空间', 1), fig


def dmd_page(row, options, out):
    configure()
    record, extra = dmd(
        row['source'], int(options.get('rank', 2)), float(options.get('start', 20)),
        float(options.get('train_fraction', 0.75)),
        memory_limit_mb=options.get('native', {}).get('memory_limit_mb', 1024),
    )
    dump(out / (row['id'] + '_dmd.json'), record)
    np.savez_compressed(out / (row['id'] + '_dmd.npz'), **extra)

    fig = Figure(figsize=panel_size(1, 3, report=True), dpi=DEFAULTS['figure_dpi'])
    axes = fig.subplots(1, 3)
    fig.subplots_adjust(left=0.07, right=0.98, top=0.77, bottom=0.25, wspace=0.30)
    header(
        fig, '未收敛算例的 DMD 分解',
        settings(row['config']) + f"  |  {row['ne']}×{row['nxi']}  |  秩={record['rank_used']}",
        left=0.07,
    )
    poles = record['poles']
    amps = np.array([x['amplitude_final'] for x in poles])
    ratios = amps / max(amps.sum(), 1e-30)
    axes[0].scatter(
        [p['omega'] for p in poles], [p['gamma'] for p in poles],
        s=40 + 180 * ratios, c=np.arange(len(poles)), cmap=CMAP,
    )
    for j, p in enumerate(poles):
        right = p['omega'] > np.mean(axes[0].get_xlim())
        top = p['gamma'] > np.mean(axes[0].get_ylim())
        ann = axes[0].annotate(
            str(j + 1), (p['omega'], p['gamma']),
            xytext=(-6 if right else 6, -8 if top else 6),
            textcoords='offset points', ha='right' if right else 'left',
            va='top' if top else 'bottom', fontsize=DEFAULTS['tick_size'],
        )
        ann._cgyro_keep_size = True
    axes[0].set(xlabel=r'$\omega_r a / c_{sD}$', ylabel=r'$\gamma a / c_{sD}$')
    axes[0].set_title('复频率', fontsize=DEFAULTS['panel_title_size'], fontweight='semibold', pad=6)
    axes[0].grid(True)

    for j, a in enumerate(extra['amplitude']):
        axes[1].semilogy(extra['t'], a, label=f'分量 {j + 1}')
    axes[1].set(xlabel=r'$t c_{sD} / a$', ylabel='复电势分量范数')
    axes[1].set_title('分量演化', fontsize=DEFAULTS['panel_title_size'], fontweight='semibold', pad=6)
    axes[1].legend(frameon=False, fontsize=DEFAULTS['legend_size'])
    axes[1].grid(axis='y')

    axes[2].semilogy(extra['t'], np.maximum(extra['point_error'], 1e-16))
    axes[2].axvline(record['train_end'], color=COLORS[1], ls='--', lw=1.4)
    axes[2].set(xlabel=r'$t c_{sD} / a$', ylabel='逐帧相对误差')
    axes[2].set_title('重建与留出验证', fontsize=DEFAULTS['panel_title_size'], fontweight='semibold', pad=6)
    axes[2].grid(axis='y')

    e = record['holdout_error']['point_relative_rms']
    style_footnote(
        fig,
        f"训练至 t={record['train_end']:g}，其后数据仅用于验证（留出逐帧 RMS 相对误差：{e:.3%}）。"
        '使用完整复电势，不对 H/φ 做 DMD；模态幅值占比不是能量占比。',
        left=0.07, y=0.02,
    )
    return 'DMD / ' + row['label'], finish(fig)


def report(rows, options):
    import uuid
    import fitz

    rid = uuid.uuid4().hex[:12]
    out = DATA / 'reports' / rid
    out.mkdir(parents=True, exist_ok=True)
    kinds = options.get('kinds', ['frequency', 'velocity', 'time'])
    data = [load_result(r['source'], load_velocity='velocity' in kinds) for r in rows]
    grid = tuple(options.get('reference_grid', [24, 48]))
    if len(grid) != 2 or any(int(v) != v or v < 1 for v in grid):
        raise ValueError('参考网格应为两个正整数')
    reference = refs(data, grid)
    if not set(kinds) <= {'frequency', 'grid_error', 'velocity', 'time', 'dmd'} or not kinds:
        raise ValueError('请选择报告内容')
    axis = options.get('axis', 'KY')
    if not data or any(axis not in d['cfg'] for d in data):
        raise ValueError('横轴参数必须存在于所有所选算例的输入中')

    pages = []
    warnings = []
    front = []
    staging = TemporaryDirectory(prefix='.pages-', dir=out)

    def store_pages(generated, target=None):
        target = pages if target is None else target
        try:
            for title, fig in generated:
                file = Path(staging.name) / f'{len(pages) + len(front):05d}.pdf'
                try:
                    finish(fig, preserve_lines=True)
                    fig.savefig(file, format='pdf', dpi=DEFAULTS['export_dpi'], facecolor='white')
                finally:
                    fig.clear()
                target.append((title, file))
        finally:
            if hasattr(generated, 'close'):
                generated.close()

    try:
        if 'frequency' in kinds:
            store_pages(frequency_pages(data, axis))
            if not options.get('separate_grid_error', False):
                store_pages(heatmaps(data, reference))
        if 'grid_error' in kinds:
            store_pages(heatmaps(data, reference))
        if 'time' in kinds:
            store_pages(time_pages(data, reference, float(options.get('start', 20))))
        if 'velocity' in kinds:
            pixels = int(options.get('pixels', 512))
            if not 64 <= pixels <= 2048:
                raise ValueError('重建采样数应在 64-2048 之间')
            store_pages(velocity_pages(
                data, pixels=pixels, ion_species=int(options.get('ion_species', 0)),
                phase_lines=options.get('phase_lines', True),
                max_cols=int(options.get('velocity_max_cols', DEFAULT_VELOCITY_MAX_COLS)),
            ))
            for row, result in zip(rows, data):
                if result['response'] is None:
                    error = result['meta'].get('velocity_error', '缺少 H 数据')
                    warnings.append(row['label'] + ': 速度空间未绘制；' + error)
        if 'dmd' in kinds:
            for r in rows:
                if r['status'] == 'freq_stop':
                    continue
                if not r['fields']:
                    warnings.append(r['label'] + ': 没有完整复电势历史，未做 DMD')
                    continue
                store_pages([dmd_page(r, options, out)])
        if not pages:
            raise ValueError('\n'.join(warnings) or '所选算例不具备这些诊断的数据。检查 H / 场输出开关和下载选项。')

        ncontents = math.ceil(len(pages) / TOC_ITEMS_PER_PAGE)
        for part in range(ncontents):
            fig = Figure(figsize=panel_size(2, 2, report=True), dpi=DEFAULTS['figure_dpi'])
            header(
                fig, 'CGYRO 线性诊断报告 / 目录',
                f'{len(rows)} 个算例  |  {len(pages)} 个诊断页  |  频率与速度空间采用各自明确的取值方式',
                left=0.08,
            )
            for j, (title, _) in enumerate(pages[part * TOC_ITEMS_PER_PAGE:(part + 1) * TOC_ITEMS_PER_PAGE]):
                t1 = fig.text(0.08, 0.82 - j * 0.036, title[:110], fontsize=9.2)
                t2 = fig.text(
                    0.94, 0.82 - j * 0.036,
                    str(ncontents + part * TOC_ITEMS_PER_PAGE + j + 1), ha='right', fontsize=9.2,
                )
                t1._cgyro_keep_size = t2._cgyro_keep_size = True
            style_footnote(
                fig,
                f"所选数据、处理选项和缺失项记录在 report.json，数值汇总见 summary.csv；"
                f"缺少诊断条目：{len(warnings)}；参考网格：{grid[0]}×{grid[1]}。",
                left=0.08, y=0.04,
            )
            store_pages([('目录', fig)], front)

        allpages = front + pages
        toc = []
        with fitz.open() as book:
            for i, (title, file) in enumerate(allpages, 1):
                with fitz.open(file) as page:
                    sheet = page[0]
                    # Add the final page count with the same Matplotlib font/position,
                    # after the data-heavy figures have already been released.
                    number_fig = Figure(figsize=(sheet.rect.width / 72, sheet.rect.height / 72))
                    try:
                        pg = number_fig.text(
                            0.96, 0.012, f'{i} / {len(allpages)}',
                            ha='right', fontsize=8.0, color=DEFAULTS['muted_color'],
                        )
                        pg._cgyro_keep_size = True
                        finish(number_fig, preserve_lines=True)
                        with io.BytesIO() as b:
                            number_fig.savefig(b, format='pdf', transparent=True, dpi=DEFAULTS['export_dpi'])
                            with fitz.open(stream=b.getvalue(), filetype='pdf') as numbering:
                                sheet.show_pdf_page(sheet.rect, numbering, 0)
                    finally:
                        number_fig.clear()
                    sheet.get_pixmap(dpi=DEFAULTS['export_dpi'], alpha=False).save(out / f'page_{i:03d}.png')
                    book.insert_pdf(page)
                toc.append([1, title, i])
            book.set_toc(toc)
            book.set_metadata({'title': 'CGYRO 线性诊断报告', 'author': 'CGYRO Linear Workbench'})
            book.save(out / 'report.pdf', deflate=True)
    finally:
        staging.cleanup()

    sources = [r['source'] for r in rows]
    columns = [
        'label', 'ne', 'nxi', 'ky', 'beta', 'nu', 'trap', 'emax', 'status',
        't_end', 'omega', 'gamma', 'omega_last', 'gamma_last', 'statistic', 'source',
    ]
    with (out / 'summary.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    manifest = dict(
        id=rid, pages=len(allpages), case_count=len(rows),
        options=options, warnings=warnings, sources=sources,
    )
    dump(out / 'report.json', manifest)
    return dict(
        id=rid, pages=len(allpages), warnings=warnings,
        path=str(out / 'report.pdf'), preview=str(out / 'page_001.png'),
              )
