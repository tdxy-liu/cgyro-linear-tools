"""Real Tk regression: deleting linked parameters must collapse the sidebar."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def check(app, screenshots=None):
    from tkinter import ttk
    from audit_desktop import settle, snapshot
    from ui_layout import ScrollFrame

    report = []
    for size in ('1280x900', '1120x760'):
        app.geometry(size + '+20+20')
        for count in (1, 3):
            definition = dict(ky=dict(mode='original'), axes=[
                dict(name=name, mode='original')
                for name in ('N_ENERGY', 'N_XI', 'NU_EE')[:count]])
            app.restore_scan_definition(definition)
            settle(app)
            axis = app.axis_editors[count - 1]
            add = next(w for w in axis['box'].winfo_children()
                       if isinstance(w, ttk.Button) and '同轴联动参数' in w.cget('text'))
            scroll = axis['box']
            while not isinstance(scroll, ScrollFrame):
                scroll = scroll.master

            def dimensions():
                return dict(card=axis['box'].winfo_height(), button=add.winfo_y(),
                            content=scroll.body.winfo_height(),
                            region=tuple(float(v) for v in scroll.canvas.cget('scrollregion').split()))

            baseline = dimensions()
            saved = app.scan_definition()
            for cycle in range(3):
                first = app.add_linked(count - 1, dict(name='SCALE_TRAP', mode='list', values='1,2'))
                middle = app.add_linked(count - 1, dict(name='BETAE_UNIT', mode='range', start='.001', end='.002', count='2'))
                last = app.add_linked(count - 1, dict(name='TEMP_1', mode='list', values='1,3'))
                settle(app)
                expanded = dimensions()
                assert expanded['card'] > baseline['card']
                last_y = last.winfo_y()
                kept = [first.definition(), last.definition()]
                for editor in (middle, first, last):
                    next(w for w in descendants(editor)
                         if isinstance(w, ttk.Button) and w.cget('text') == '移除').invoke()
                    settle(app)
                    if editor is middle:
                        assert [w.definition() for w in axis['linked']] == kept
                        assert last.winfo_y() < last_y
                        assert dimensions()['card'] < expanded['card']
                        scroll.canvas.yview_moveto(1)
                        settle(app)
                assert dimensions() == baseline, (size, count, cycle, baseline, dimensions())
                assert app.scan_definition() == saved
                assert not axis['container'].winfo_ismapped()
                assert scroll.canvas.yview()[1] > .999, scroll.canvas.yview()

            # Restoring a saved configuration without links must also release old height.
            for index in range(count):
                app.add_linked(index)
            settle(app)
            app.restore_scan_definition(saved)
            settle(app)
            assert dimensions() == baseline, (size, count, 'restore', baseline, dimensions())
            assert app.scan_definition() == saved
            assert all(not a['container'].winfo_ismapped() for a in app.axis_editors)
            scroll.canvas.yview_moveto(0)
            settle(app)
            if screenshots:
                snapshot(app, screenshots / f'{size}-{count}-axes-links-removed.png')
            report.append(dict(size=size, axes=count, cycles=3, restored_dimensions=baseline))
    print(json.dumps(dict(linked_layout='passed', cases=report), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='cgyro-linked-layout-') as folder, \
            patch.dict(os.environ, {'CGYRO_WORKBENCH_HOME': folder}):
        from desktop import Workbench
        app = Workbench()
        if not args.screenshots:
            app.attributes('-alpha', 0)
        try:
            check(app, args.screenshots)
        finally:
            app.close()


if __name__ == '__main__':
    main()
