"""Portable, audited complex interpolation and signed quadrature contours.
Only numerical functions are retained; no campaign loaders or grid-ratio assumptions.
See provenance.json for source hashes. Regenerate with bundle_numerics.py.
"""
from dataclasses import dataclass
import math
import numpy as np
import contourpy
import matplotlib as mpl
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.colors import Normalize
from matplotlib.patches import Wedge
from matplotlib.collections import LineCollection
from numpy.polynomial.legendre import legvander, legval2d
from scipy.interpolate import BarycentricInterpolator
SPECIES=("离子","电子")
ELECTRON=1
STATUS={"freq_stop":"频率停止","time_limit":"达到时间上限","incomplete":"尚未结束","unknown":"停止原因未知"}
INK,MUTED,MIRROR="#17343F","#4F6871","#BD2675"
GOLD,OUTLINE="#FFCB58","#312B36"
STROKE=[pe.withStroke(linewidth=1.95,foreground=OUTLINE)]
NEGATIVE_PHASE="#73E6FF"
NEGATIVE_DASH=(0,(5,1.8,1,1.8))
CMAP=mpl.colormaps["viridis"].with_extremes(bad=(1,1,1,0),over="#706445")
PHASE_CMAP=mpl.colormaps["twilight_shifted"].with_extremes(bad=(1,1,1,0))
PHASE_NORM=Normalize(-np.pi,np.pi)


@dataclass
class Snapshot:
    meta: dict
    speed: np.ndarray
    pitch: np.ndarray
    response: np.ndarray
    image: np.ndarray | None = None
    complex_image: np.ndarray | None = None

def cardinal(nodes):
    """Barycentric evaluation of the Lagrange cardinal functions, including exact-node hits."""
    diffs = nodes[:, None] - nodes[None, :]
    np.fill_diagonal(diffs, 1)
    weights = 1 / np.prod(diffs, axis=1)
    return BarycentricInterpolator(nodes, np.eye(len(nodes)), wi=weights / np.max(abs(weights)))

def log10_amplitude(amplitude):
    """Take the logarithm of an already reconstructed magnitude, masking zeros and exterior pixels."""
    amplitude = np.asarray(amplitude)
    if np.iscomplexobj(amplitude) or np.any(amplitude < 0) or np.any(np.isinf(amplitude)):
        raise ValueError("Expected finite, nonnegative magnitudes inside the velocity grid")
    result = np.full(amplitude.shape, np.nan, dtype=float)
    np.log10(amplitude, out=result, where=amplitude > 0, dtype=np.float64)
    return result

def log_amplitude_scale(amplitudes, cap):
    """Cover the smallest positive pixel and retain the existing upper cutoff in physical units."""
    smallest = min(float(np.min(a, where=a > 0, initial=np.inf)) for a in amplitudes)
    if not 0 < smallest < cap or not np.isfinite(cap):
        raise ValueError(f"Invalid amplitude range for the logarithmic map: {smallest:g} to {cap:g}")
    return Normalize(vmin=math.floor(math.log10(smallest)), vmax=math.log10(cap), clip=False)

def set_log_amplitude_ticks(bar, norm):
    # Show the actual upper cutoff without crowding the preceding integer tick.
    ticks = [t for t in range(math.ceil(norm.vmin), math.ceil(norm.vmax)) if t < norm.vmax - .55]
    ticks.append(norm.vmax)
    labels = [f"{t:.2f}".rstrip("0").rstrip(".").replace("-", "−") for t in ticks]
    bar.set_ticks(ticks, labels=labels)

def reconstruct_group(group, cutoff, nx, cap, *, extent=None, complex_species=None):
    """Evaluate native interpolants on a common Cartesian velocity window."""
    speed, pitch = group[0].speed, group[0].pitch
    ns = len(group[0].response)
    if any(len(case.response) != ns for case in group):
        raise ValueError("Species counts differ within interpolation group")
    for case in group:
        np.testing.assert_array_equal(case.speed, speed)
        np.testing.assert_array_equal(case.pitch, pitch)
    radius = np.sqrt(cutoff)
    xmin, xmax, ymin, ymax = extent if extent is not None else (-radius, radius, 0, radius)
    ny = round(nx*(ymax-ymin)/(xmax-xmin))
    horizontal = xmin + (np.arange(nx) + .5) * ((xmax-xmin)/nx)
    vertical = ymin + (np.arange(ny) + .5) * ((ymax-ymin)/ny)
    u = np.hypot(horizontal[None, :], vertical[:, None])
    xi = horizontal[None, :] / u
    support = (u >= speed[0]) & (u <= speed[-1]) & (xi >= pitch[0]) & (xi <= pitch[-1])
    inside = np.flatnonzero(support)
    lu, lx = cardinal(speed), cardinal(pitch)
    fields = np.concatenate([case.response for case in group])
    node_check = lu(speed) @ fields @ lx(pitch).T
    np.testing.assert_allclose(node_check, fields, rtol=0, atol=5e-13)
    nfield = len(fields)
    values_by_speed = np.ascontiguousarray(fields.transpose(1, 0, 2)).reshape(len(speed), -1)
    images = np.full((nfield, u.size), np.nan, dtype=np.float32)
    if complex_species is not None:
        if complex_species not in range(ns):
            raise ValueError("Unknown species index for the complex velocity map")
        complex_images = np.full((len(group), u.size), complex(np.nan, np.nan))
    # Independent check in a Legendre basis on interior Cartesian pixels.
    check_ids = inside[np.linspace(0, len(inside)-1, 97, dtype=int)]
    checks = np.empty((nfield, len(check_ids)), dtype=complex)
    for start in range(0, len(inside), 2048):
        ids = inside[start:start+2048]
        by_pitch = (lu(u.flat[ids]) @ values_by_speed).reshape(len(ids), nfield, len(pitch))
        z = np.einsum("bfx,bx->fb", by_pitch, lx(xi.flat[ids]), optimize=False)
        images[:, ids] = np.abs(z)
        if complex_species is not None:
            complex_images[:, ids] = z[complex_species::ns]
        loc = (check_ids >= ids[0]) & (check_ids <= ids[-1])
        checks[:, loc] = z[:, np.searchsorted(ids, check_ids[loc])]
    if not (np.isfinite(images[:, inside]).all() and np.isnan(images[:, ~support.ravel()]).all()):
        raise ValueError('Velocity interpolation produced invalid values')
    normalized = lambda a: 2*(a-speed[0])/(speed[-1]-speed[0])-1
    vu, vx = legvander(normalized(speed), len(speed)-1), legvander(pitch, len(pitch)-1)
    bu = legvander(normalized(u.flat[check_ids]), len(speed)-1)
    bx = legvander(xi.flat[check_ids], len(pitch)-1)
    rows = []
    for j, case in enumerate(group):
        case.image = images[ns*j:ns*j+ns].reshape(ns, len(vertical), nx)
        case.complex_image = None
        if complex_species is not None:
            case.complex_image = complex_images[j].reshape(len(vertical), nx)
            np.testing.assert_array_equal(np.isfinite(case.complex_image), support)
            np.testing.assert_allclose(abs(case.complex_image[support]), case.image[complex_species, support],
                                       rtol=7e-8, atol=0)
        for species, field in enumerate(case.response):
            coeff = np.linalg.solve(vx, np.linalg.solve(vu, field).T).T
            independent = np.einsum("bi,ij,bj->b", bu, coeff, bx)
            other = checks[ns*j+species]
            error = float(np.max(abs(independent - other)))
            np.testing.assert_allclose(independent, other, rtol=2e-10, atol=2e-10)
            amp = case.image[species, support]
            pk = inside[int(np.argmax(amp))]
            pk_u, pk_xi = u.flat[pk], xi.flat[pk]
            pk_bary = (lu([pk_u]) @ field @ lx([pk_xi]).T).item()
            pk_modal = (legvander([normalized(pk_u)], len(speed)-1) @ coeff
                        @ legvander([pk_xi], len(pitch)-1).T).item()
            np.testing.assert_allclose(pk_bary, pk_modal, rtol=2e-10, atol=2e-10)
            np.testing.assert_allclose(amp.max(), abs(pk_bary), rtol=8e-8, atol=1e-8)
            rows.append(dict(case=case.meta["case"], ky=case.meta["ky"], E_MAX=cutoff,
                             N_ENERGY=len(speed), N_XI=len(pitch), species=species,
                             t=case.meta["t_end"], status=STATUS[case.meta["status"]],
                             theta_rad=case.meta["theta"], u_min=speed[0], u_max=speed[-1],
                             xi_min=pitch[0], xi_max=pitch[-1], color_limit=cap,
                             native_peak=float(abs(field).max()), sampled_peak=abs(pk_bary),
                             sampled_peak_u=pk_u, sampled_peak_E_over_T=pk_u**2, sampled_peak_xi=pk_xi,
                             peak_method_difference=abs(pk_bary-pk_modal),
                             pixels_inside=len(inside), pixels_outside=u.size-len(inside),
                             percent_inside_pixels_above_limit=100*np.count_nonzero(amp > cap)/len(inside),
                             max_node_difference=float(abs(node_check[ns*j+species]-field).max()),
                             max_complex_difference_at_97_test_pixels=error))
    return horizontal, vertical, rows

def draw_panel(ax, case, species, cutoff, coords, norm, compact=False, *, node_alpha=.30,
               cmap=CMAP, hatch_color="white", extent=None, values=None):
    u, xi = case.speed, case.pitch
    rad = np.sqrt(cutoff)
    image = np.ma.masked_invalid(case.image[species] if values is None else values)
    native_region = Wedge((0, 0), u[-1], np.degrees(np.arccos(xi[-1])),
                          np.degrees(np.arccos(xi[0])), width=u[-1]-u[0], transform=ax.transData)
    ax.set_facecolor("white")
    artist = ax.imshow(image, cmap=cmap, norm=norm, extent=extent if extent is not None else (-rad, rad, 0, rad),
                       origin="lower", interpolation="nearest", aspect="equal", zorder=1)
    artist.set_clip_path(native_region)
    artist.set_clip_box(ax.bbox)
    top = float(image.max())
    if top > norm.vmax:
        marked = ax.contourf(*coords, image, levels=[norm.vmax, np.nextafter(float(top), np.inf)],
                             colors=[cmap.get_over()], hatches=["////"], corner_mask=False,
                             antialiased=False, zorder=2)
        marked.set_edgecolor(hatch_color)
        marked.set_linewidth(0)
        marked.set_clip_path(native_region)
        marked.set_clip_box(ax.bbox)
    rays = np.array([u[0], u[-1]])
    for sign in (-1, 1):
        tp = sign * case.meta["xi_tp"]
        line, = ax.plot(rays*tp, rays*np.sqrt(1-tp*tp), ls=(0, (4, 3)), lw=.55 if compact else .85,
                        color=MIRROR, zorder=3, clip_path=native_region)
        line.set_clip_box(ax.bbox)
    points = ax.scatter(u[:, None]*xi, u[:, None]*np.sqrt(1-xi**2),
                        s=(1.1 if compact else 4.2) if len(u)==8 else (.33 if compact else 1.35),
                        color="white", alpha=node_alpha, marker="o", linewidths=0, rasterized=True, zorder=4)
    points.set_clip_path(native_region)
    points.set_clip_box(ax.bbox)
    ax.set(xlim=(-rad, rad), ylim=(0, rad))
    if cutoff in (8,16):
        ax.set_xticks([-2, -1, 0, 1, 2] if cutoff == 8 else [-4, -2, 0, 2, 4])
        ax.set_yticks([0, 1, 2] if cutoff == 8 else [0, 2, 4])
    else:
        from matplotlib.ticker import MaxNLocator
        ax.xaxis.set_major_locator(MaxNLocator(5));ax.yaxis.set_major_locator(MaxNLocator(3))
    ax.tick_params(length=2.3, width=.55, labelsize=6.6 if compact else 9, pad=2)
    return artist

def positive_quadrature(case, floor, *, field=None):
    """Trace Re(R)=0 in (u,xi) and retain its positive-imaginary branch."""
    lu, lx = cardinal(case.speed), cardinal(case.pitch)
    if field is None:
        field = case.response[ELECTRON]
    # Sample the same tensor polynomial as the heatmap, including all four edges.
    s = (1 - np.cos(np.linspace(0, np.pi, 513))) / 2
    speeds = case.speed[0] + s * (case.speed[-1] - case.speed[0])
    pitch_angles = np.arccos(case.pitch[[0, -1]])
    pitches = np.cos(np.linspace(*pitch_angles, 721))
    speeds[[0, -1]], pitches[[0, -1]] = case.speed[[0, -1]], case.pitch[[0, -1]]
    wu, wx = lu(speeds), lx(pitches)
    speed_rows, pitch_rows = wu @ field, wx @ field.T
    mesh = speed_rows @ wx.T
    # Exclude cells adjoining a phase singularity rather than connecting across it.
    positive_real = np.ma.masked_where(mesh.imag <= floor, mesh.real)
    paths = contourpy.contour_generator(x=speeds, y=pitches, z=positive_real.T,
                                        corner_mask=False, line_type="Separate").lines(0)
    paths = [p for p in paths if len(p) >= 2]
    if not paths:
        return [], 0.

    # A marching-squares vertex lies on a coordinate edge. Polish its position
    # on that edge against the original complex polynomial, not the angle raster.
    ends = np.cumsum([len(p) for p in paths])
    points = np.concatenate(paths)
    # The contour library can round even the constant coordinate by a few ulps.
    nearest = []
    offsets = []
    for i, grid in enumerate((speeds, pitches)):
        k = np.clip(np.searchsorted(grid, points[:, i]), 1, len(grid)-1)
        lane = np.where(abs(grid[k]-points[:, i]) < abs(grid[k-1]-points[:, i]), k, k-1)
        nearest.append(lane)
        offsets.append(abs(grid[lane]-points[:, i]) / (1+abs(points[:, i])))
    fixed_speed = offsets[0] <= offsets[1]
    values = np.empty(len(points), dtype=complex)
    for axis, select, knots, fixed, basis, rows, sampled in (
        (1, fixed_speed, pitches, speeds, lx, speed_rows, mesh),
        (0, ~fixed_speed, speeds, pitches, lu, pitch_rows, mesh.T),
    ):
        if not np.any(select):
            continue
        lane = nearest[1-axis][select]
        np.testing.assert_allclose(fixed[lane], points[select, 1-axis], atol=2e-14, rtol=2e-14)
        points[select, 1-axis] = fixed[lane]
        k = np.clip(np.searchsorted(knots, points[select, axis]) - 1, 0, len(knots)-2)
        left, right = knots[k], knots[k+1]
        a, b = sampled[lane, k].real, sampled[lane, k+1].real
        bracket = np.signbit(a) != np.signbit(b)
        endpoint = np.where(abs(a) < abs(b), left, right)
        coeff = rows[lane]
        # Gauss nodes define the interpolant; interval bisection only locates
        # one crossing of that interpolant on the already identified edge.
        for _ in range(22):
            mid = (left + right) / 2
            real = np.einsum("bi,bi->b", basis(mid), coeff.real)
            same_sign = np.signbit(real) == np.signbit(a)
            left, right = np.where(same_sign, mid, left), np.where(same_sign, right, mid)
        root = np.where(bracket, (left + right) / 2, endpoint)
        points[select, axis] = root
        values[select] = np.einsum("bi,bi->b", basis(root), coeff)

    relative_residual = float(np.max(abs(values.real)) / np.max(abs(field)))
    if relative_residual > 1e-6:
        raise ValueError(f"{case.meta['case']}: positive phase contour residual {relative_residual:g}")
    u, xi = points.T
    velocity = np.column_stack((u*xi, u*np.sqrt(1-xi**2)))
    lines = []
    for start, end in zip(np.r_[0, ends[:-1]], ends, strict=True):
        positive = values[start:end].imag > floor
        breaks = np.flatnonzero(np.diff(np.r_[False, positive, False])).reshape(-1, 2)
        lines.extend(velocity[start+i:start+j] for i, j in breaks if j-i >= 2)
    return lines, relative_residual

@dataclass
class ElectronPanel:
    case: Snapshot
    coordinates: tuple
    phase: np.ndarray
    contours: list
    negative_contours: list

def snapshot_panel(case, cutoff, pixels, species=ELECTRON):
    """Reconstruct and verify both phase contours of an arbitrary native velocity grid."""
    x, y, _ = reconstruct_group([case], cutoff, pixels, np.inf, complex_species=species)
    field = case.response[species]
    scale = np.max(np.abs(field))
    floor = 64 * np.finfo(float).eps * scale
    phase = np.angle(case.complex_image)
    phase[np.abs(case.complex_image) <= floor] = np.nan
    positive, _ = positive_quadrature(case, floor, field=field)
    negative, _ = positive_quadrature(case, floor, field=field.conj())

    # Check both branches on the original complex polynomial, including their signs.
    lo, hi = case.speed[[0, -1]]
    vu = legvander(2*(case.speed-lo)/(hi-lo)-1, len(case.speed)-1)
    vx = legvander(case.pitch, len(case.pitch)-1)
    coeff = np.linalg.solve(vx, np.linalg.solve(vu, field).T).T
    for sign, paths in ((1, positive), (-1, negative)):
        if paths:
            par, perp = np.concatenate(paths).T
            speed = np.hypot(par, perp)
            response = legval2d(2*(speed-lo)/(hi-lo)-1, par/speed, coeff)
            if not np.all(sign*response.imag > floor) or np.max(np.abs(response.real)) > 1e-6*scale:
                raise ValueError(f"Phase contour does not match the native response in {case.meta['case']}")
    return ElectronPanel(case, (x, y), phase, positive, negative)

def add_phase_lines(ax, im, frame):
    for paths, color, style in ((frame.contours, GOLD, "solid"),
                                (frame.negative_contours, NEGATIVE_PHASE, NEGATIVE_DASH)):
        if paths:
            line = LineCollection(paths, colors=color, linestyles=style, linewidths=.98,
                                  path_effects=STROKE, capstyle="round", joinstyle="round", zorder=5)
            ax.add_collection(line)
            line.set_clip_path(im.get_clip_path())
            line.set_clip_box(ax.bbox)
