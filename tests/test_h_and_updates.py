import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import hreader,updates,diagnostics,core
from version import APP_ID

class HReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.p=Path(self.temp.name);hreader.CACHE.clear()
        self.cfg=dict(N_TOROIDAL=1,NONLINEAR_FLAG=0,VELOCITY_ORDER=1,BOX_SIZE=1,PROFILE_MODEL=1,PX0=0,
                      N_ENERGY=8,N_XI=16,N_SPECIES=2,N_RADIAL=2,N_THETA=4,THETA_PLOT=4,N_FIELD=3,
                      HIPREC_FLAG=1,Q=1.2,IPCCW=1,BTCCW=1,S=1,KY=.3,E_MAX=8,Z_1=1,Z_2=-1,BETAE_UNIT=.008,NU_EE=.02)
        (self.p/'input.cgyro.gen').write_text('\n'.join(f'{v} {k}' for k,v in self.cfg.items()))
        self.theta=np.array([-3.,-1.,.1,2.]);self.radial=np.array([-1.,0.]);energy=np.linspace(.01,7.5,8);xi=np.polynomial.legendre.leggauss(16)[0]
        grid=np.r_[[1,2,3,2,4,8,16,1,0,0,0],self.radial,self.theta,energy,xi];np.savetxt(self.p/'out.cgyro.grids',grid)
        np.savetxt(self.p/'out.cgyro.egrid',energy);np.savetxt(self.p/'out.cgyro.time',np.arange(3)[:,None]);np.savetxt(self.p/'out.cgyro.freq',np.tile([.15,.02],(3,1)))
        geo=np.array([self.theta,np.ones(4),1+.1*np.cos(self.theta)]);geo.astype('<f8').tofile(self.p/'bin.cgyro.geo')
        self.phi=(np.arange(24).reshape(3,2,4)+3+2j).astype('<c16');self.phi.tofile(self.p/'bin.cgyro.phib')
        self.h=(np.arange(3*8*16*2*2*4).reshape(3,8,16,2,2,4)/100+1+3j).astype('<c8');self.h.tofile(self.p/'bin.cgyro.hb')
    def tearDown(self):hreader.CACHE.clear();self.temp.cleanup()

    def test_indexed_slice_matches_full_native_transform(self):
        undo=np.exp(2j*np.pi*self.radial*1.2)
        for f,ith,s in [(0,0,0),(1,1,1),(2,3,0)]:
            expected=np.einsum('exp,p->ex',self.h[f,:,:,s,:,ith],undo)/(self.phi[f,:,ith]*undo).sum()
            d=hreader.read_slice(self.p,f,ith,[s]);np.testing.assert_allclose(d['response'][0],expected,rtol=1e-12)
            self.assertEqual(d['meta']['frame_index'],f);self.assertEqual(d['meta']['species_indices'],[s])
            self.assertEqual(d['response'].shape,(1,8,16));self.assertFalse(d['response'].flags.writeable)
        self.assertLess(hreader.CACHE.bytes,64000)

    def test_partial_tail_and_append_invalidate_cache(self):
        a=hreader.read_slice(self.p,1,1,[1]);self.assertIs(a,hreader.read_slice(self.p,1,1,[1]))
        with (self.p/'bin.cgyro.hb').open('r+b') as f:
            f.seek(self.h[0].nbytes);f.write((2*self.h[1]).tobytes())
        b=hreader.read_slice(self.p,1,1,[1]);np.testing.assert_allclose(b['response'],2*a['response'])
        with (self.p/'bin.cgyro.hb').open('ab') as f:f.write(b'partial')
        info=hreader.inspect(self.p);self.assertEqual(info['count'],3);self.assertEqual(info['partial_bytes'],7)
        hreader.read_slice(self.p,-1)
        with self.assertRaises(ValueError):hreader.read_slice(self.p,3)

    def test_catalog_and_scalar_report_do_not_read_h(self):
        with patch.object(diagnostics,'velocity',side_effect=AssertionError('eager H read')):
            d=diagnostics.load_result(self.p,load_velocity=False)
            self.assertIsNone(d['response']);self.assertTrue(diagnostics.summarize(d)['velocity'])
            with patch.object(core,'DATA',self.p/'work'):
                result=core.import_results(self.p/'out.cgyro.freq');self.assertEqual(result['imported'],1)

    def test_slice_export_round_trip_and_source_unchanged(self):
        before=hashlib.sha256((self.p/'bin.cgyro.hb').read_bytes()).hexdigest()
        d=hreader.read_slice(self.p,1,2,[1]);target=self.p/'slice.npz';hreader.export_slice(target,d)
        from hview import describe,prepare,figure
        summary=describe(target);self.assertEqual(summary['species'],[1])
        reconstructed=prepare(target,0,0,1,64);np.testing.assert_array_equal(reconstructed['data']['response'],d['response'])
        fig=figure(reconstructed,'all');self.assertEqual(len(fig.axes),8);fig.clear()
        self.assertEqual(hashlib.sha256((self.p/'bin.cgyro.hb').read_bytes()).hexdigest(),before)

    def test_single_precision_fields_keep_h_complex64(self):
        self.cfg['HIPREC_FLAG']=0;(self.p/'input.cgyro.gen').write_text('\n'.join(f'{v} {k}' for k,v in self.cfg.items()))
        geo=np.array([self.theta,np.ones(4),1+.1*np.cos(self.theta)]);geo.astype('<f4').tofile(self.p/'bin.cgyro.geo')
        self.phi.astype('<c8').tofile(self.p/'bin.cgyro.phib')
        d=hreader.read_slice(self.p,2,2,[1]);self.assertTrue(np.isfinite(d['response']).all())

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.p=Path(self.temp.name);self.patcher=patch.object(updates,'DATA',self.p);self.patcher.start()
    def tearDown(self):self.patcher.stop();self.temp.cleanup()
    def package(self,version='0.3.0',extra=None):
        p=self.p/(version+'.zip')
        with zipfile.ZipFile(p,'w') as z:
            files={'release.json':json.dumps(dict(app_id=APP_ID,version=version)), 'app.py':'print("test only")',
                   'desktop.py':'# fixture', 'check_environment.py':'raise SystemExit(0)'}
            for name,value in files.items():z.writestr('cgyro_linear/'+name,value)
            if extra:
                for name,value in extra.items():z.writestr(name,value)
        m=dict(app_id=APP_ID,version=version,min_python='3.10',url='https://example.org/'+p.name,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),size=p.stat().st_size)
        return p,m

    def test_stage_activate_second_version_and_rollback(self):
        for v in ['0.3.0','0.4.0']:
            p,m=self.package(v);r=updates.stage(p,m);self.assertTrue(Path(r['path'],'app.py').exists());updates.activate()
        self.assertEqual(updates.read(self.p/'updates/active.json')['version'],'0.4.0')
        self.assertEqual(updates.rollback()['version'],'0.3.0')
        self.assertEqual(updates.rollback()['version'],'原始安装')
        self.assertFalse((self.p/'updates/active.json').exists())

    def test_wrong_product_hash_and_zip_paths_rejected(self):
        p,m=self.package()
        for bad in [dict(m,app_id='nonlinear'),dict(m,sha256='0'*64),dict(m,url='http://example.org/file.zip')]:
            with self.assertRaises(ValueError):updates.stage(p,bad)
        for path in ['../outside.py','cgyro_linear/../../outside.py','cgyro_linear/evil:outside.py','cgyro_linear/.venv/bin/python']:
            p,m=self.package(extra={path:'bad'})
            with self.assertRaises(ValueError):updates.stage(p,m)
        self.assertFalse((self.p/'outside.py').exists());self.assertFalse((self.p/'updates/active.json').exists())

    def test_failed_dependency_check_keeps_active_version(self):
        p,m=self.package();updates.stage(p,m);updates.activate();before=(self.p/'updates/active.json').read_bytes()
        p,m=self.package('0.4.0')
        with patch.object(updates.subprocess,'run') as run:
            run.return_value.returncode=1;run.return_value.stdout='missing dependency';run.return_value.stderr=''
            with self.assertRaisesRegex(ValueError,'依赖'):updates.stage(p,m)
        self.assertEqual((self.p/'updates/active.json').read_bytes(),before)

    def test_https_release_feed_and_stream_download(self):
        p,m=self.package('99.0.1');payload=p.read_bytes()
        with patch.object(updates,'get_json',side_effect=[{'assets':[{'name':'linear-update.json','browser_download_url':'https://example.org/feed.json'}]},m]):
            info=updates.check({'repository':'tdxy-liu/cgyro-linear-tools'});self.assertTrue(info['available'])
        class Response(io.BytesIO):
            def geturl(self):return m['url']
        with patch.object(updates,'opener') as op:
            op.return_value.open.return_value=Response(payload)
            downloaded=updates.download(m)
            self.assertEqual(downloaded.read_bytes(),payload)
        with self.assertRaises(ValueError):updates.https('https://user:secret@example.org/path')

if __name__=='__main__':unittest.main()
