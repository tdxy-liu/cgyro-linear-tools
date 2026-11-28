import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core
import scan_parameters as sp


class ScanParameterTests(unittest.TestCase):
    def setUp(self):
        self.source=core.parse_input(core.BASELINE.read_text(encoding='utf-8'))
        self.defaults=sp.parser_defaults(core.PARSER)

    def resolve(self,axes=(),**kw):
        return sp.resolve(self.source,self.defaults,dict(ky=dict(mode='original'),axes=list(axes),**kw))

    def test_default_preserves_input_and_no_implicit_grid_scan(self):
        result=self.resolve()
        self.assertEqual(result['points'],[dict(KY=self.source['KY'])])
        self.assertEqual(result['count'],1)
        self.assertEqual(self.defaults['N_ENERGY'],8)
        self.assertIn('TEMP_11',self.defaults)

    def test_value_modes_and_exact_integer_ranges(self):
        self.assertEqual(sp.list_values('np.linspace(8,12,5)'),[8,9,10,11,12])
        self.assertEqual(sp.list_values('np.arange(16,37,2)'),list(range(16,37,2)))
        self.assertEqual(sp.list_values('[0.5, 2, 4]'),[.5,2,4])
        self.assertEqual(sp.list_values('3d-1'),[.3])
        fields=sp.catalog(self.defaults,self.source)
        v=sp.values(dict(mode='factor',start=.5,end=2,count=4),'NU_EE',self.source,fields)
        for a,b in zip(v,[.5,1,1.5,2]):self.assertAlmostEqual(a,self.source['NU_EE']*b)
        with self.assertRaisesRegex(ValueError,'整数'):
            self.resolve([dict(name='N_ENERGY',mode='range',start=8,end=9,count=3)])

    def test_expression_grammar_is_bounded_and_never_executes_code(self):
        for x in ["__import__('os').system('echo no')",'np.ones(100)',"open('test')",'np.arange(0,1e20)',
                  'np.linspace(0,1,1e9)','[True,False]','[[1,2]]','1/0','float("nan")']:
            with self.subTest(x=x),self.assertRaises((ValueError,TypeError)):sp.list_values(x)

    def test_independent_axes_and_linked_values_have_different_cardinality(self):
        ne=dict(name='N_ENERGY',mode='list',values='8,12')
        nx=dict(name='N_XI',mode='list',values='16,36')
        self.assertEqual(self.resolve([ne,nx])['count'],4)
        linked=dict(ne,linked=[nx]);r=self.resolve([linked])
        self.assertEqual(r['count'],2)
        self.assertEqual([(p['N_ENERGY'],p['N_XI']) for p in r['points']],[(8,16),(12,36)])
        with self.assertRaisesRegex(ValueError,'等长'):self.resolve([dict(ne,linked=[dict(nx,values='16')])])

    def test_conflicts_duplicates_and_zero_original(self):
        axis=dict(name='N_ENERGY',mode='list',values='8,12')
        for scan in [dict(axes=[axis,axis]),dict(axes=[axis],fixed=dict(N_ENERGY=8)),
                     dict(axes=[dict(axis,values='8,8')]),dict(axes=[dict(axis,name='NOT_A_PARAMETER')])]:
            with self.subTest(scan=scan),self.assertRaises(ValueError):sp.resolve(self.source,self.defaults,scan)
        self.source['BETAE_UNIT']=0
        with self.assertRaisesRegex(ValueError,'原值为零'):
            self.resolve([dict(name='BETAE_UNIT',mode='factor',start=1,end=2,count=2)])

    def test_ky_log_time_scaling_and_no_scaling_below_one(self):
        scan=dict(ky=dict(mode='log',start=.5,end=2,count=3),scale_time_with_ky=True)
        points=sp.resolve(self.source,self.defaults,scan)['points']
        self.assertEqual([p['KY'] for p in points],[.5,1.,2.])
        self.assertNotIn('MAX_TIME',points[0]);self.assertNotIn('MAX_TIME',points[1])
        self.assertEqual(points[2]['MAX_TIME'],self.source['MAX_TIME']/2)
        scan['axes']=[dict(name='MAX_TIME',mode='original')]
        with self.assertRaisesRegex(ValueError,'时间参数'):sp.resolve(self.source,self.defaults,scan)

    def test_output_and_zeff_guards(self):
        scan=dict(fixed=dict(H_PRINT_FLAG=1))
        with self.assertRaisesRegex(ValueError,'输出参数'):sp.resolve(self.source,self.defaults,scan,'scalar')
        self.assertEqual(sp.resolve(self.source,self.defaults,scan)['points'][0]['H_PRINT_FLAG'],1)
        self.source.update(Z_EFF_METHOD=2,COLLISION_MODEL=4)
        with self.assertRaisesRegex(ValueError,'Z_EFF'):self.resolve(fixed=dict(Z_EFF=2))
        self.assertEqual(self.resolve(fixed=dict(Z_EFF=2,Z_EFF_METHOD=1,COLLISION_MODEL=1))['count'],1)

    def test_preview_points_equal_generated_inputs_and_manifest(self):
        scan=dict(ky=dict(mode='list',values='.2,.3'),fixed=dict(FREQ_TOL=.002),axes=[
            dict(name='N_ENERGY',mode='list',values='8,12',linked=[dict(name='N_XI',mode='list',values='16,36')])])
        saved=copy.deepcopy(scan);resolved=sp.resolve(self.source,self.defaults,scan)
        with tempfile.TemporaryDirectory() as temp,patch.object(core,'DATA',Path(temp)):
            m=core.plan(dict(input=core.BASELINE.read_text(encoding='utf-8'),scan=scan,diagnostics='input'))
            self.assertEqual(len(m['cases']),4)
            self.assertEqual(m['scan_definition'],saved)
            for case,expected in zip(m['cases'],resolved['points']):
                for key,value in expected.items():self.assertEqual(case['config'][key],value)
                self.assertEqual(case['config']['H_PRINT_FLAG'],self.source['H_PRINT_FLAG'])
                self.assertEqual(case['config']['BETAE_UNIT'],self.source['BETAE_UNIT'])
                self.assertEqual(case['config']['THETA_PLOT'],self.source['THETA_PLOT'])
            self.assertIn('--array=0-3%',core.sbatch(m))
        self.assertEqual(scan,saved)


if __name__=='__main__':unittest.main()
