"""Maintainer-only extraction of audited numerical functions into a portable bundle."""
import ast
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]

def main():
    dest=HERE/'numerics';dest.mkdir(exist_ok=True)
    atlas=REPO/'analysis/JET_T_scan_figures_20261118'
    sources=[
        (atlas/'all_ky_barycentric_native_domain/plot_velocity.py', ['Snapshot','cardinal','log10_amplitude','log_amplitude_scale','set_log_amplitude_ticks','reconstruct_group','draw_panel']),
        (atlas/'all_ky_barycentric_native_domain/plot_electron_phase_atlas.py',['positive_quadrature']),
        (atlas/'all_ky_barycentric_native_domain/plot_final_electron_response.py',['ElectronPanel','snapshot_panel']),
        (atlas/'ky03_em8_electron_growth_events/plot_events.py',['add_phase_lines']),
    ]
    header='''"""Portable, audited complex interpolation and signed quadrature contours.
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
'''
    pieces=[header]; provenance=[]
    for source,names in sources:
        text=source.read_text(encoding='utf-8');lines=text.splitlines();nodes={n.name:n for n in ast.parse(text).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
        for name in names:
            node=nodes[name];start=min([node.lineno]+[d.lineno for d in node.decorator_list])-1
            pieces.append('\n'.join(lines[start:node.end_lineno]))
        provenance.append(dict(source=str(source.relative_to(REPO)),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),functions=names))
    code='\n\n'.join(pieces)+'\n'
    # Generalize the audited species-independent interpolation to 1+ species.
    edits={
        'speed, pitch = group[0].speed, group[0].pitch':'speed, pitch = group[0].speed, group[0].pitch\n    ns = len(group[0].response)\n    if any(len(case.response) != ns for case in group):\n        raise ValueError("Species counts differ within interpolation group")',
        'range(len(SPECIES))':'range(ns)',
        'z[complex_species::len(SPECIES)]':'z[complex_species::ns]',
        'images[2*j:2*j+2].reshape(2, len(vertical), nx)':'images[ns*j:ns*j+ns].reshape(ns, len(vertical), nx)',
        'checks[2*j+species]':'checks[ns*j+species]',
        'node_check[2*j+species]':'node_check[ns*j+species]',
        'species=SPECIES[species]':'species=species',
        'def snapshot_panel(case, cutoff, pixels):':'def snapshot_panel(case, cutoff, pixels, species=ELECTRON):',
        'complex_species=ELECTRON)\n    field = case.response[ELECTRON]':'complex_species=species)\n    field = case.response[species]',
        '    ax.set_xticks([-2, -1, 0, 1, 2] if cutoff == 8 else [-4, -2, 0, 2, 4])\n    ax.set_yticks([0, 1, 2] if cutoff == 8 else [0, 2, 4])':
        '    if cutoff in (8,16):\n        ax.set_xticks([-2, -1, 0, 1, 2] if cutoff == 8 else [-4, -2, 0, 2, 4])\n        ax.set_yticks([0, 1, 2] if cutoff == 8 else [0, 2, 4])\n    else:\n        from matplotlib.ticker import MaxNLocator\n        ax.xaxis.set_major_locator(MaxNLocator(5));ax.yaxis.set_major_locator(MaxNLocator(3))',
    }
    for old,new in edits.items():
        if old not in code:raise RuntimeError('Missing source fragment: '+old)
        code=code.replace(old,new)
    (dest/'velocity.py').write_text(code,encoding='utf-8')
    provenance.append(dict(adaptation='Dynamic species count and selected contour species; generic velocity-axis ticks. Interpolation formulas and contour algorithm unchanged.',replacements=edits))
    source=REPO/'analysis/dmd_validation_20261027/modal_core.py'
    (dest/'modal_core.py').write_bytes(source.read_bytes())
    provenance.append(dict(source=str(source.relative_to(REPO)),sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
    (dest/'provenance.json').write_text(json.dumps(provenance,indent=2),encoding='utf-8')
    copies={
        'JET_T_EM_input.cgyro':REPO/'analysis/JET_T_EM8_KY03_NUEE_TRAP_4GRID_H_20261127/submission/cases/SCALE_TRAP_1/NE08_NXI16/input.cgyro',
        'parser/cgyro_parse.py':REPO/'analysis/CGYRO_electron_parameter_audit_20261127/shenma_source/cgyro/bin/cgyro_parse.py',
        'parser/gacodeinput.py':REPO/'f2py/pygacode/gacodeinput.py',
    }
    for name,source in copies.items():
        p=HERE/'assets'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(source.read_bytes())

if __name__=='__main__':main()
