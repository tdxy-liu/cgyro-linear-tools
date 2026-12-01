"""Failure-path regressions from the v0.5.2 review; no cluster or network access."""
import base64
import io
import json
import os
from pathlib import Path
import queue
import socket
import ssl
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tk_runtime import prepare_tk_runtime
prepare_tk_runtime()
import core
import diagnostics
import plots
import remote_agent as agent
import result_transfer
import transport
import updates
from desktop import Workbench
from job_ui import JobUI
import test_h_and_updates as fixtures
import test_workbench as workbench_fixtures


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)

    def fixture(self, cls):
        fixture=cls();fixture.setUp();self.addCleanup(fixture.tearDown)
        return fixture

    def test_integrity_guards_and_runner_survive_optimization(self):
        code='''import base64,sys
from pathlib import Path
import remote_agent
root=Path(sys.argv[1])
remote_agent.install_preflight_files(root,dict(files={'input.cgyro':base64.b64encode(b'changed').decode()}))
'''
        source=self.root/'input.cgyro';source.write_bytes(b'original')
        (self.root/'receipt.json').write_text('{}')
        for optimized in (False,True):
            flags=['-O'] if optimized else []
            result=subprocess.run([sys.executable,*flags,'-c',code,str(self.root)],
                                  cwd=core.HERE,capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('Remote file differs',result.stderr)
            self.assertEqual(source.read_bytes(),b'original')
        case=self.root/'case_0000';case.mkdir();(case/'input.cgyro').write_bytes(b'changed')
        core.dump(self.root/'manifest.json',dict(cases=[dict(id=case.name,input_sha256='0'*64)]))
        env=dict(os.environ,SLURM_SUBMIT_DIR=str(self.root),SLURM_ARRAY_TASK_ID='0',SLURM_ARRAY_JOB_ID='42',PYTHONOPTIMIZE='1')
        result=subprocess.run([sys.executable,str(core.HERE/'runner.py')],env=env,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse((self.root/'runs/42/case_0000/input.cgyro').exists())

    def test_failed_h_is_reported_in_mixed_and_velocity_only_reports(self):
        fixture=self.fixture(fixtures.HReaderTests)
        (fixture.p/'bin.cgyro.phib').write_bytes(b'broken')
        row=dict(diagnostics.summarize(diagnostics.load_result(fixture.p,load_velocity=False)),
                 id='fixture',source=str(fixture.p))
        with patch.object(plots,'DATA',self.root):
            report=plots.report([row],dict(kinds=['frequency','velocity']))
            self.assertEqual(len(report['warnings']),1)
            self.assertIn('速度空间未绘制',report['warnings'][0])
            self.assertIn(diagnostics.load_result(fixture.p)['meta']['velocity_error'],report['warnings'][0])
            with self.assertRaisesRegex(ValueError,'速度空间未绘制'):
                plots.report([row],dict(kinds=['velocity']))

    def test_report_forwards_nondefault_velocity_options(self):
        class StopProbe(Exception):pass
        data=dict(cfg=dict(KY=.3,N_ENERGY=8,N_XI=16),status='freq_stop')
        with patch.object(plots,'DATA',self.root),patch.object(plots,'load_result',return_value=data), \
                patch.object(plots,'velocity_pages',side_effect=StopProbe) as render:
            with self.assertRaises(StopProbe):
                plots.report([dict(source='fixture')],dict(kinds=['velocity'],pixels=64,phase_lines=False,ion_species=1))
        self.assertEqual(render.call_args.kwargs,dict(pixels=64,phase_lines=False,ion_species=1))

    def test_velocity_contours_and_legend_can_be_disabled(self):
        fixture=self.fixture(fixtures.HReaderTests)
        data=diagnostics.load_result(fixture.p)
        from matplotlib import pyplot as plt
        # velocity_pages imports the same module as the native H view.
        sys.path.insert(0,str(core.HERE/'numerics'))
        self.addCleanup(lambda:sys.path.remove(str(core.HERE/'numerics')))
        import velocity
        with patch.object(velocity,'add_phase_lines') as contours:
            pages=list(plots.velocity_pages([data],pixels=64,phase_lines=False))
            self.assertTrue(pages)
            self.assertFalse(contours.called)
            self.assertEqual(len(pages[0][1].legends[0].get_texts()),1)
            for _,figure in pages:plt.close(figure)
        with patch.object(velocity,'add_phase_lines') as contours:
            pages=list(plots.velocity_pages([data],pixels=64,phase_lines=True))
            self.assertTrue(contours.called)
            for _,figure in pages:plt.close(figure)

    def test_dmd_rejects_over_budget_before_mapping_and_preserves_poles(self):
        fixture=self.fixture(workbench_fixtures.WorkbenchTests)
        path=fixture.synthetic()
        with patch.object(diagnostics.np,'memmap') as mapping:
            with self.assertRaises(MemoryError):diagnostics.dmd(path,start=0,memory_limit_mb=1)
            mapping.assert_not_called()
        record,_=diagnostics.dmd(path,rank=2,start=0,memory_limit_mb=1024)
        self.assertLess(record['holdout_error']['point_relative_rms'],1e-9)
        self.assertGreater(record['estimated_peak_bytes'],0)

    def test_update_network_errors_are_classified_without_credentials(self):
        failures=[(URLError(socket.gaierror(-2,'dns')),'dns'),(URLError(TimeoutError()),'timeout'),
                  (URLError(ssl.SSLCertVerificationError('certificate')),'tls'),
                  (HTTPError('https://example.org',429,'throttle',{},None),'rate_limit'),
                  (HTTPError('https://example.org',500,'server',{},None),'http'),
                  (URLError('proxy https://user:secret@example.org'),'network')]
        with patch.object(updates,'DATA',self.root),patch.object(updates,'opener') as opener:
            for error,code in failures:
                opener.return_value.open.side_effect=error
                with self.assertRaises(updates.UpdateError) as caught:
                    updates.get_json('https://example.org/feed?private-token=hidden')
                self.assertEqual(caught.exception.code,code)
                record=(self.root/'updates/last_error.json').read_text()
                self.assertNotIn('secret',record);self.assertNotIn('hidden',record)
                self.assertIn('导入更新包',str(caught.exception))

    def test_update_retry_repairs_missing_record_and_rejects_tampered_tree(self):
        fixture=self.fixture(fixtures.UpdateTests)
        archive,manifest=fixture.package('99.0.2')
        with patch.object(updates,'dump',side_effect=OSError('full disk')):
            with self.assertRaises(OSError):updates.stage(archive,manifest)
        self.assertFalse((fixture.p/'updates/staged.json').exists())
        record=updates.stage(archive,manifest)
        self.assertEqual(updates.activate()['version'],'99.0.2')
        before=(fixture.p/'updates/active.json').read_bytes()
        (Path(record['path'])/'desktop.py').write_text('# changed')
        with self.assertRaisesRegex(ValueError,'已变化'):updates.stage(archive,manifest)
        self.assertEqual((fixture.p/'updates/active.json').read_bytes(),before)

    def test_poll_reschedules_and_delivers_result_after_refresh_failure(self):
        events=queue.Queue();delivered=[];scheduled=[]
        events.put((True,'fixture',42,delivered.append))
        def broken():raise ValueError('malformed manifest')
        app=SimpleNamespace(events=events,busy=True,progress=SimpleNamespace(stop=lambda:None,pack_forget=lambda:None),
                            status=SimpleNamespace(set=lambda x:None),history=[],refresh_projects=broken,
                            refresh_reports=lambda:None,guard=lambda fn:fn(),after=lambda *args:scheduled.append(args),poll=lambda:None)
        with self.assertLogs(level='ERROR'):Workbench.poll(app)
        self.assertEqual(delivered,[42]);self.assertEqual(len(scheduled),1);self.assertFalse(app.busy)

    def test_submit_uncertainty_is_persisted_and_reconciles_without_resubmit(self):
        with patch.object(core,'DATA',self.root):
            manifest=core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.3]}))
            folder=core.project(manifest['id']);manifest['status']='validated';core.dump(folder/'manifest.json',manifest)
            with patch.object(core,'execute_task',side_effect=TimeoutError('lost reply')):
                with self.assertRaises(TimeoutError):core.remote(manifest['id'],'submit')
            self.assertEqual(core.read(folder/'manifest.json')['status'],'submission_unknown')
            with patch.object(core,'execute_task') as execute:
                with self.assertRaises(ValueError):core.remote(manifest['id'],'submit')
                execute.assert_not_called()
            receipt=dict(job_id='12345',root=manifest['remote_root'],case_count=1)
            with patch.object(core,'execute_task',return_value=json.dumps(dict(receipt=receipt)).encode()):
                core.remote(manifest['id'],'status')
            self.assertEqual(core.read(folder/'manifest.json')['job_id'],'12345')

    def test_scheduler_recovery_matches_name_and_directory_and_rejects_ambiguity(self):
        manifest=dict(id='a'*12,cases=[{}]);name='CGYRO-'+manifest['id']
        core.dump(self.root/'submit_intent.json',dict(started_at=100000))
        records=f'123_0|{name}|{self.root}\n123_1|{name}|{self.root}\n124|{name}|/other\n'
        with patch.object(agent.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=records,stderr='')) as run:
            receipt=agent.recover_receipt(self.root,manifest,Path('/slurm'))
        self.assertEqual(receipt['job_id'],'123')
        self.assertTrue(all('sbatch' not in c.args[0][0] for c in run.call_args_list))
        (self.root/'receipt.json').unlink()
        with patch.object(agent.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=records+f'125|{name}|{self.root}\n',stderr='')):
            self.assertEqual(agent.recover_receipt(self.root,manifest,Path('/slurm')), {})
        self.assertFalse((self.root/'receipt.json').exists())

    def test_receipt_write_failure_never_calls_sbatch_twice(self):
        root=self.root/('a'*12);root.mkdir()
        (root/'preflight.json').write_text('{}');(root/'preflight_python').write_text(sys.executable)
        manifest=dict(id=root.name,cases=[{}],connection=dict(remote_base=str(self.root)))
        payload=dict(root=str(root),manifest=manifest,action='submit')
        with patch.object(agent.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='123\n',stderr='')) as sbatch:
            with patch.object(agent,'saved',side_effect=OSError('interrupted receipt write')):
                with self.assertRaises(OSError):agent.main(payload)
            with self.assertRaisesRegex(RuntimeError,'uncertain'):agent.main(payload)
            self.assertEqual(sbatch.call_count,1)
        self.assertTrue((root/'submit_intent.json').exists())

    def test_download_total_is_checked_before_streaming(self):
        run=self.root/'runs/123/case_0000';run.mkdir(parents=True)
        (run/'out.cgyro.freq').write_bytes(b'123456')
        manifest=dict(cases=[dict(id='case_0000')])
        with self.assertRaisesRegex(ValueError,'batch limit'):
            agent.download_plan(self.root,manifest,'123',False,limit=5)

    def test_failed_download_leaves_no_partial_directory(self):
        archive=self.root/'results.zip';downloads=self.root/'downloads';downloads.mkdir()
        with zipfile.ZipFile(archive,'w') as bundle:bundle.writestr('case_0000/file',b'payload')
        with patch.object(result_transfer.shutil,'copyfileobj',side_effect=OSError('disk write failed')):
            with self.assertRaises(OSError):result_transfer.extract_results(archive,downloads)
        self.assertEqual(list(downloads.iterdir()),[])

    def test_unknown_submission_controls_allow_status_but_no_resource_changes(self):
        class Button:
            def state(self,values):self.disabled='disabled' in values
        table=SimpleNamespace(get_children=lambda:[],delete=lambda *a:None,insert=lambda *a,**kw:None)
        var=lambda:SimpleNamespace(set=lambda _:None)
        manifest=dict(id='a'*12,name='fixture',status='submission_unknown',
                      resources=dict(partition='p',threads=8,memory_gb=24,hours=24,parallel=40),
                      cases=[dict(id='case_0000',config=dict(KY=.3,N_ENERGY=8,N_XI=16))])
        app=SimpleNamespace(case_table=table,job_buttons={k:Button() for k in ('preflight','submit','status','download')},
                            job_resource_button=Button(),jobs=SimpleNamespace(selection=lambda:[manifest['id']]),
                            job_id=lambda:manifest['id'],job_heading=var(),job_resources=var(),job_notice=var(),job_feedback={},busy=False)
        with patch('job_ui.read',return_value=manifest),patch('job_ui.project',return_value=self.root):JobUI.show_project(app)
        self.assertFalse(app.job_buttons['status'].disabled)
        self.assertTrue(all(app.job_buttons[k].disabled for k in ('submit','preflight','download')))
        self.assertTrue(app.job_resource_button.disabled)

    def test_corrupt_project_does_not_hide_valid_project(self):
        class Tree:
            def __init__(self):self.rows={}
            def selection(self):return []
            def delete(self,*ids):
                for key in ids:self.rows.pop(key,None)
            def get_children(self):return list(self.rows)
            def insert(self,*args,iid,values):self.rows[iid]=values
            def selection_set(self,ids):pass
            def configure(self,**kwargs):pass
        with patch.object(core,'DATA',self.root),patch('job_ui.DATA',self.root):
            manifest=core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.3]}))
            damaged=self.root/'projects'/('f'*12);damaged.mkdir();(damaged/'manifest.json').write_text('{broken')
            app=SimpleNamespace(jobs=Tree(),show_project=lambda:None,history=[],job_notice=SimpleNamespace(set=lambda _:None))
            JobUI.refresh_projects(app)
        self.assertIn(manifest['id'],app.jobs.rows)
        self.assertEqual(len(app.history),1)

    def test_strided_h_download_is_exact_with_bounded_reads(self):
        fixture=self.fixture(fixtures.HReaderTests)
        (fixture.p/'out.cgyro.info').write_text('EXIT: (CGYRO) Linear converged')
        entries=agent.diagnostic_entries(fixture.p,'case_0000/')
        archive=self.root/'results.zip'
        with zipfile.ZipFile(archive,'w') as bundle:
            with patch.object(agent,'CHUNK',64):
                for entry in entries:agent.write_entry(bundle,entry)
        with zipfile.ZipFile(archive) as bundle:
            self.assertEqual(bundle.read('case_0000/hb_midplane_final.c8'),fixture.h[-1,:,:,:,:,2].tobytes())
            self.assertEqual(bundle.read('case_0000/bin.cgyro.phib.final'),fixture.phi[-1].tobytes())

    def test_transfer_streams_to_file_and_cleans_up_failed_transfer(self):
        output=self.root/'data.zip'
        transport.execute(dict(mode='local'),'import sys; sys.stdout.buffer.write(b"a"*2000000)',output_path=output)
        self.assertEqual(output.stat().st_size,2000000)
        with self.assertRaises(RuntimeError):
            transport.execute(dict(mode='local'),'import sys; print("partial"); sys.exit(1)',output_path=output)
        self.assertFalse(output.exists())

    def test_legacy_streaming_checks_host_before_transfer(self):
        adapter=self.root/'analysis/jet96482_fast_fuel_nonlinear_20261119/remote_task.py'
        adapter.parent.mkdir(parents=True);adapter.write_text('# mock adapter')
        events=[]
        legacy=SimpleNamespace(SSH_SHENMA=['ssh','fixture'],
                               execute=lambda *a,**kw:events.append('verified'))
        def transfer(*args,**kwargs):
            self.assertEqual(events,['verified'])
            self.assertEqual(kwargs['command_args'],['ssh','fixture','python3 -B -'])
            return kwargs['output_path']
        output=self.root/'download.zip'
        with patch.object(core,'REPO',self.root),patch.object(core,'module',return_value=legacy), \
                patch.object(core,'transport_execute',side_effect=transfer) as send:
            self.assertEqual(core.execute_task(dict(mode='shenma'),'pass',output_path=output),output)
            send.assert_called_once()
            with patch.object(legacy,'execute',side_effect=RuntimeError('host key mismatch')):
                with self.assertRaisesRegex(RuntimeError,'host key mismatch'):
                    core.execute_task(dict(mode='shenma'),'pass',output_path=output)
            self.assertEqual(send.call_count,1)

    def test_extract_limits_paths_and_partial_cleanup(self):
        archive=self.root/'results.zip';downloads=self.root/'downloads';downloads.mkdir()
        with zipfile.ZipFile(archive,'w') as bundle:bundle.writestr('case_0000/file',b'123456')
        with patch.object(result_transfer,'MAX_EXPANDED',5):
            with self.assertRaises(ValueError):result_transfer.extract_results(archive,downloads)
        self.assertEqual(list(downloads.iterdir()),[])
        with patch.object(result_transfer.shutil,'disk_usage',return_value=SimpleNamespace(free=0)):
            with self.assertRaises(OSError):result_transfer.extract_results(archive,downloads)
        with zipfile.ZipFile(archive,'w') as bundle:bundle.writestr('../outside',b'x')
        with self.assertRaises(ValueError):result_transfer.extract_results(archive,downloads)
        self.assertFalse((self.root/'outside').exists())


if __name__=='__main__':unittest.main()
