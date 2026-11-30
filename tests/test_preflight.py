import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core
import remote_agent as agent


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    @unittest.skipUnless(os.name=='posix' and shutil.which('bash'),'Linux shell test')
    def test_environment_can_remove_python_from_path(self):
        script=self.root/'environment.sh'
        script.write_text('export PATH=/nonexistent\nexport GACODE_ROOT=/example/gacode\n')
        env,python=agent.load_environment(str(script))
        self.assertEqual(python,str(Path(sys.executable).absolute()))
        self.assertEqual(env['GACODE_ROOT'],'/example/gacode')
        self.assertEqual(env['PATH'].split(':')[0],str(Path(python).parent))

    @unittest.skipUnless(os.name=='posix' and shutil.which('bash'),'Linux shell test')
    def test_environment_error_keeps_stderr_and_stops(self):
        script=self.root/'broken.sh'
        script.write_text('echo required-module-missing >&2\nreturn 17\n')
        with self.assertRaisesRegex(RuntimeError,r'(?s)exit 17.*required-module-missing'):
            agent.load_environment(str(script))

    @unittest.skipUnless(os.name=='posix' and shutil.which('bash'),'Linux shell test')
    def test_batch_runner_uses_validated_interpreter_after_path_reset(self):
        environment=self.root/'environment.sh'
        environment.write_text('export PATH=/nonexistent\n')
        (self.root/'preflight_python').write_text(sys.executable+'\n')
        (self.root/'runner.py').write_text('import os,sys,json; print(json.dumps([sys.executable,os.environ["OMP_NUM_THREADS"]]))')
        manifest=dict(id='a'*12,cases=[{}],environment=str(environment),
                      resources=dict(partition='test',parallel=1,threads=8,memory_gb=80,hours=24))
        script=self.root/'submit.sbatch';script.write_text(core.sbatch(manifest))
        env=dict(os.environ,SLURM_SUBMIT_DIR=str(self.root),SLURM_CPUS_PER_TASK='8')
        result=subprocess.run(['bash','-c','module() { :; }; source "$1"','bash',str(script)],
                              env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout),[sys.executable,'8'])

    def test_repair_only_known_unsubmitted_script(self):
        script=self.root/'submit.sbatch';script.write_bytes(b'old')
        digest=agent.sha(script)
        payload=dict(files={'submit.sbatch':base64.b64encode(b'new').decode()},replace_scripts={'submit.sbatch':[digest]})
        (self.root/'submit_intent.json').write_text('{}')
        with self.assertRaisesRegex(AssertionError,'submitted'):agent.install_preflight_files(self.root,payload)
        self.assertEqual(script.read_bytes(),b'old')
        (self.root/'submit_intent.json').unlink()
        agent.install_preflight_files(self.root,payload)
        agent.install_preflight_files(self.root,payload)  # safe after a lost response
        self.assertEqual(script.read_bytes(),b'new')
        self.assertEqual((self.root/'script-backups'/('submit-'+digest+'.sbatch')).read_bytes(),b'old')

    def test_repair_rejects_inputs_and_unexpected_script(self):
        for name in ['input.cgyro','submit.sbatch']:
            f=self.root/name;f.write_bytes(b'old')
            payload=dict(files={name:base64.b64encode(b'new').decode()},replace_scripts={name:['unexpected']})
            with self.assertRaisesRegex(AssertionError,'Remote file differs'):agent.install_preflight_files(self.root,payload)
            self.assertEqual(f.read_bytes(),b'old')

    def test_preflight_migrates_pending_script_and_retries(self):
        with patch.object(core,'DATA',self.root):
            m=core.plan(dict(input=core.BASELINE.read_text(),axes={'KY':[.3]}))
            folder=core.project(m['id']);script=folder/'submit.sbatch'
            script.write_bytes(b'legacy-script');digest=core.sha(script)
            with patch.object(core,'execute_task',side_effect=RuntimeError('network interrupted')):
                with self.assertRaises(RuntimeError):core.remote(m['id'],'preflight')
            self.assertIn('preflight_python',script.read_text())
            self.assertIn('network interrupted',(folder/'preflight_error.json').read_text())
            with patch.object(core,'execute_task',return_value=b'{"passed":true}') as execute:
                core.remote(m['id'],'preflight')
                self.assertIn(digest,execute.call_args.args[1])
            self.assertEqual(core.read(folder/'manifest.json')['status'],'validated')
            self.assertIn('"$CGYRO_PYTHON" -B',script.read_text())


if __name__=='__main__':unittest.main()
