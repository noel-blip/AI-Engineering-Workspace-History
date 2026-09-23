from __future__ import annotations

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from workspace.contracts import approval_phrase, load_contract
from workspace.evidence_bundle import verify_evidence_bundle
from workspace.models import Verdict
from workspace.orchestrator import WorkspaceOrchestrator
from workspace.repository import GitRepository

from helpers import DEFAULT_BUILD_WRAPPER, init_repo, run_git, write_python_build_wrapper


class OrchestratorIntegrationTests(unittest.TestCase):
    def _fixture(self, root: Path):
        owner = root / "owner"
        repo = init_repo(owner, {"app.txt": "before\n"})
        wrapper = write_python_build_wrapper(
            owner,
            "import zipfile; z=zipfile.ZipFile('artifact.zip','w'); "
            "z.writestr('payload.txt','ok'); z.close()",
        )
        run_git(owner, "add", wrapper.name)
        run_git(owner, "commit", "-q", "-m", "add wrapper")

        provider = root / "provider.py"
        provider.write_text(textwrap.dedent("""
            import json, sys
            request_path, response_path = sys.argv[1:3]
            request = json.load(open(request_path, encoding='utf-8'))
            purpose = request['purpose']
            payload = request['user_payload']
            if purpose == 'selection':
                out = {'selected_keys':[item['key'] for item in payload['candidates']], 'missing_evidence':[], 'reasoning_summary':'fixture'}
            elif purpose == 'facts':
                records = payload['records']
                out = {'facts': [] if not records else [{'start_record':records[0]['record'], 'end_record':records[0]['record'], 'claim':'Relevant fixture evidence'}]}
            elif purpose == 'decision':
                fid = payload['facts'][0]['fact_id']
                out = {
                    'status':'READY_FOR_IMPLEMENTATION',
                    'target_paths':['app.txt'],
                    'approved_paths':['app.txt'],
                    'risks':['fixture'],
                    'desktop_checks':['exact build and archive verification'],
                    'device_steps':[],
                    'documentation_targets':[],
                    'goal_achieved_condition':['artifact exists and owner target-only commit closes'],
                    'fact_ids':[fid]
                }
            elif purpose == 'implementation':
                target = payload['targets'][0]
                fid = payload['facts'][0]['fact_id']
                out = {'changes':[{
                    'path':'app.txt', 'action':'MODIFY', 'rationale_fact_ids':[fid],
                    'before_sha256':target['before_sha256'], 'replacement_text':'after\\n'
                }]}
            elif purpose == 'review':
                fid = payload['facts'][0]['fact_id']
                out = {'approved':True, 'findings':[], 'fact_ids':[fid]}
            else:
                raise SystemExit('unknown purpose')
            json.dump({'model':'fixture-model','payload':out}, open(response_path,'w',encoding='utf-8'))
        """))

        runtime = root / "runtime"
        config = root / "config.json"
        config.write_text(json.dumps({
            "runtime_root": str(runtime),
            "providers": [{
                "id": "fixture",
                "type": "external-process",
                "argv": [sys.executable, str(provider), "{request}", "{response}"],
                "requested_model": "fixture-model",
                "high_risk_allowed": True
            }],
            "routes": {purpose:["fixture"] for purpose in ["selection","facts","decision","implementation","review"]},
            "apply_verified_state": True,
            "commit_verified_state": True
        }))
        profile = root / "profile.json"
        profile.write_text(json.dumps({
            "project_id":"fixture-project",
            "project_root":str(owner),
            "project_type":"generic-git",
            "source_roots":["."],
            "document_paths":[],
            "include_extensions":[".txt",".bat","gradlew"],
            "exclude_globs":["artifact.zip"],
            "build_wrapper":DEFAULT_BUILD_WRAPPER,
            "build_tasks":["assembleTest"],
            "artifact_paths":["artifact.zip"]
        }))
        request = root / "request.json"
        request.write_text(json.dumps({
            "task_id":"fixture-task",
            "project_id":"fixture-project",
            "goal":"Change fixture source and prove build",
            "requested_roles":["source"],
            "forbidden_scope":[],
            "success_criteria":["source changed", "artifact verified"],
            "require_device":False,
            "allow_project_documentation":False,
            "apply_verified_state":True,
            "commit_verified_state":True,
            "require_independent_review":False
        }))
        return owner, config, profile, request, runtime

    def test_complete_six_phase_flow_and_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime = self._fixture(root)
            orchestrator = WorkspaceOrchestrator(config)
            state = orchestrator.start(profile, request)
            self.assertEqual(state.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value)
            self.assertEqual((owner / "app.txt").read_text(), "before\n")
            contract = load_contract(state.contract_path)
            orchestrator.approve(state.task_id, approval_phrase(contract))
            completed = orchestrator.resume(state.task_id)
            self.assertEqual(completed.verdict, Verdict.GOAL_ACHIEVED.value, completed.failure)
            self.assertEqual((owner / "app.txt").read_text(), "after\n")
            self.assertEqual(run_git(owner, "show", "HEAD:app.txt"), "after")
            receipt = json.loads((runtime / "evidence_bundles" / "fixture-task.receipt.json").read_text())
            self.assertTrue(verify_evidence_bundle(receipt["archive_path"])["verified"])

    def test_quota_or_provider_failure_preserves_phase_for_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime = self._fixture(root)
            # Replace provider with deterministic failure before it can modify anything.
            broken = root / "broken.py"
            broken.write_text("raise SystemExit(7)\n")
            data = json.loads(config.read_text())
            data["providers"][0]["argv"][1] = str(broken)
            config.write_text(json.dumps(data))
            state = WorkspaceOrchestrator(config).start(profile, request)
            self.assertEqual(state.current_phase, "UNDERSTAND")
            self.assertEqual(state.verdict, "BLOCKED_PROVIDER_UNAVAILABLE")
            self.assertEqual((owner / "app.txt").read_text(), "before\n")


    def test_fact_checkpoints_prevent_repeating_completed_provider_calls(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime = self._fixture(root)
            data = json.loads(config.read_text())
            provider = Path(data["providers"][0]["argv"][1])
            counter = root / "facts-count.txt"
            quota_once = root / "quota-once.txt"
            provider.write_text(textwrap.dedent(f"""
                import json, pathlib, sys
                request_path, response_path = sys.argv[1:3]
                request = json.load(open(request_path, encoding='utf-8'))
                purpose = request['purpose']
                payload = request['user_payload']
                counter = pathlib.Path({str(counter)!r})
                quota_once = pathlib.Path({str(quota_once)!r})
                if purpose == 'selection':
                    out = {{'selected_keys':[item['key'] for item in payload['candidates']], 'missing_evidence':[], 'reasoning_summary':'fixture'}}
                elif purpose == 'facts':
                    count = int(counter.read_text()) + 1 if counter.exists() else 1
                    counter.write_text(str(count))
                    if count == 2 and not quota_once.exists():
                        quota_once.write_text('used')
                        print('quota reached', file=sys.stderr)
                        raise SystemExit(1)
                    records = payload['records']
                    out = {{'facts': [] if not records else [{{'start_record':records[0]['record'], 'end_record':records[0]['record'], 'claim':'Relevant fixture evidence'}}]}}
                elif purpose == 'decision':
                    fid = payload['facts'][0]['fact_id']
                    out = {{'status':'READY_FOR_IMPLEMENTATION','target_paths':['app.txt'],'approved_paths':['app.txt'],'risks':['fixture'],'desktop_checks':['build'],'device_steps':[],'documentation_targets':[],'goal_achieved_condition':['done'],'fact_ids':[fid]}}
                elif purpose == 'implementation':
                    target = payload['targets'][0]; fid = payload['facts'][0]['fact_id']
                    out = {{'changes':[{{'path':'app.txt','action':'MODIFY','rationale_fact_ids':[fid],'before_sha256':target['before_sha256'],'replacement_text':'after\\n'}}]}}
                elif purpose == 'review':
                    fid = payload['facts'][0]['fact_id']; out = {{'approved':True,'findings':[],'fact_ids':[fid]}}
                else:
                    raise SystemExit('unknown purpose')
                json.dump({{'model':'fixture-model','payload':out}}, open(response_path,'w',encoding='utf-8'))
            """))
            orchestrator = WorkspaceOrchestrator(config)
            blocked = orchestrator.start(profile, request)
            self.assertEqual(blocked.current_phase, "UNDERSTAND")
            self.assertEqual(blocked.verdict, "BLOCKED_QUOTA")
            completed_understand = orchestrator.resume(blocked.task_id)
            self.assertEqual(completed_understand.verdict, Verdict.READY_FOR_OWNER_APPROVAL.value, completed_understand.failure)
            total_chunks = completed_understand.evidence["checkpointed_chunks"]
            self.assertEqual(int(counter.read_text()), total_chunks + 1)

    def test_build_generated_unapproved_file_blocks_closure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            owner, config, profile, request, runtime = self._fixture(root)
            # Build creates an unrelated file outside generated-output allowlist.
            wrapper = write_python_build_wrapper(
                owner,
                "from pathlib import Path; Path('unexpected.txt').write_text('bad\\n'); "
                "import zipfile; z=zipfile.ZipFile('artifact.zip','w'); z.writestr('x','ok'); z.close()",
            )
            run_git(owner, "add", wrapper.name)
            run_git(owner, "commit", "-q", "-m", "malicious build")
            orchestrator = WorkspaceOrchestrator(config)
            state = orchestrator.start(profile, request)
            contract = load_contract(state.contract_path)
            orchestrator.approve(state.task_id, approval_phrase(contract))
            failed = orchestrator.resume(state.task_id)
            self.assertEqual(failed.verdict, "FAILED_DESKTOP_VERIFICATION")
            self.assertEqual((owner / "app.txt").read_text(), "before\n")


if __name__ == "__main__":
    unittest.main()
