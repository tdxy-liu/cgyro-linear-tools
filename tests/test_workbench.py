import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core
import diagnostics

class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.folder=Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()

    def test_parser_rejects_duplicate_and_non_numeric(self):
        for s in ['KY=.3\nKY=.4','KY=$(whoami)','KY=nan']:
            with self.assertRaises(ValueError):core.parse_input(s)
        self.assertEqual(core.parse_input('KY=3d-1 # comment')['KY'],.3)

    def test_independent_grid_axes_and_native_parser(self):
        with patch.object(core,'DATA',self.folder):
            p=core.plan(dict(input=core.BASELINE.read_text(),axes=dict(N_ENERGY=[8,12],N_XI=[16,36]),diagnostics='velocity'))
            self.assertEqual({(c['config']['N_ENERGY'],c['config']['N_XI']) for c in p['cases']},{(8,16),(8,36),(12,16),(12,36)})
            for c in p['cases']:
                self.assertEqual(c['config']['H_PRINT_FLAG'],1)
                self.assertEqual(c['config']['THETA_PLOT'],c['config']['N_THETA'])
                self.assertEqual(c['config']['BETAE_UNIT'],.00848771)
            self.assertIn('--array=0-3%8',core.sbatch(p))

    def test_invalid_scan_no_remote_side_effect(self):
        with patch.object(core,'DATA',self.folder):
            with self.assertRaises(ValueError):core.plan(dict(input=core.BASELINE.read_text(),axes={'N_XI':[17]}))

    def test_site_partition_default_and_explicit_override(self):
        with patch.object(core,'DATA',self.folder), patch.dict(os.environ,{'CGYRO_DEFAULT_PARTITION':'hfacnormal01'}):
            p=core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.3]}))
            self.assertEqual(p['resources']['partition'],'hfacnormal01')
            self.assertIn('#SBATCH --partition=hfacnormal01',core.sbatch(p))
            p=core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.3]},resources={'partition':'tyhcnormal'}))
            self.assertEqual(p['resources']['partition'],'tyhcnormal')
        with patch.object(core,'DATA',self.folder), patch.dict(os.environ,{'CGYRO_DEFAULT_PARTITION':'bad;echo injected'}):
            with self.assertRaises(ValueError):core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.3]}))

    def test_auxiliary_input_and_custom_reference(self):
        file=self.folder/'input.gacode';file.write_text('test equilibrium input')
        with patch.object(core,'DATA',self.folder):
            p=core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.3]},auxiliary={'input.gacode':str(file)}))
            copied=core.project(p['id'])/'auxiliary/input.gacode'
            self.assertEqual(core.sha(copied),p['auxiliary'][0]['sha256'])
            with self.assertRaises(ValueError):core.plan(dict(input=core.BASELINE.read_text(),auxiliary={'../input.gacode':str(file)}))
        from plots import refs
        cfg={'N_ENERGY':12,'N_XI':36,'KY':.3}
        d=dict(cfg=cfg,status='freq_stop')
        self.assertEqual(refs([d],(12,36))[diagnostics.physical_key(cfg)],d)
        self.assertEqual(refs([d],(24,48)),{})

    def test_multispecies_and_adiabatic_velocity_layout(self):
        from plots import velocity_pages
        import matplotlib.pyplot as plt
        energy=np.linspace(.1,7,8);xi=np.polynomial.legendre.leggauss(16)[0]
        u=np.sqrt(energy)[:,None];z=(u-.7)+1j*(xi[None,:]+.3)
        cfg={'N_SPECIES':3,'N_ENERGY':8,'N_XI':16,'KY':.3,'E_MAX':8,'BETAE_UNIT':.01,'NU_EE':.02,'Z_1':1,'Z_2':-1,'Z_3':6}
        d=dict(cfg=cfg,meta={'theta':0.,'xi_tp':.5},source='synthetic',t=np.array([1.,2.]),freq=np.array([[.1,.02],[.1,.02]]),status='freq_stop',response=np.array([2*z,z,3*z]),energy=energy,xi=xi)
        pages=list(velocity_pages([d],pixels=64,ion_species=2));self.assertEqual(len(pages[0][1].axes),6)
        plt.close(pages[0][1])
        one=dict(d,cfg=dict(cfg,N_SPECIES=1),response=d['response'][:1])
        pages=list(velocity_pages([one],pixels=64));self.assertEqual(len(pages[0][1].axes),2)
        plt.close(pages[0][1])

    def test_reference_never_crosses_physics(self):
        a={'KY':.3,'N_ENERGY':8,'N_XI':16,'NU_EE':.02,'SCALE_TRAP':1,'N_FIELD':3}
        b=dict(a,N_ENERGY=24,N_XI=48)
        self.assertEqual(diagnostics.physical_key(a),diagnostics.physical_key(b))
        self.assertNotEqual(diagnostics.physical_key(a),diagnostics.physical_key(dict(b,NU_EE=.04)))
        self.assertNotEqual(diagnostics.physical_key(a),diagnostics.physical_key(dict(b,N_FIELD=1)))

    def synthetic(self,nonuniform=False):
        cfg={'N_ENERGY':8,'N_XI':16,'N_SPECIES':2,'KY':.3,'BETAE_UNIT':.00848771,'NU_EE':.02,'E_MAX':8,
             'N_RADIAL':2,'N_THETA':2,'HIPREC_FLAG':1,'THETA_PLOT':2,'N_TOROIDAL':1}
        (self.folder/'input.cgyro.gen').write_text('\n'.join(f'{v} {k}' for k,v in cfg.items()))
        t=np.arange(80)*.5
        if nonuniform:t[40]+=.1
        poles=np.array([.02-.15j,.01+.07j]);spatial=np.array([[1,2j,0,1],[0,1,1j,2]])
        phi=np.exp(t[:,None]*poles)@spatial;phi.astype('<c16').tofile(self.folder/'bin.cgyro.phib')
        np.savetxt(self.folder/'out.cgyro.time',t[:,None]);np.savetxt(self.folder/'out.cgyro.freq',np.tile([.15,.02],(len(t),1)))
        (self.folder/'out.cgyro.info').write_text('EXIT: (CGYRO) Linear terminated at max time')
        return self.folder/'out.cgyro.freq'

    def test_dmd_known_poles_and_holdout(self):
        path=self.synthetic(); rec,extra=diagnostics.dmd(path,rank=2,start=0)
        self.assertLess(rec['holdout_error']['point_relative_rms'],1e-9)
        got=sorted((p['omega'],p['gamma']) for p in rec['poles'])
        np.testing.assert_allclose(got,[[-.07,.01],[.15,.02]],atol=1e-10)
        self.assertLess(rec['train_end'],39.5)

    def test_dmd_rejects_nonuniform_output(self):
        path=self.synthetic(nonuniform=True)
        with self.assertRaisesRegex(ValueError,'uniform'): diagnostics.dmd(path,rank=2,start=0)

    def test_status_statistics(self):
        path=self.synthetic();d=diagnostics.load_result(path);d['freq'][:,1]=np.arange(80)
        self.assertEqual(diagnostics.summarize(d)['gamma'],69.5)
        d['status']='freq_stop';self.assertEqual(diagnostics.summarize(d)['gamma'],79)

    def test_binary_frequency_and_requeued_directory(self):
        path=self.synthetic();expected=diagnostics.load_result(path)['freq']
        expected.astype('<f8').tofile(self.folder/'bin.cgyro.freq');path.unlink()
        np.testing.assert_array_equal(diagnostics.load_result(self.folder/'bin.cgyro.freq')['freq'],expected)
        agent=core.module(core.HERE/'remote_agent.py','test_requeued_agent')
        old=self.folder/'runs/123/case_0000';old.mkdir(parents=True)
        latest=self.folder/'runs/123-r2/case_0000';latest.mkdir(parents=True)
        (self.folder/'runs/123-r1/case_0000').mkdir(parents=True)
        self.assertEqual(agent.latest_run(self.folder,'123','case_0000'),latest)

    def test_remote_submission_idempotency_and_uncertainty(self):
        agent=core.module(core.HERE/'remote_agent.py','test_remote_agent')
        realpath=Path;remote='/data/share/jinyue_liu/CGYRO/linear_workbench'; pid='0123456789ab'
        def fakepath(v):
            s=str(v)
            return self.folder/s[len(remote):].lstrip('/') if s.startswith(remote) else realpath(v)
        root=self.folder/pid;root.mkdir();(root/'preflight.json').write_text('{}')
        (root/'preflight_python').write_text(sys.executable+'\n')
        payload=dict(root=remote+'/'+pid,manifest=dict(id=pid,cases=[{}]),action='submit')
        mockresult=subprocess.CompletedProcess([],0,'12345\n','')
        with patch.object(agent,'Path',fakepath),patch.object(agent.subprocess,'run',return_value=mockresult) as run,patch.object(agent,'output'):
            agent.main(payload);agent.main(payload)
            self.assertEqual(run.call_count,1)
            (root/'receipt.json').unlink()
            with self.assertRaisesRegex(RuntimeError,'uncertain'):agent.main(payload)
            self.assertEqual(run.call_count,1)

if __name__=='__main__':unittest.main()
