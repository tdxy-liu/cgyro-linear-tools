import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import fitz
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import linear_workflow as flow


class LinearWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.cfg=dict(N_SPECIES=2,N_ENERGY=8,N_XI=16,KY=.3,E_MAX=8,NONLINEAR_FLAG=0,N_TOROIDAL=1,
                      BETAE_UNIT=.008,NU_EE=.02,Z_1=1,Z_2=-1)
        u=np.sqrt(np.linspace(.1,7,8));xi=np.polynomial.legendre.leggauss(16)[0]
        z=(u[:,None]-.8)+1j*(xi[None,:]+.2)
        self.file=self.root/'slice.npz'
        np.savez_compressed(self.file,config=json.dumps(self.cfg),metadata=json.dumps(dict(theta=.1,t_end=5,xi_tp=.5,species_indices=[1])),
                            response=np.array([z]),energy=u*u,xi=xi,time=np.array([5.]))

    def tearDown(self):self.temp.cleanup()

    def test_both_species_generate_separate_pages_and_preserve_values(self):
        with np.load(self.file) as z:
            values={k:z[k].copy() for k in z.files}
        electron=values['response'][0]
        values['response']=np.array([electron*2,electron])
        values['metadata']=json.dumps(dict(theta=.1,t_end=5,xi_tp=.5,species_indices=[0,1]))
        np.savez_compressed(self.file,**values)
        with patch.object(flow,'DATA',self.root/'work'):
            result=flow.generate([self.file],['h_amplitude'],dict(h_species_groups=['ion','electron'],pixels=64))
        with fitz.open(result['path']) as doc:
            self.assertEqual(len(doc),1)
            self.assertIn('离子',doc.get_toc()[0][1]);self.assertIn('电子',doc.get_toc()[0][1])
        for index,path in enumerate(result['data_files']):
            with np.load(path) as exported:
                np.testing.assert_array_equal(exported['response'][0],values['response'][index])
                self.assertEqual(json.loads(exported['metadata'].item())['species_indices'],[index])

    def test_species_selection_uses_charge_and_available_npz_species(self):
        info=flow.inspect_source(self.file)
        self.assertEqual(flow.h_species_for(info,{'h_species_groups':['ion']}),[])
        self.assertEqual(flow.h_species_for(info,{'h_species_groups':['electron']}),[1])
        info['cfg'].update(Z_1=-1,Z_2=1,Z_3=6);info['species']=[0,1,2]
        self.assertEqual(flow.h_species_for(info,{'h_species_groups':['ion']}),[1,2])
        self.assertEqual(flow.h_species_for(info,{'h_species_groups':['electron']}),[0])
        with self.assertRaises(ValueError):flow.h_species_for(info,{'h_species_groups':[]})

    def test_multiple_cases_share_pages_without_single_orphan(self):
        import hview
        with patch.object(flow,'DATA',self.root/'work'),patch.object(hview,'comparison_figure',wraps=hview.comparison_figure) as draw:
            result=flow.generate([self.file]*7,['h_amplitude'],dict(species=1,pixels=64))
        self.assertEqual(result['pages'],2)
        self.assertEqual(sorted(len(call.args[0]) for call in draw.call_args_list),[3,4])
        self.assertEqual(len(result['data_files']),7)

    def test_page_boundaries_keep_ion_and_electron_together(self):
        for count in range(1,20):
            records=[(case,{},species,'amplitude') for case in range(count) for species in (0,1)]
            pages=flow.h_panel_batches(records)
            self.assertEqual([r for page in pages for r in page],records)
            self.assertTrue(all(2<=len(page)<=6 and len(page)%2==0 for page in pages))
            self.assertEqual(len(pages),(len(records)+5)//6)

    def test_missing_h_structure_outputs_are_named(self):
        case=self.root/'case';case.mkdir()
        (case/'input.cgyro').write_text('\n'.join(f'{k}={v}' for k,v in self.cfg.items()))
        (case/'out.cgyro.time').touch()
        _,caps=flow.availability([case]);reason=caps['hbcut']['reason']
        self.assertIn('bin.cgyro.hb',reason);self.assertIn('out.cgyro.grids',reason)
        self.assertIn('out.cgyro.equilibrium',reason);self.assertIn('原计算目录',reason)
        self.assertNotIn('out.cgyro.time',reason);self.assertNotIn('元数据',reason)
        self.assertNotIn('完整 H 历史',reason)

    def test_slice_capabilities_and_nonlinear_rejection(self):
        info,caps=flow.availability([self.file])
        self.assertTrue(caps['h_real']['enabled']);self.assertFalse(caps['frequency']['enabled'])
        self.assertFalse(caps['ball']['enabled']);self.assertEqual(info[0]['species'],[1])
        folder=self.root/'nonlinear';folder.mkdir()
        (folder/'input.cgyro').write_text('NONLINEAR_FLAG=1\nN_TOROIDAL=1')
        with self.assertRaisesRegex(ValueError,'线性'):flow.inspect_source(folder)
        with self.assertRaisesRegex(ValueError,'不支持'):flow.generate([self.file],['triad'],{})

    def test_selected_components_and_portable_exports(self):
        import hreader
        with patch.object(flow,'DATA',self.root/'work'):
            result=flow.generate([self.file],['h_real','h_imag'],dict(species=1,pixels=64))
        with fitz.open(result['path']) as doc:
            self.assertEqual(len(doc),1)
            text=doc[0].get_text()
            self.assertIn('Re',text);self.assertIn('Im',text)
        saved=np.load(result['data_files'][0])
        original=np.load(self.file)
        np.testing.assert_array_equal(saved['response'],original['response'])
        saved.close();original.close()
        pages=[dict(path=result['path'],page=0,title='实虚部'),dict(path=result['path'],page=0,title='复核')]
        out=Path(flow.export_bundle(pages,self.root,'bundle',['pdf','png','svg'],72,True))
        with fitz.open(out/'bundle.pdf') as doc:
            self.assertEqual(len(doc),2);self.assertEqual([r[1] for r in doc.get_toc()],['实虚部','复核'])
        self.assertEqual(len(list(out.glob('*.png'))),2)
        self.assertEqual(len(list(out.glob('*.svg'))),2)
        self.assertTrue(list((out/'data').glob('*.npz')))
        with self.assertRaisesRegex(ValueError,'已存在'):flow.export_bundle(pages,self.root,'bundle')
        with self.assertRaises(ValueError):flow.export_bundle(pages,self.root,'../outside')
        with self.assertRaises(ValueError):flow.export_bundle([dict(pages[0],page=99)],self.root,'invalid')
        self.assertFalse((self.root/'invalid').exists())

    def test_report_frequency_selection_does_not_add_grid_error(self):
        # Report selection must preserve the user's requested content exactly.
        import diagnostics, plots
        cfg=dict(self.cfg)
        d=dict(cfg=cfg,t=np.array([0.,1.]),freq=np.array([[.1,.02],[.1,.02]]),source=str(self.file),status='freq_stop',
               response=None,meta={})
        row=diagnostics.summarize(d);row['source']=str(self.file)
        from matplotlib.figure import Figure
        with patch.object(plots,'DATA',self.root/'work'),patch.object(plots,'load_result',return_value=d),\
             patch.object(plots,'frequency_pages',return_value=[('freq',Figure(figsize=(3,2)))]),patch.object(plots,'heatmaps') as heat:
            plots.report([row],dict(kinds=['frequency'],axis='KY',separate_grid_error=True))
            heat.assert_not_called()

    def test_dmd_through_unified_route_preserves_modal_data(self):
        import plots
        from test_workbench import WorkbenchTests
        case=WorkbenchTests();case.setUp()
        try:
            case.synthetic()
            with patch.object(flow,'DATA',self.root/'work'),patch.object(plots,'DATA',self.root/'work'):
                result=flow.generate([case.folder],['dmd'],dict(start=0,rank=2,train_fraction=.75))
            self.assertEqual(result['pages'],2)
            self.assertTrue(any(p.endswith('_dmd.npz') for p in result['data_files']))
            self.assertFalse(result['warnings'])
            child=Path(result['data_files'][0]).parent/'report.json'
            self.assertEqual(json.loads(child.read_text(encoding='utf-8'))['embedded_in'],result['id'])
        finally:case.tearDown()


if __name__=='__main__':unittest.main()
