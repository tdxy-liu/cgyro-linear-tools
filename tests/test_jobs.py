import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core
import job_status
import scan_parameters as sp

class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        cfg=dict(core.connection(),mode='local',remote_base=str(self.root/'server'))
        self.data=patch.object(core,'DATA',self.root/'data');self.data.start();self.addCleanup(self.data.stop)
        self.connection=patch.object(core,'connection',return_value=cfg);self.connection.start();self.addCleanup(self.connection.stop)

    def plan(self,**kw):
        return core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.2,.3,.4]},**kw))

    def remote_copy(self,m):
        local=core.project(m['id']);remote=Path(m['remote_root']);shutil.copytree(local,remote)
        for root in (local,remote):
            core.dump(root/'preflight.json',{'passed':True});(root/'preflight_python').write_text(sys.executable)
        return local,remote

    def test_scheduler_rows_do_not_duplicate_steps_and_queue_is_current(self):
        m=self.plan();m.update(status='submitted',job_id='123')
        result=dict(scheduler='123_0|COMPLETED|0:0|00:10:00\n123_0.batch|FAILED|1:0|00:10:00\n123_1|PENDING|0:0|00:00:00',
                    queue='123_1|RUNNING|00:00:12|node01\n123_2|PENDING|0:00|Resources',
                    cases=[dict(case=m['cases'][0]['id'],exit='EXIT: (CGYRO) Linear converged')])
        rows=job_status.case_rows(m,result)
        self.assertEqual([r['state'] for r in rows],['COMPLETED','RUNNING','PENDING'])
        self.assertEqual(rows[0]['reason'],'频率收敛');self.assertEqual(rows[2]['reason'],'等待资源')
        self.assertEqual(rows[1]['reason'],'—')
        self.assertEqual(job_status.summary(rows),'排队 1 / 运行 1 / 完成 1 / 异常 0 / 待查 0')

    def test_delete_is_recoverable_and_does_not_touch_jobs_or_results(self):
        m=self.plan();folder,remote=self.remote_copy(m)
        (folder/'submit.json').write_text('{"job_id":"123"}');(remote/'receipt.json').write_text('{"job_id":"123"}')
        hashes={str(p.relative_to(folder)):core.sha(p) for p in folder.rglob('*') if p.is_file()}
        self.assertEqual(core.delete_projects([m['id']]),1)
        self.assertTrue((folder/'deleted.json').exists());self.assertTrue((remote/'receipt.json').exists())
        core.delete_projects([m['id']],restore=True)
        self.assertEqual(hashes,{str(p.relative_to(folder)):core.sha(p) for p in folder.rglob('*') if p.is_file()})
        with self.assertRaises(ValueError):core.delete_projects(['../other'])

    def test_preferences_retain_user_values_and_do_not_modify_existing_project(self):
        m=self.plan();before=core.sha(core.project(m['id'])/'manifest.json')
        values=dict(m['resources'],threads=8,memory_gb=24,parallel=40)
        core.save_resource_preferences(values)
        self.assertEqual(core.load_resource_preferences(),values)
        with self.assertRaises(ValueError):core.save_resource_preferences(dict(values,memory_gb=''))
        self.assertEqual(core.load_resource_preferences(),values)
        self.assertEqual(before,core.sha(core.project(m['id'])/'manifest.json'))

    def test_resource_edit_updates_both_scripts_and_requires_new_preflight(self):
        m=self.plan();folder,remote=self.remote_copy(m)
        before={c['id']:core.sha(folder/c['id']/'input.cgyro') for c in m['cases']}
        values=dict(m['resources'],threads=8,memory_gb=24)
        updated=core.update_project_resources(m['id'],values)
        self.assertEqual(updated['status'],'prepared')
        for root in (folder,remote):
            self.assertEqual(core.read(root/'manifest.json')['resources'],values)
            self.assertIn('--mem=24G',(root/'submit.sbatch').read_text())
            self.assertFalse((root/'preflight.json').exists())
            self.assertFalse((root/'preflight_python').exists())
            self.assertEqual(before,{c['id']:core.sha(root/c['id']/'input.cgyro') for c in m['cases']})

    def test_resource_edit_refuses_remote_submission_intent(self):
        m=self.plan();folder,remote=self.remote_copy(m);(remote/'submit_intent.json').write_text('{}')
        before=core.sha(folder/'manifest.json')
        with self.assertRaisesRegex(RuntimeError,'submitted'):
            core.update_project_resources(m['id'],dict(m['resources'],memory_gb=24))
        self.assertEqual(before,core.sha(folder/'manifest.json'))
        self.assertTrue((remote/'preflight.json').exists())

    def test_resource_edit_can_retry_after_lost_reply(self):
        m=self.plan();folder,remote=self.remote_copy(m);execute=core.execute_task
        values=dict(m['resources'],threads=8,memory_gb=28)
        def lose_reply(*args,**kwargs):execute(*args,**kwargs);raise RuntimeError('connection lost')
        with patch.object(core,'execute_task',side_effect=lose_reply):
            with self.assertRaises(RuntimeError):core.update_project_resources(m['id'],values)
        core.update_project_resources(m['id'],values)
        self.assertEqual(core.read(folder/'manifest.json')['resources'],core.read(remote/'manifest.json')['resources'])

    def test_load_project_restores_original_input_and_exact_linked_scan(self):
        definition=dict(ky=dict(mode='list',values='.2,.3'),axes=[dict(name='N_ENERGY',mode='list',values='8,12',linked=[dict(name='N_XI',mode='list',values='16,36')])],fixed={})
        source=core.BASELINE.read_text()
        m=core.plan(dict(input=source,scan=definition,diagnostics='velocity'))
        spec=core.project_configuration(m['id'])
        self.assertEqual(spec['input'],source);self.assertEqual(spec['scan'],definition)
        (core.project(m['id'])/'source.cgyro').unlink()  # older releases have no source copy
        restored=core.project_configuration(m['id'])
        points=sp.resolve(core.parse_input(restored['input']),sp.parser_defaults(core.PARSER),restored['scan'],'velocity')['points']
        self.assertEqual([(p['KY'],p['N_ENERGY'],p['N_XI']) for p in points],[(c['config']['KY'],c['config']['N_ENERGY'],c['config']['N_XI']) for c in m['cases']])

if __name__=='__main__':unittest.main()
