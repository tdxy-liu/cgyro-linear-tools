"""One linear diagnostic catalogue, independent of the plotting implementation."""
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import re
import shutil
import uuid

import numpy as np
from core import DATA, dump, parse_input, gen_config
from plot_style import DEFAULTS

MAX_SOURCES = 200
DEFAULT_VELOCITY_MAX_COLS = 4

# id, visible title, physical group, backend, required output family
CATALOG = [
    ('frequency', '实频与增长率扫描', '频率与收敛', 'report', 'frequency'),
    ('grid_error', '相对参考网格的误差', '频率与收敛', 'report', 'frequency'),
    ('time', '未收敛增长率与谷底', '频率与收敛', 'report', 'frequency'),
    ('dmd', '未收敛 DMD 模态与验证', '频率与收敛', 'report', 'fields'),
    ('freq', '实频与增长率时间演化', '频率与收敛', 'native', 'native'),
    ('ky_freq', '末帧频率谱', '频率与收敛', 'native', 'native'),
    ('h_amplitude', 'H / φ 对数幅值', '速度空间', 'slice', 'H'),
    ('h_phase', 'H / φ 幅角', '速度空间', 'slice', 'H'),
    ('h_real', 'H / φ 实部', '速度空间', 'slice', 'H'),
    ('h_imag', 'H / φ 虚部', '速度空间', 'slice', 'H'),
    ('velocity', '离子与电子响应对照', '速度空间', 'report', 'H_report'),
    ('hb', 'H 的 θ-ξ 结构', '速度空间', 'native', 'H_history'),
    ('hbcut', 'H 的一维截面', '速度空间', 'native', 'H_history'),
    ('hball', '指定速度节点的 H 模结构', '模结构与场', 'native', 'H_history'),
    ('ball', '沿磁力线的复模结构', '模结构与场', 'native', 'ball'),
    ('ky_phi', '场强度时间演化', '模结构与场', 'native', 'kxfield'),
    ('kx_phi', '径向波数场强度谱', '模结构与场', 'native', 'kxfield'),
    ('poly_phi', '场的 Legendre 强度谱', '模结构与场', 'native', 'kxfield'),
    ('flux', '各物种线性通量演化', '几何与数值', 'native', 'flux'),
    ('geo', '磁几何与磁面', '几何与数值', 'native', 'geo'),
    ('error', '时间积分误差', '几何与数值', 'native', 'native'),
]
ITEMS = {item[0]: item for item in CATALOG}


def inspect_source(source):
    """Read only metadata; never load the H history to populate the GUI."""
    p = Path(source).expanduser().resolve()
    if not p.exists():
        raise ValueError('数据路径不存在：' + str(p))
    if p.suffix.lower() == '.npz':
        with np.load(p, allow_pickle=False) as z:
            cfg = json.loads(z['config'].item())
            has_h = 'response' in z.files
            has_freq = {'t', 'freq'} <= set(z.files)
            meta = json.loads(z['metadata'].item()) if 'metadata' in z.files else {}
            species = meta.get('species_indices', list(range(int(cfg.get('N_SPECIES', 1)))))
            all_species = has_h and len(species) == int(cfg.get('N_SPECIES', 1))
        names = set()
        native = False
    else:
        if not p.is_dir():
            raise ValueError('请选择算例目录或响应 NPZ')
        names = {f.name for f in p.iterdir() if f.is_file()}
        inp = p / 'input.cgyro'
        if (p / 'input.cgyro.gen').exists():
            cfg = gen_config(p / 'input.cgyro.gen')
        elif inp.exists():
            cfg = parse_input(inp.read_text(encoding='utf-8'))
        else:
            raise ValueError('缺少 CGYRO 输入，无法确认线性算例参数')
        species = list(range(int(cfg.get('N_SPECIES', 1))))
        all_species = True
        has_h = bool(names & {'bin.cgyro.hb', 'out.cgyro.hb', 'hb_midplane_final.c8'})
        native = {'out.cgyro.time', 'out.cgyro.grids', 'out.cgyro.equilibrium'} <= names
        has_freq = False
    if int(cfg.get('NONLINEAR_FLAG', 0)) != 0 or int(cfg.get('N_TOROIDAL', 1)) != 1:
        raise ValueError('本工具只接受单 ky 线性算例 (NONLINEAR_FLAG=0、N_TOROIDAL=1)')

    def has(stem):
        return 'bin.cgyro.' + stem in names or 'out.cgyro.' + stem in names

    frequency = has_freq if p.suffix.lower() == '.npz' else has('freq')
    caps = {
        'H': has_h,
        'frequency': frequency,
        'H_report': has_h and frequency and all_species,
        'fields': has('phib'),
        'native': native and has('freq'),
        'H_history': native and has('hb'),
        'ball': native and has('phib'),
        'kxfield': native and has('kxky_phi'),
        'flux': native and has('ky_flux'),
        'geo': native and has('geo'),
    }
    h_info = None
    h_error = ''
    if has_h:
        try:
            from hview import describe
            h_info = describe(p)
        except Exception as exc:
            caps['H'] = False
            caps['H_report'] = False
            h_error = str(exc)
    return dict(
        source=str(p), cfg=cfg, caps=caps, species=species,
        h_info=h_info, h_error=h_error, files=sorted(names),
    )


def missing_output(info, need):
    """Name missing files, and describe how the user can supply them."""
    if Path(info['source']).suffix.lower() == '.npz':
        return '此 NPZ 只保存了部分数据。请打开包含 CGYRO 输出文件的计算目录。'
    names = set(info['files'])
    requirements = {
        'frequency': [('out.cgyro.freq', 'bin.cgyro.freq')],
        'H': [('bin.cgyro.hb', 'out.cgyro.hb', 'hb_midplane_final.c8')],
        'H_report': [
            ('bin.cgyro.hb', 'out.cgyro.hb', 'hb_midplane_final.c8'),
            ('out.cgyro.freq', 'bin.cgyro.freq'),
        ],
        'fields': [('bin.cgyro.phib', 'out.cgyro.phib')],
        'native': [('out.cgyro.freq', 'bin.cgyro.freq')],
        'H_history': [('bin.cgyro.hb', 'out.cgyro.hb')],
        'ball': [('bin.cgyro.phib', 'out.cgyro.phib')],
        'kxfield': [('bin.cgyro.kxky_phi', 'out.cgyro.kxky_phi')],
        'flux': [('bin.cgyro.ky_flux', 'out.cgyro.ky_flux')],
        'geo': [('bin.cgyro.geo', 'out.cgyro.geo')],
    }
    required = list(requirements[need])
    if need in ('native', 'H_history', 'ball', 'kxfield', 'flux', 'geo'):
        required += [(name,) for name in ('out.cgyro.time', 'out.cgyro.grids', 'out.cgyro.equilibrium')]
    missing = [' / '.join(group) for group in required if not names.intersection(group)]
    text = '缺少文件：' + ' 、'.join(missing) + '。'
    if need == 'H_history':
        text += '\n请打开原计算目录；仅有末帧中平面缓存或 NPZ 切片不能绘制此图。'
    else:
        text += '\n请从原计算目录补齐这些文件。'
    return text


def h_species_for(info, options):
    groups = options.get('h_species_groups')
    if groups is None:
        return [int(options.get('species', 0))]  # Older saved requests.
    if not groups or not set(groups) <= {'ion', 'electron'}:
        raise ValueError('请选择 H / φ 图的物种')
    return [
        s for s in info['species']
        if ('electron' if info['cfg'].get(f'Z_{s + 1}', 1) < 0 else 'ion') in groups
    ]


def h_panel_batches(records, max_cols=DEFAULT_VELOCITY_MAX_COLS):
    """Group H-slice records by `ky` and keep every case's species/modes together.

    Each returned batch corresponds to one page: never mixes different `ky` values
    and never splits a single case's species or components across pages.
    """
    if not records:
        return []
    by_ky = OrderedDict()
    for row in records:
        case_index, d = row[0], row[1]
        ky = round(float(d.get('cfg', {}).get('KY', 0.0)), 6) if isinstance(d, dict) else 0.0
        by_ky.setdefault(ky, OrderedDict()).setdefault(case_index, []).append(row)

    pages = []
    max_cols = max(1, int(max_cols))
    for ky in sorted(by_ky.keys()):
        case_units = list(by_ky[ky].values())
        n = len(case_units)
        if n <= max_cols:
            pages.append([row for unit in case_units for row in unit])
            continue
        npages = (n + max_cols - 1) // max_cols
        base, rem = divmod(n, npages)
        start = 0
        for i in range(npages):
            size = base + (1 if i < rem else 0)
            pages.append([row for unit in case_units[start:start + size] for row in unit])
            start += size
    return pages


def availability(sources):
    info = [inspect_source(s) for s in sources]
    result = {}
    for key, title, group, backend, need in CATALOG:
        count = sum(bool(d['caps'].get(need)) for d in info)
        reasons = list(dict.fromkeys(missing_output(d, need) for d in info if not d['caps'].get(need)))
        result[key] = dict(enabled=count > 0, count=count, reason='' if count else '\n'.join(reasons[:3]))
        if need in ('H', 'H_report') and count == 0:
            errors = [d['h_error'] for d in info if d['h_error']]
            if errors:
                result[key]['reason'] = errors[0]
    return info, result


def _render_h_slice_pages(info, slices, options, out, append_fn, warnings, data_files):
    from hview import prepare, comparison_pages
    import hreader

    entries = []
    frame = int(options.get('frame', -1))
    theta = int(options.get('theta', 0))
    pixels = int(options.get('pixels', 512))

    for index, d in enumerate(info):
        label = Path(d['source']).name
        if not d['caps']['H']:
            warnings.append(label + ': 缺少 H，跳过速度切片')
            continue
        selected = h_species_for(d, options)
        if not selected:
            warnings.append(label + ': 没有所选物种的 H 数据')
            continue
        for species in selected:
            record = dict(source=d['source'], species=species, case_index=index, data=dict(cfg=d['cfg']))
            for mode in slices:
                entries.append((record, mode))

    def load_entry(record):
        index, species = record['case_index'], record['species']
        prepared = prepare(record['source'], frame, theta, species, pixels, case_index=index)
        npz = out / f'H_{index + 1:03d}_s{species}.npz'
        hreader.export_slice(npz, prepared['data'])
        data_files.append(str(npz))
        return prepared

    max_cols = int(options.get('velocity_max_cols', DEFAULT_VELOCITY_MAX_COLS))
    for number, (page_title, fig) in enumerate(
        comparison_pages(
            entries,
            phase_lines=options.get('phase_lines', True),
            signed_scale=options.get('signed_scale', 'symlog'),
            max_cols=max_cols,
            prepare_entry=load_entry,
        ),
        1,
    ):
        file = out / f'H_page_{number:03d}.pdf'
        try:
            fig.savefig(file, dpi=DEFAULTS['export_dpi'], facecolor='white')
        finally:
            fig.clear()
        append_fn(file, page_title)


def generate(sources, keys, options):
    """Build exactly the selected diagnostics, with one resulting preview PDF."""
    if not sources or not keys:
        raise ValueError('先选择数据和绘图内容')
    if len(sources) > MAX_SOURCES:
        raise ValueError(f'单次最多选择 {MAX_SOURCES} 个算例')
    if not set(keys) <= ITEMS.keys():
        raise ValueError('不支持的线性绘图选项')
    info, available = availability(sources)
    disabled = [ITEMS[k][1] for k in keys if not available[k]['enabled']]
    if disabled:
        raise ValueError('所选数据缺少这些诊断：' + '、'.join(disabled))

    import fitz
    rid = uuid.uuid4().hex[:12]
    out = DATA / 'reports' / rid
    out.mkdir(parents=True)
    toc = []
    warnings = []
    data_files = []
    embedded = []

    with fitz.open() as book:
        def append(path, title):
            with fitz.open(path) as doc:
                if not len(doc):
                    return
                offset = len(book)
                book.insert_pdf(doc)
                inner = doc.get_toc()
                toc.extend(
                    [[1, title + ' / ' + r[1], offset + r[2]] for r in inner]
                    if inner else [[1, title, offset + 1]]
                )

        report_keys = [k for k in keys if ITEMS[k][3] == 'report']
        if report_keys:
            from diagnostics import load_result, summarize
            rows = []
            for d in info:
                if not d['caps']['frequency']:
                    warnings.append(Path(d['source']).name + ': 缺少频率历史，跳过算例对比')
                    continue
                row = summarize(load_result(d['source'], load_velocity=False))
                row['source'] = d['source']
                row['id'] = hashlib.sha256(d['source'].encode()).hexdigest()[:16]
                rows.append(row)
            from plots import report
            result = report(rows, dict(options, kinds=report_keys, separate_grid_error=True))
            append(result['path'], '算例对比')
            warnings.extend(result['warnings'])
            embedded.append(Path(result['path']).parent / 'report.json')
            data_files.extend(
                str(p) for p in Path(result['path']).parent.iterdir()
                if p.suffix in ('.csv', '.npz')
            )

        slices = [k[2:] for k in keys if ITEMS[k][3] == 'slice']
        if slices:
            _render_h_slice_pages(info, slices, options, out, append, warnings, data_files)

        for d in info:
            label = Path(d['source']).name
            native = [k for k in keys if ITEMS[k][3] == 'native']
            eligible = [k for k in native if d['caps'][ITEMS[k][4]]]
            warnings.extend(label + ': ' + ITEMS[k][1] + ' 缺少输出，已跳过' for k in native if k not in eligible)
            if eligible:
                from official import execute
                opts = dict(options.get('native', {}))
                opts.update(spec=int(options.get('species', 0)), itime=int(options.get('frame', -1)))
                result = execute(d['source'], eligible, opts)
                warnings.extend(result['warnings'])
                folder = Path(result['output'])
                if (folder / 'report.pdf').exists():
                    append(folder / 'report.pdf', label)
                    embedded.append(folder / 'report.json')
                data_files.extend(
                    str(folder / f) for f in result.get('exports', [])
                    if (folder / f).suffix in ('.csv', '.npz')
                )

        if not len(book):
            raise ValueError('未生成图像：\n' + '\n'.join(warnings))
        book.set_toc(toc)
        book.set_metadata({'title': 'CGYRO 线性诊断', 'author': 'CGYRO Linear Tools'})
        book.save(out / 'report.pdf', deflate=True)
        pages = len(book)

    manifest = dict(
        id=rid, pages=pages, case_count=len(info),
        title=' / '.join(ITEMS[k][1] for k in keys),
        options=options, diagnostics=keys, warnings=warnings,
        sources=[d['source'] for d in info], data_files=data_files, kind='linear',
    )
    dump(out / 'report.json', manifest)
    for path in embedded:
        child = json.loads(path.read_text(encoding='utf-8'))
        child['embedded_in'] = rid
        dump(path, child)
    return dict(manifest, path=str(out / 'report.pdf'))


def export_bundle(pages, destination, name, formats=('pdf',), dpi=DEFAULTS['export_dpi'], include_data=False):
    """Export selected, ordered pages into a fresh package; never touch raw runs."""
    import fitz
    if not pages:
        raise ValueError('请在导出页选择图像')
    if not formats or not set(formats) <= {'pdf', 'png', 'svg'}:
        raise ValueError('请选择 PDF、PNG 或 SVG 格式')
    if not 72 <= int(dpi) <= 600:
        raise ValueError('PNG 分辨率应为 72-600 dpi')
    if not name.strip() or name in ('.', '..') or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise ValueError('导出名称不能包含路径或特殊字符')
    root = Path(destination).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    out = root / name
    if out.exists():
        raise ValueError('同名导出文件夹已存在，请换一个名称：' + str(out))

    # Validate all selected PDF pages before writing any output.
    for item in pages:
        with fitz.open(item['path']) as doc:
            if not 0 <= item['page'] < len(doc):
                raise ValueError('预览文件页码已变化，请刷新列表')

    out.mkdir()
    toc = []
    data_paths = set()
    with fitz.open() as book:
        for i, item in enumerate(pages, 1):
            with fitz.open(item['path']) as doc:
                page = doc[item['page']]
                if 'pdf' in formats:
                    book.insert_pdf(doc, from_page=item['page'], to_page=item['page'])
                    toc.append([1, item['title'], i])
                if 'png' in formats:
                    page.get_pixmap(dpi=int(dpi)).save(out / f'{i:03d}.png')
                if 'svg' in formats:
                    (out / f'{i:03d}.svg').write_text(
                        page.get_svg_image(text_as_path=True), encoding='utf-8',
                    )
            if include_data:
                folder = Path(item['path']).parent
                mf = folder / 'report.json'
                if mf.exists():
                    meta = json.loads(mf.read_text(encoding='utf-8'))
                    data_paths.update(meta.get('data_files', []))
                data_paths.update(str(p) for p in folder.glob('*.csv'))
        if 'pdf' in formats:
            book.set_toc(toc)
            book.set_metadata({'title': name, 'author': 'CGYRO Linear Tools'})
            book.save(out / (name + '.pdf'), deflate=True)
        for i, path in enumerate(sorted(data_paths), 1):
            p = Path(path)
            if p.is_file() and p.suffix in ('.csv', '.npz'):
                folder = out / 'data'
                folder.mkdir(exist_ok=True)
                shutil.copy2(p, folder / f'{i:03d}_{p.name}')
        dump(
            out / 'provenance.json',
            dict(pages=pages, formats=list(formats), dpi=int(dpi), include_data=include_data),
        )
    return str(out)
