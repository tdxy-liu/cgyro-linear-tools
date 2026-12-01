"""Bounded, read-only access to CGYRO's linear bin.cgyro.hb stream.

Layout comes from cgyro_write_timedata.f90:write_distribution and VELOCITY_ORDER=1.
H is always complex(kind=4), independently of HIPREC_FLAG. No whole-file hashes,
no whole-frame materialization, and no retained memmaps in the runtime cache.
"""
from collections import OrderedDict
import json
from pathlib import Path
import numpy as np
from scipy.interpolate import CubicSpline
from core import gen_config

MAX_SLICE = 64 * 1024**2


def _require_allclose(actual, expected, *, rtol=1e-7, atol=0.0, message='数值一致性校验失败'):
    if not np.allclose(actual, expected, rtol=rtol, atol=atol):
        diff = float(np.max(np.abs(np.asarray(actual) - np.asarray(expected))))
        raise ValueError(f'{message}（最大偏差 {diff:.3e}）')


def fingerprint(p):
    st = p.stat()
    return (str(p.resolve()), st.st_size, st.st_mtime_ns, st.st_ino)


def folder_of(source):
    p = Path(source).expanduser().resolve()
    return p if p.is_dir() else p.parent


def inspect(source):
    folder = folder_of(source)
    cfg = gen_config(folder / 'input.cgyro.gen')
    required = {
        'N_TOROIDAL': 1, 'NONLINEAR_FLAG': 0, 'VELOCITY_ORDER': 1,
        'BOX_SIZE': 1, 'PROFILE_MODEL': 1, 'PX0': 0,
    }
    if any(cfg.get(k) != v for k, v in required.items()):
        raise ValueError('H 反变换支持单 ky 线性、VELOCITY_ORDER=1、BOX_SIZE=1、PROFILE_MODEL=1、PX0=0')
    ne, nx, ns, nr, nth = [int(cfg[k]) for k in ('N_ENERGY', 'N_XI', 'N_SPECIES', 'N_RADIAL', 'N_THETA')]
    if min(ne, nx, ns, nr, nth) < 1 or cfg['THETA_PLOT'] != nth:
        raise ValueError('需要有效维数及 THETA_PLOT=N_THETA')
    time = np.loadtxt(folder / 'out.cgyro.time', ndmin=2)[:, 0]
    if not len(time) or not np.isfinite(time).all() or np.any(np.diff(time) <= 0):
        raise ValueError('时间输出必须有限、严格递增')
    grid = np.loadtxt(folder / 'out.cgyro.grids').ravel()
    if tuple(grid[:8]) != (1, ns, cfg['N_FIELD'], nr, nth, ne, nx, 1):
        raise ValueError('grids 与输入维数不一致')
    radial = grid[11:11 + nr]
    field_dtype = '<c16' if cfg.get('HIPREC_FLAG', 0) == 1 else '<c8'
    real_dtype = '<f8' if cfg.get('HIPREC_FLAG', 0) == 1 else '<f4'
    geo = np.fromfile(folder / 'bin.cgyro.geo', real_dtype).reshape(-1, nth)
    theta = geo[0]
    b = np.abs(geo[2])
    if not np.all(np.diff(theta) > 0) or not np.isfinite(geo).all():
        raise ValueError('几何数据无效')
    energy = np.loadtxt(folder / 'out.cgyro.egrid', max_rows=ne, usecols=0, ndmin=1)
    xi = np.polynomial.legendre.leggauss(nx)[0]
    j = 11 + nr + nth
    _require_allclose(grid[j:j + ne], energy, rtol=8e-7, message='out.cgyro.grids 能量节点与 egrid 不一致')
    _require_allclose(grid[j + ne:j + ne + nx], xi, atol=8e-8, message='out.cgyro.grids 投掷角节点与 Gauss-Legendre 不一致')
    if np.any(np.diff(energy) <= 0) or energy[0] <= 0:
        raise ValueError('能量节点必须为正且递增')
    q = abs(cfg['Q']) * cfg['IPCCW'] * cfg['BTCCW']
    if q * cfg['S'] <= 0:
        raise ValueError('q*S<=0 的 ballooning 反变换尚未验证')
    hb = folder / 'bin.cgyro.hb'
    phi = folder / 'bin.cgyro.phib'
    frame_bytes = ne * nx * ns * nr * nth * 8
    phi_bytes = nr * nth * np.dtype(field_dtype).itemsize
    nh, partial = divmod(hb.stat().st_size, frame_bytes)
    np_, partial_phi = divmod(phi.stat().st_size, phi_bytes)
    if nh > len(time) or np_ > len(time):
        raise ValueError('H/场帧数多于时间记录；请在输出写完后刷新，不能猜测帧偏移')
    count = min(nh, np_, len(time))
    if count < 1:
        raise ValueError('还没有与时间对齐的完整 H/场帧')
    files = [
        hb, phi, folder / 'input.cgyro.gen', folder / 'out.cgyro.time',
        folder / 'out.cgyro.grids', folder / 'out.cgyro.egrid', folder / 'bin.cgyro.geo',
    ]
    native = folder / 'bin.cgyro.kxky_phi'
    if native.exists():
        files.append(native)
    spline = CubicSpline(np.r_[theta, theta[0] + 2 * np.pi], np.r_[b, b[0]], bc_type='periodic')
    roots = spline.derivative().roots(extrapolate=False)
    bmax = float(max(spline(np.r_[theta, roots[np.isfinite(roots)]])))
    return dict(
        folder=folder, cfg=cfg, shape=(ne, nx, ns, nr, nth), time=time, theta=theta, b=b, bmax=bmax,
        energy=energy, xi=xi, undo=np.exp(2j * np.pi * radial * q), field_dtype=field_dtype,
        count=count, h_frames=nh, phi_frames=np_, bytes=hb.stat().st_size, frame_bytes=frame_bytes,
        partial_bytes=partial, partial_phi_bytes=partial_phi,
        signature=tuple(fingerprint(p) for p in files),
    )


def public_info(info):
    return dict(
        path=str(info['folder']), H_GiB=info['bytes'] / 1024**3, complete_frames=info['count'],
        H_frames=info['h_frames'], field_frames=info['phi_frames'], time_records=len(info['time']),
        ignored_partial_H_bytes=info['partial_bytes'], ignored_partial_field_bytes=info['partial_phi_bytes'],
        first_time=float(info['time'][0]), last_usable_time=float(info['time'][info['count'] - 1]),
        shape=list(info['shape']), H_dtype='complex64', field_dtype=info['field_dtype'],
    )


class SliceCache:
    def __init__(self, limit=64 * 1024**2):
        self.limit = limit
        self.items = OrderedDict()
        self.bytes = 0

    def get(self, key):
        if key not in self.items:
            return None
        self.items.move_to_end(key)
        return self.items[key]

    def put(self, key, value):
        size = sum(v.nbytes for v in value.values() if isinstance(v, np.ndarray))
        if size > self.limit:
            return
        while self.items and self.bytes + size > self.limit:
            _, (_, n) = self.items.popitem(last=False)
            self.bytes -= n
        for v in value.values():
            if isinstance(v, np.ndarray):
                v.flags.writeable = False
        self.items[key] = (value, size)
        self.bytes += size

    def clear(self):
        self.items.clear()
        self.bytes = 0


CACHE = SliceCache()


def _mapped_slice(path, dtype, shape, index):
    mapped = np.memmap(path, dtype=dtype, mode='r', shape=shape)
    try:
        return np.array(mapped[index], copy=True)
    finally:
        mapped._mmap.close()


def read_slice(source, frame=-1, theta_index=None, species=None):
    info = inspect(source)
    ne, nx, ns, nr, nth = info['shape']
    folder = info['folder']
    frame = info['count'] - 1 if frame == -1 else int(frame)
    ith = int(np.argmin(abs(info['theta']))) if theta_index is None else int(theta_index)
    species = list(range(ns)) if species is None else list(species)
    if not 0 <= frame < info['count'] or not 0 <= ith < nth:
        raise ValueError('时刻或 θ 索引超出完整帧范围')
    if not species or len(set(species)) != len(species) or any(s < 0 or s >= ns for s in species):
        raise ValueError('物种索引无效')
    logical_bytes = ne * nx * len(species) * nr * 8 + nr * nth * np.dtype(info['field_dtype']).itemsize
    if logical_bytes > MAX_SLICE:
        raise ValueError('所选切片超过 64 MiB，请减少物种数')
    key = (info['signature'], frame, ith, tuple(species))
    hit = CACHE.get(key)
    if hit:
        return hit[0]
    phi = _mapped_slice(
        folder / 'bin.cgyro.phib', info['field_dtype'], (info['phi_frames'], nr, nth), frame
    ) * info['undo'][:, None]
    native = folder / 'bin.cgyro.kxky_phi'
    if native.exists():
        count = native.stat().st_size // (nr * nth * np.dtype(info['field_dtype']).itemsize)
        if frame >= count:
            raise ValueError('kxky_phi 尚未写完所选帧')
        p = _mapped_slice(native, info['field_dtype'], (count, nth, nr), frame)
        _require_allclose(phi, p.T, atol=1e-12, rtol=3e-6, message='phib 与 kxky_phi 场数据不一致')
    ref = phi[:, ith].sum()
    if not np.isfinite(phi).all() or abs(ref) <= 1e-10 * abs(phi[:, ith]).sum():
        raise ValueError('phi_ref 非有限或接近零，不能归一化')
    response = np.empty((len(species), ne, nx), complex)
    # Slicing each species separately avoids NumPy advanced indexing copying a full frame.
    for j, s in enumerate(species):
        slab = _mapped_slice(
            folder / 'bin.cgyro.hb', '<c8',
            (info['h_frames'], ne, nx, ns, nr, nth),
            (frame, slice(None), slice(None), s, slice(None), ith),
        )
        response[j] = np.einsum('exp,p->ex', slab, info['undo']) / ref
    if not np.isfinite(response).all():
        raise ValueError('所选 H 帧包含非有限值')
    if tuple(fingerprint(Path(p[0])) for p in info['signature']) != info['signature']:
        raise ValueError('读取过程中输出文件变化，请刷新后重试')
    meta = dict(
        case=str(folder), ky=info['cfg']['KY'], t_end=float(info['time'][frame]),
        status='unknown', frame_index=frame, theta=float(info['theta'][ith]), theta_index=ith,
        species_indices=species, xi_tp=float(np.sqrt(max(0, 1 - info['b'][ith] / info['bmax']))),
        phi_ref=[float(ref.real), float(ref.imag)],
        normalization='R_s=H_code(x=0,theta)/phi(x=0,theta)',
        logical_slice_bytes=logical_bytes, source_files=info['signature'],
        reader='linear-h-slice-v1',
    )
    result = dict(
        response=response, energy=info['energy'], xi=info['xi'],
        meta=meta, cfg=info['cfg'], time=info['time'][frame:frame + 1],
    )
    CACHE.put(key, result)
    return result


def export_slice(path, result):
    """Small portable scientific slice; no original file is moved or modified."""
    np.savez_compressed(
        path,
        response=result['response'],
        energy=result['energy'],
        xi=result['xi'],
        metadata=json.dumps(result['meta'], ensure_ascii=False),
        config=json.dumps(result['cfg']),
        time=result['time'],
    )
