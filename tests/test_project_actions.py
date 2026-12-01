import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core
import project_actions as actions
import remote_agent
import test_h_and_updates as fixtures


class ProjectActionsTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup);self.root=Path(temporary.name)
        cfg=dict(core.connection(),mode='local',remote_base=str(self.root/'server'))
        for context in (patch.object(core,'DATA',self.root/'data'),patch.object(core,'connection',return_value=cfg)):
            context.start();self.addCleanup(context.stop)
        self.manifest=core.plan(dict(input=core.BASELINE.read_text(encoding='utf-8'),axes={'KY':[.2,.3,.4]},diagnostics='velocity'))
        self.folder=core.project(self.manifest['id']);self.manifest.update(status='submitted',job_id='123')
        core.dump(self.folder/'manifest.json',self.manifest)
        self.state=dict(receipt=dict(job_id='123'),scheduler='123_0|COMPLETED|0:0|00:10:00\n123_1|OUT_OF_MEMORY|0:125|00:00:20\n123_2|FAILED|1:0|00:00:21',
                        cases=[dict(case=case['id'],run=str(Path(self.manifest['remote_root'])/'runs/123'/case['id'])) for case in self.manifest['cases']])

    def inputs(self,ids=('case_0001','case_0002')):
        return {cid:(self.folder/cid/'input.cgyro').read_text(encoding='utf-8') for cid in ids}

    def test_retry_keeps_exact_subset_resources_and_original_files(self):
        before={str(p.relative_to(self.folder)):core.sha(p) for p in self.folder.rglob('*') if p.is_file()}
        resources=dict(self.manifest['resources'],threads=32,memory_gb=96)
        with patch.object(core,'remote',return_value=self.state):
            child=actions.create_retry(self.manifest['id'],self.inputs(),resources)
        self.assertEqual([c['id'] for c in child['cases']],['case_0001','case_0002'])
        self.assertEqual([c['index'] for c in child['cases']],[0,1])
        self.assertEqual(child['parent_project'],self.manifest['id']);self.assertEqual(child['status'],'prepared')
        self.assertNotIn('job_id',child);self.assertEqual(child['resources'],resources)
        for cid,text in self.inputs().items():self.assertEqual((core.project(child['id'])/cid/'input.cgyro').read_text(encoding='utf-8'),text)
        self.assertIn('--array=0-1%',(core.project(child['id'])/'submit.sbatch').read_text())
        self.assertEqual(before,{str(p.relative_to(self.folder)):core.sha(p) for p in self.folder.rglob('*') if p.is_file()})

    def test_edit_is_per_case_and_original_connection_is_retained(self):
        inputs=self.inputs();inputs['case_0001']=core.replace_input(inputs['case_0001'],{'N_ENERGY':12,'N_XI':36})
        with patch.object(core,'remote',return_value=self.state),patch.object(core,'connection',return_value=dict(core.connection(),environment='/different')):
            child=actions.create_retry(self.manifest['id'],inputs,self.manifest['resources'])
        self.assertEqual(child['cases'][0]['config']['N_ENERGY'],12)
        self.assertEqual(child['cases'][1]['config']['N_ENERGY'],self.manifest['cases'][2]['config']['N_ENERGY'])
        self.assertEqual(child['environment'],self.manifest['environment'])
        self.assertEqual(child['connection'],self.manifest['connection'])
        with self.assertRaises(ValueError):core.project_configuration(child['id'])

    def test_active_unknown_and_successful_cases_are_not_retried(self):
        for state in ('RUNNING','PENDING','UNKNOWN','COMPLETED'):
            value=dict(self.state,scheduler=f'123_1|{state}|0:0|00:00:00')
            with patch.object(core,'remote',return_value=value),self.assertRaises(ValueError):
                actions.create_retry(self.manifest['id'],self.inputs(['case_0001']),self.manifest['resources'])
        self.assertEqual(len(list((core.DATA/'projects').iterdir())),1)

    def test_no_selection_uses_only_terminal_failures(self):
        with patch.object(core,'remote',return_value=self.state):
            _,cases=actions.retry_selection(self.manifest['id'])
        self.assertEqual([c['id'] for c in cases],['case_0001','case_0002'])

    def test_invalid_edited_input_leaves_no_partial_project(self):
        inputs=self.inputs();inputs['case_0002']=core.replace_input(inputs['case_0002'],{'N_XI':17})
        with patch.object(core,'remote',return_value=self.state),self.assertRaises(ValueError):
            actions.create_retry(self.manifest['id'],inputs,self.manifest['resources'])
        self.assertEqual(len(list((core.DATA/'projects').iterdir())),1)
        self.assertEqual(list((core.DATA/'staging').iterdir()),[])

    def test_local_plot_link_reads_original_directory_without_copying_h(self):
        fixture=fixtures.HReaderTests();fixture.setUp();self.addCleanup(fixture.tearDown)
        run=Path(self.state['cases'][0]['run']);shutil.copytree(fixture.p,run)
        before=core.sha(run/'bin.cgyro.hb')
        with patch.object(core,'remote',return_value=self.state) as remote:
            result=actions.result_sources(self.manifest['id'],['case_0000'])
        self.assertEqual(result['sources'],[str(run)]);self.assertEqual(result['imported'],1)
        self.assertEqual(remote.call_args.args,(self.manifest['id'],'status'))
        self.assertFalse((self.folder/'downloads').exists());self.assertEqual(core.sha(run/'bin.cgyro.hb'),before)

    def test_missing_output_is_skipped_without_empty_plot_source(self):
        with patch.object(core,'remote',return_value=self.state):result=actions.result_sources(self.manifest['id'])
        self.assertFalse(result['sources']);self.assertEqual(len(result['skipped']),3)

    def test_ssh_plot_link_downloads_only_selected_cases(self):
        self.manifest['connection']['mode']='ssh';core.dump(self.folder/'manifest.json',self.manifest)
        value=dict(rows=[dict(source='/download/case_0001/out.cgyro.freq')],imported=1,skipped=[])
        with patch.object(core,'remote',return_value=value) as remote:
            result=actions.result_sources(self.manifest['id'],['case_0001'],False)
        remote.assert_called_once_with(self.manifest['id'],'download',False,case_ids=['case_0001'])
        self.assertEqual(result['sources'],['/download/case_0001'])

    def test_remote_agent_filters_download_without_renumbering_cases(self):
        core.dump(self.root/'receipt.json',dict(job_id='123'))
        with patch.object(remote_agent,'stream_download') as download:
            remote_agent.check_or_download(self.root,self.manifest,dict(action='download',diagnostics=True,case_ids=['case_0002']),Path('/slurm'))
        filtered=download.call_args.args[1]
        self.assertEqual([c['id'] for c in filtered['cases']],['case_0002'])
        self.assertEqual(filtered['cases'][0]['index'],2)
        with self.assertRaises(ValueError):
            remote_agent.check_or_download(self.root,self.manifest,dict(action='download',diagnostics=True,case_ids=['../escape']),Path('/slurm'))


if __name__=='__main__':unittest.main()
