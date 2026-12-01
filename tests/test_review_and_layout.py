"""Regression tests for v0.5.6 code review fixes and ky-paginated velocity-space layout."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _make_slice_npz(path: Path, *, ky: float, ne: int = 8, nxi: int = 16, emax: float = 8.0,
                    t_end: float = 100.0, beta: float = 0.008, nu: float = 0.02,
                    theta: float = 0.002635, seed: int = 0):
    rng = np.random.default_rng(seed)
    cfg = dict(
        N_SPECIES=2, N_ENERGY=ne, N_XI=nxi, KY=ky, E_MAX=emax,
        NONLINEAR_FLAG=0, N_TOROIDAL=1, BETAE_UNIT=beta, NU_EE=nu,
        SCALE_TRAP=1.0, Z_1=1, Z_2=-1,
    )
    gl = 0.5 * (np.polynomial.legendre.leggauss(ne)[0] + 1.0)
    u = np.sqrt(0.12 + (emax * 0.88 - 0.12) * gl)
    xi = np.polynomial.legendre.leggauss(nxi)[0]
    uu, xx = np.meshgrid(u, xi, indexing='ij')
    ion_re = np.exp(-0.35 * (uu - 0.8 - 0.1 * ky) ** 2) * np.cos(1.4 * xx + 0.3 * ky)
    ion_im = np.exp(-0.4 * (uu - 1.1) ** 2) * np.sin(1.8 * xx - 0.25 * uu) + 0.08 * rng.standard_normal(uu.shape) * 0.01
    ele_re = np.exp(-0.25 * (uu - 1.0) ** 2) * np.sin(1.5 * xx + 0.6 * uu + ky)
    ele_im = np.exp(-0.30 * (uu - 0.7) ** 2) * np.cos(1.6 * xx - 0.4 * uu)
    ion = ion_re + 1j * ion_im
    electron = ele_re + 1j * ele_im
    meta = dict(theta=theta, t_end=t_end, xi_tp=0.45, species_indices=[0, 1])
    np.savez_compressed(
        path,
        config=json.dumps(cfg),
        metadata=json.dumps(meta),
        response=np.array([ion, electron]),
        energy=u * u,
        xi=xi,
        time=np.array([t_end]),
    )
    return cfg, u * u, xi, np.array([ion, electron]), meta


class VelocityLayoutAndSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_ky_pagination_columns_and_four_row_order(self):
        import hview

        specs = [
            ('k02_a.npz', 0.2, 8, 16, 101.0),
            ('k02_b.npz', 0.2, 12, 24, 95.0),
            ('k02_c.npz', 0.2, 16, 32, 88.0),
            ('k03_a.npz', 0.3, 8, 16, 84.0),
            ('k03_b.npz', 0.3, 12, 24, 79.0),
            ('k04_a.npz', 0.4, 8, 16, 112.0),
        ]
        entries = []
        for idx, (fname, ky, ne, nxi, t_end) in enumerate(specs):
            p = self.root / fname
            _make_slice_npz(p, ky=ky, ne=ne, nxi=nxi, t_end=t_end, seed=idx)
            for sp in (1, 0):
                prep = hview.prepare(p, -1, 0, sp, 64, case_index=idx)
                for mode in ('phase', 'amplitude'):
                    entries.append((prep, mode))

        pages = list(hview.comparison_pages(entries, phase_lines=True, max_cols=4))
        self.assertEqual(len(pages), 3)
        self.assertIn('ky=0.2', pages[0][0])
        self.assertIn('ky=0.3', pages[1][0])
        self.assertIn('ky=0.4', pages[2][0])

        expected_main = [12, 8, 4]
        for (title, fig), exp_n in zip(pages, expected_main):
            main_axes = [ax for ax in fig.axes if getattr(ax, '_colorbar', None) is None]
            self.assertEqual(len(main_axes), exp_n, f'Unexpected axes on {title}')
            self.assertTrue(all(ax.get_visible() for ax in main_axes), 'No blank/hidden panels allowed')

            row_labels = sorted(
                [t for t in fig.texts if getattr(t, '_cgyro_no_wrap', False)],
                key=lambda t: -t.get_position()[1],
            )
            texts = [t.get_text() for t in row_labels]
            self.assertEqual(len(texts), 4)
            self.assertIn('离子 1幅值', texts[0])
            self.assertIn('离子 1幅角', texts[1])
            self.assertIn('电子幅值', texts[2])
            self.assertIn('电子幅角', texts[3])
            fig.clear()

    def test_plots_velocity_pages_matches_ky_layout(self):
        import plots

        data = []
        for idx, (ky, ne, nxi, t_end) in enumerate([(0.2, 8, 16, 101.0), (0.2, 12, 24, 95.0), (0.3, 8, 16, 84.0)]):
            p = self.root / f'case_{idx}.npz'
            cfg, energy, xi, resp, meta = _make_slice_npz(p, ky=ky, ne=ne, nxi=nxi, t_end=t_end, seed=idx + 10)
            data.append(dict(
                cfg=cfg, energy=energy, xi=xi, response=resp, meta=meta,
                t=np.array([0.0, t_end]), freq=np.array([[0.1, 0.02], [0.15, 0.04]]),
                status='freq_stop', source=str(p),
            ))

        pages = list(plots.velocity_pages(data, pixels=64, ion_species=0, phase_lines=False))
        self.assertEqual(len(pages), 2)
        main_p0 = [ax for ax in pages[0][1].axes if getattr(ax, '_colorbar', None) is None]
        main_p1 = [ax for ax in pages[1][1].axes if getattr(ax, '_colorbar', None) is None]
        self.assertEqual(len(main_p0), 8)
        self.assertEqual(len(main_p1), 4)
        self.assertEqual(len(pages[0][1].legends[0].get_texts()), 1)
        for _, fig in pages:
            fig.clear()

    def test_finish_is_idempotent(self):
        from matplotlib.figure import Figure
        import plot_style

        fig = Figure(figsize=(5, 3), dpi=100)
        ax = fig.subplots(1, 1)
        ax.plot([0, 1], [0, 1])
        plot_style.style_header(fig, '测试标题', '副标题')
        plot_style.finish(fig, overrides={'fs': 12.0})
        sizes_once = [t.get_fontsize() for t in fig.texts]
        plot_style.finish(fig, overrides={'fs': 12.0})
        sizes_twice = [t.get_fontsize() for t in fig.texts]
        self.assertEqual(sizes_once, sizes_twice)
        fig.clear()

    def test_update_connection_keeps_default_http_proxy_and_logs_corrupt_config(self):
        import update_connection as uc

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(uc.UPDATE_CONFIG_ENV, None)
            cfg = uc.UpdateProxyConfig()
            self.assertEqual(cfg.mode, 'http')
            self.assertEqual(cfg.http_proxy, uc.DEFAULT_HTTP_PROXY)

        bad = self.root / 'bad_proxy.json'
        bad.write_text('{not-valid-json', encoding='utf-8')
        with patch.dict(os.environ, {uc.UPDATE_CONFIG_ENV: str(bad)}):
            with self.assertLogs(uc.LOGGER, level='WARNING'):
                loaded = uc.load_update_proxy_config()
            self.assertEqual(loaded.mode, 'http')
            self.assertEqual(loaded.http_proxy, uc.DEFAULT_HTTP_PROXY)

    def test_updates_validate_app_does_not_execute_untrusted_script(self):
        import updates

        app_dir = self.root / 'staged_app'
        app_dir.mkdir()
        (app_dir / 'release.json').write_text(
            json.dumps({'app_id': updates.APP_ID, 'version': '0.5.7', 'min_python': '3.10'}),
            encoding='utf-8',
        )
        (app_dir / 'app.py').write_text('x = 1\n', encoding='utf-8')
        (app_dir / 'desktop.py').write_text('y = 2\n', encoding='utf-8')
        (app_dir / 'requirements.txt').write_text('numpy>=1.26,<3\n', encoding='utf-8')
        marker = self.root / 'pwned.txt'
        (app_dir / 'check_environment.py').write_text(
            f'from pathlib import Path\nPath({str(marker)!r}).write_text("ran")\n',
            encoding='utf-8',
        )
        updates.validate_app(app_dir, {'version': '0.5.7', 'min_python': '3.10'})
        self.assertFalse(marker.exists(), 'validate_app must never execute untrusted archive scripts')

    def test_h_panel_batches_never_splits_case_or_mixes_ky(self):
        import linear_workflow as flow

        records = []
        for idx, ky in enumerate((0.2, 0.2, 0.3, 0.4)):
            d = {'cfg': {'KY': ky}}
            for mode in ('amplitude', 'phase'):
                for sp in (0, 1):
                    records.append((idx, d, sp, mode))
        batches = flow.h_panel_batches(records, max_cols=4)
        self.assertEqual(len(batches), 3)
        self.assertEqual(len(batches[0]), 8)
        self.assertEqual(len(batches[1]), 4)
        self.assertEqual(len(batches[2]), 4)


if __name__ == '__main__':
    unittest.main()
