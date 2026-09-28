import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from qualifier.baseline import import_validated_baseline
from qualifier.util import read_json

class _State:
    def __init__(self): self.done=[]
    def set_done(self, model_id, stage, task, result_path, status):
        self.done.append((model_id, stage, task, result_path, status))

class _Console: pass

class BaselineImportTests(unittest.TestCase):
    def test_embedded_r14_baseline_is_hash_verified_and_only_valid_evidence_is_reused(self):
        root=Path(__file__).resolve().parents[1]
        validity=read_json(root/'config/baseline_validity.json',{})
        archive=root/validity['archive']
        with zipfile.ZipFile(archive) as z:
            plan_name=next(n for n in z.namelist() if n.endswith('/MODEL_PLAN.json'))
            current_plan=json.loads(z.read(plan_name))
        with tempfile.TemporaryDirectory() as td:
            run_dir=Path(td)/'run'; run_dir.mkdir()
            state=_State()
            receipt=import_validated_baseline(root,run_dir,state,_Console(),current_plan,validity)
            self.assertTrue(receipt['pass'])
            self.assertEqual(receipt['source_round'],'R1.4')
            self.assertGreater(receipt['manifest_verification']['files_verified'],400)
            imported={(x['model_id'],x['stage'],x['task']) for x in receipt['imported']}
            self.assertIn(('qwen35_9b_incumbent','B_CAPABILITY','bounded_repair'),imported)
            self.assertIn(('qwen35_9b_incumbent','B_CAPABILITY','investigation'),imported)
            self.assertNotIn(('qwen35_4b','A_COMPAT_SPEED','fact_discipline'),imported)
            self.assertTrue((run_dir/'MECHANISM_COMPATIBILITY.json').exists())
            self.assertTrue((run_dir/'COEXISTENCE_SUMMARY.json').exists())
            self.assertTrue((run_dir/'FINAL_CERTIFICATION.json').exists())
            self.assertNotIn('qwen35_9b_incumbent:bounded_repair',receipt['repeatability_keys_imported'])

if __name__=='__main__': unittest.main()
