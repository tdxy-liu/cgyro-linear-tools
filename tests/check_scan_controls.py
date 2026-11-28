"""Real Tk regression for parameter-specific defaults and mode round trips."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop import Workbench
from audit_desktop import settle
import scan_parameters as sp

app=Workbench()
try:
    settle(app)
    assert not any(v.get() for v in app.plot_choices.values())
    source=app.parameter_source()[1]
    for axis in app.axis_editors:
        editor=axis['main']
        assert float(editor.values.get())==source[editor.name]
        editor.mode.set('实际值范围');editor.render_values()
        assert float(editor.start.get())==source[editor.name] and editor.count.get()=='1'
        editor.mode.set('原值倍数');editor.render_values()
        assert [float(editor.definition()[k]) for k in ('start','end','count')]==[1,3,3]
    editor=app.axis_editors[0]['main']
    editor.set_name('N_XI')
    assert float(editor.values.get())==source['N_XI']
    editor.load(dict(name='NU_EE',mode='factor',start=.5,end=2,count=4))
    saved=editor.definition()
    editor.mode.set('实际值范围');editor.render_values()
    assert float(editor.start.get())==source['NU_EE']
    editor.mode.set('原值倍数');editor.render_values()
    assert editor.definition()==saved
    scan=dict(ky=dict(mode='original'),axes=[saved])
    app.restore_scan_definition(scan)
    result=app.resolve_scan()
    assert result['count']==4
    for point,factor in zip(result['points'],[.5,1,1.5,2]):
        assert abs(point['NU_EE']-source['NU_EE']*factor)<1e-14
    print(json.dumps(dict(parameter_defaults=True,separate_factor_defaults=True,mode_roundtrip=True,
                         empty_plot_selection=True,version=__import__('version').VERSION)))
finally:
    app.destroy()
