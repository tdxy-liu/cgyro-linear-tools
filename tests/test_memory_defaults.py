import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core
import remote_agent


class MemoryTests(unittest.TestCase):
    def test_new_plans_use_server_default_and_manual_override_is_explicit(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(core,'DATA',Path(folder)):
            spec=dict(input=core.BASELINE.read_text(encoding='utf-8'),axes={'KY':[.3]})
            default=core.plan(spec)
            self.assertIsNone(default['resources']['memory_gb'])
            script=core.sbatch(default)
            self.assertNotIn('#SBATCH --mem',script)
            self.assertIn('--cpus-per-task='+str(default['resources']['threads']),script)
            manual=core.plan(dict(spec,resources=dict(threads=8,memory_gb=28)))
            self.assertIn('#SBATCH --mem=28G',core.sbatch(manual))
            self.assertIn('--cpus-per-task=8',core.sbatch(manual))
            self.assertEqual(default['cases'][0]['config'],manual['cases'][0]['config'])

    def test_legacy_preferences_migrate_but_existing_projects_do_not(self):
        import hashlib,json
        with tempfile.TemporaryDirectory() as folder,patch.object(core,'DATA',Path(folder)):
            key=hashlib.sha256(json.dumps(core.resource_profile(),sort_keys=True).encode()).hexdigest()
            saved=dict(core.resource_defaults(),memory_gb=80)
            core.dump(core.DATA/'resource_preferences.json',{key:saved})
            self.assertIsNone(core.load_resource_preferences()['memory_gb'])
            core.save_resource_preferences(dict(saved,memory_gb=28))
            self.assertEqual(core.load_resource_preferences()['memory_gb'],28)
            core.save_resource_preferences(dict(saved,memory_gb=None))
            self.assertIsNone(core.load_resource_preferences()['memory_gb'])

    def test_default_value_does_not_allow_zero_or_invalid_manual_memory(self):
        values=core.resource_defaults()
        self.assertIsNone(core.validate_resources(dict(values,memory_gb='default'))['memory_gb'])
        for value in ('',0,-1,'nan','1.5'):
            with self.assertRaises(ValueError):core.validate_resources(dict(values,memory_gb=value))

    def test_parent_sbatch_memory_does_not_override_selected_policy(self):
        inherited=dict(SBATCH_MEM_PER_CPU='999999',SBATCH_MEM_PER_NODE='999999',SBATCH_MEM_PER_GPU='999999',KEEP='yes')
        with patch.dict(os.environ,inherited):
            env=remote_agent.submission_environment()
            self.assertTrue(all(k not in env for k in inherited if k.startswith('SBATCH_MEM')))
            self.assertEqual(env['KEEP'],'yes')
            self.assertEqual(os.environ['SBATCH_MEM_PER_CPU'],'999999')


if __name__=='__main__':unittest.main()
