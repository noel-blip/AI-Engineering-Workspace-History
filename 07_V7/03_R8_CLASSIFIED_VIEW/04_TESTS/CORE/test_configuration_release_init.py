from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from workspace.configuration import build_provider_router, load_project_profile, load_task_request
from workspace.errors import ContractError, EvidenceError
from workspace.io_utils import canonical_json_bytes, sha256_bytes, sha256_file
from workspace.project_init import initialize_from_template
from workspace.orchestrator import WorkspaceOrchestrator
from workspace.release_verify import verify_release

from helpers import DEFAULT_BUILD_WRAPPER, init_repo, run_git


class ConfigurationTests(unittest.TestCase):
    @staticmethod
    def _valid_config(runtime_root="runtime"):
        return {
            "runtime_root": runtime_root,
            "apply_verified_state": False,
            "commit_verified_state": False,
            "providers": [
                {
                    "id": "analysis-review",
                    "type": "ollama",
                    "base_url": "http://127.0.0.1:11434",
                    "models": {
                        "selection": "analysis-model",
                        "facts": "analysis-model",
                        "decision": "analysis-model",
                        "review": "analysis-model",
                    },
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
                {
                    "id": "implementation",
                    "type": "ollama",
                    "base_url": "http://127.0.0.1:11434",
                    "models": {"implementation": "implementation-model"},
                    "high_risk_allowed": True,
                    "allow_sensitive_payload": True,
                },
            ],
            "routes": {
                "selection": ["analysis-review"],
                "facts": ["analysis-review"],
                "decision": ["analysis-review"],
                "implementation": ["implementation"],
                "review": ["analysis-review"],
            },
        }

    def test_non_ollama_provider_is_rejected(self):
        config = self._valid_config()
        config["providers"][0]["type"] = "remote-gateway"
        with self.assertRaises(ContractError):
            build_provider_router(config)

    def test_unknown_local_provider_key_is_rejected(self):
        config = self._valid_config()
        config["providers"][0]["api_key"] = "not-allowed"
        with self.assertRaises(ContractError):
            build_provider_router(config)

    def test_first_byte_timeout_is_configurable_independently(self):
        config = self._valid_config()
        config["providers"][0]["idle_timeout_seconds"] = 100
        config["providers"][0]["first_byte_timeout_seconds"] = 900
        router = build_provider_router(config)
        provider = router.providers["analysis-review"]
        self.assertEqual(provider.idle_timeout_seconds, 100.0)
        self.assertEqual(provider.first_byte_timeout_seconds, 900.0)

    def test_unknown_profile_key_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "profile.json"
            path.write_text(json.dumps({
                "project_id":"p", "project_root":temp, "project_type":"generic-git", "source_roots":[], "document_paths":[],
                "include_extensions":[], "exclude_globs":[], "unknown":True
            }))
            with self.assertRaises(ContractError):
                load_project_profile(path)

    def test_unknown_request_key_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "request.json"
            path.write_text(json.dumps({
                "task_id":"t", "project_id":"p", "goal":"g", "requested_roles":[], "forbidden_scope":[], "success_criteria":[], "unknown":True
            }))
            with self.assertRaises(ContractError):
                load_task_request(path)

    def test_invalid_task_baseline_hash_guard_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "request.json"
            path.write_text(json.dumps({
                "task_id":"t", "project_id":"p", "goal":"g",
                "requested_roles":[], "forbidden_scope":[], "success_criteria":["done"],
                "required_status_sha256":"not-a-hash",
            }))
            with self.assertRaises(ContractError):
                load_task_request(path)


    def test_unknown_requested_evidence_role_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "request.json"
            path.write_text(json.dumps({
                "task_id":"t", "project_id":"p", "goal":"g",
                "requested_roles":["audio"], "forbidden_scope":[], "success_criteria":["done"],
            }))
            with self.assertRaises(ContractError):
                load_task_request(path)

    def test_shipped_echo_baseline_request_uses_only_supported_roles(self):
        release_root = Path(__file__).resolve().parents[1]
        request = load_task_request(release_root / "examples/requests/echo-baseline-reconciliation.json")
        self.assertEqual(request.requested_roles, ["scanner", "source", "ui", "build", "documentation"])

    def test_unknown_provider_route_is_rejected(self):
        config = self._valid_config()
        config["routes"]["facts"] = ["missing"]
        with self.assertRaises(ContractError):
            build_provider_router(config)

    def test_all_five_local_routes_are_required(self):
        config = self._valid_config()
        del config["routes"]["review"]
        with self.assertRaises(ContractError):
            build_provider_router(config)

    def test_implementation_and_review_models_must_differ(self):
        config = self._valid_config()
        config["providers"][1]["models"]["implementation"] = "analysis-model"
        with self.assertRaises(ContractError):
            build_provider_router(config)

    def test_high_risk_route_requires_explicit_local_approval(self):
        config = self._valid_config()
        config["providers"][1]["high_risk_allowed"] = False
        with self.assertRaises(ContractError):
            build_provider_router(config)

    def test_workspace_policy_can_forbid_owner_closure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "config.json"
            config.write_text(json.dumps(self._valid_config()))
            request = load_task_request(self._request_file(root, apply=True, commit=True))
            with self.assertRaises(ContractError):
                WorkspaceOrchestrator(config)._enforce_request_policy(request)

    @staticmethod
    def _request_file(root: Path, *, apply: bool, commit: bool) -> Path:
        path = root / "request-policy.json"
        path.write_text(json.dumps({
            "task_id":"t", "project_id":"p", "goal":"g",
            "requested_roles":["source"], "forbidden_scope":[], "success_criteria":["done"],
            "apply_verified_state":apply, "commit_verified_state":commit
        }))
        return path

    def test_apply_without_commit_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "request.json"
            path.write_text(json.dumps({
                "task_id":"t", "project_id":"p", "goal":"g",
                "requested_roles":["source"], "success_criteria":["done"],
                "apply_verified_state":True, "commit_verified_state":False
            }))
            with self.assertRaises(ContractError):
                load_task_request(path)

    def test_relative_runtime_root_resolves_against_config_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root / "config.json"
            config.write_text(json.dumps(self._valid_config(runtime_root="runtime")))
            orchestrator = WorkspaceOrchestrator(config)
            self.assertEqual(orchestrator.runtime_root, (root / "runtime").resolve())


class ProjectInitializationTests(unittest.TestCase):
    def _template(self, root: Path) -> Path:
        template = root / "template"
        init_repo(template, {
            DEFAULT_BUILD_WRAPPER: "@echo off\r\nexit /b 0\r\n" if os.name == "nt" else "#!/bin/sh\nexit 0\n",
            "settings.gradle.kts": "pluginManagement {}\n",
            "app/build.gradle.kts": "plugins {}\n",
            "app/src/main/AndroidManifest.xml": "<manifest package=\"fixture\"/>\n",
            "app/src/main/kotlin/Main.kt": "class Main\n",
        })
        wrapper = template / DEFAULT_BUILD_WRAPPER
        if os.name != "nt":
            wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
            run_git(template, "add", DEFAULT_BUILD_WRAPPER)
            if run_git(template, "diff", "--cached", "--name-only"):
                run_git(template, "commit", "-q", "-m", "mode")
        return template

    def test_initialize_from_real_template(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            template = self._template(root)
            destination = root / "new-app"
            result = initialize_from_template(template, destination, project_id="new-app")
            self.assertTrue((destination / DEFAULT_BUILD_WRAPPER).is_file())
            self.assertTrue((destination / ".git").is_dir())
            self.assertEqual(run_git(destination, "status", "--short"), "")
            self.assertEqual(run_git(destination, "rev-parse", "HEAD"), result["final_head"])
            self.assertFalse(result["build_verified"])

    def test_missing_wrapper_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            template = root / "template"
            (template / "app/src/main").mkdir(parents=True)
            (template / "settings.gradle.kts").write_text("")
            (template / "app/src/main/AndroidManifest.xml").write_text("<manifest/>")
            with self.assertRaises(ContractError):
                initialize_from_template(template, root / "dest", project_id="p")

    def test_nonempty_destination_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            template = self._template(root)
            destination = root / "dest"
            destination.mkdir()
            (destination / "owner.txt").write_text("do not touch")
            with self.assertRaises(ContractError):
                initialize_from_template(template, destination, project_id="p")
            self.assertEqual((destination / "owner.txt").read_text(), "do not touch")


class ReleaseVerifierTests(unittest.TestCase):
    def _seal(self, root: Path):
        (root / "a.txt").write_text("a")
        files = [{"path":"a.txt", "size_bytes":1, "sha256":sha256_file(root / "a.txt")}]
        manifest = {"schema":"workspace-v7-release-manifest-1", "release_id":"test", "files":files}
        manifest["manifest_sha256"] = sha256_bytes(canonical_json_bytes(manifest))
        (root / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest))

    def test_release_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._seal(root)
            self.assertTrue(verify_release(root)["verified"])


    def test_acceptance_logs_are_runtime_outputs_not_release_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._seal(root)
            (root / "acceptance-logs").mkdir()
            (root / "acceptance-logs" / "run.log").write_text("pass")
            self.assertTrue(verify_release(root)["verified"])

    def test_offline_launcher_always_displays_its_log(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_OFFLINE_ACCEPTANCE.cmd").read_text(encoding="utf-8")
        self.assertIn('type "%LOG%"', launcher)
        self.assertNotIn("if errorlevel 1 exit /b 1", launcher.casefold())
        self.assertIn("OFFLINE ACCEPTANCE: FAIL - self-test", launcher)

    def test_windows_installer_is_ascii_compatible(self):
        release_root = Path(__file__).resolve().parents[1]
        installer = (release_root / "installer" / "INSTALL_WORKSPACE_V7.ps1").read_bytes()
        self.assertTrue(installer.isascii())
        self.assertIn(b"INSTALLATION_ACCEPTANCE: PASS", installer)
        self.assertIn(b"INSTALLATION_ACCEPTANCE: FAIL", installer)


    def test_windows_installer_preserves_existing_runtime_by_exact_tree_fingerprint(self):
        release_root = Path(__file__).resolve().parents[1]
        installer = (release_root / "installer" / "INSTALL_WORKSPACE_V7.ps1").read_text(encoding="ascii")
        self.assertIn("Get-TreeFingerprint", installer)
        self.assertIn('Join-Path $InstallRoot "runtime"', installer)
        self.assertIn('Join-Path $Backup "runtime"', installer)
        self.assertIn("Runtime preservation fingerprint mismatch", installer)
        self.assertIn("RUNTIME_PRESERVATION: PASS", installer)
        self.assertLess(installer.index("$RuntimeFingerprintBefore"), installer.index("Move-Item -LiteralPath $InstallRoot"))
        self.assertLess(installer.index("Move-Item -LiteralPath $Stage"), installer.index("RUNTIME_PRESERVATION: PASS"))

    def test_single_session_launcher_gates_install_before_baseline_resume(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_OWNER_ACCEPTANCE_INSTALL_AND_RESUME_BASELINE.cmd").read_text(encoding="ascii")
        session = (release_root / "workspace" / "construction_site.py").read_text(encoding="utf-8")
        self.assertIn("workspace.construction_site", launcher)
        self.assertIn("RUN_OFFLINE_ACCEPTANCE.cmd", session)
        self.assertIn("RUN_LOCAL_MODEL_ACCEPTANCE.cmd", session)
        self.assertIn("INSTALL_WORKSPACE_V7.ps1", session)
        self.assertIn("RUN_ECHO_PREFLIGHT.cmd", session)
        self.assertIn("prepare-required-target-plan", session)
        self.assertIn("RUN_ECHO_BASELINE_RECONCILIATION.cmd", session)
        self.assertLess(session.index("RUN_OFFLINE_ACCEPTANCE.cmd"), session.index("RUN_LOCAL_MODEL_ACCEPTANCE.cmd"))
        self.assertLess(session.index("RUN_LOCAL_MODEL_ACCEPTANCE.cmd"), session.index("INSTALL_WORKSPACE_V7.ps1"))
        self.assertLess(session.index("INSTALL_WORKSPACE_V7.ps1"), session.index("RUN_ECHO_PREFLIGHT.cmd"))
        self.assertLess(session.index("prepare-required-target-plan"), session.index("RUN_ECHO_BASELINE_RECONCILIATION.cmd"))
        self.assertIn("pause", launcher.casefold())

    def test_baseline_orchestrator_reports_fact_progress(self):
        release_root = Path(__file__).resolve().parents[1]
        orchestrator = (release_root / "workspace" / "orchestrator.py").read_text(encoding="utf-8")
        self.assertIn("[UNDERSTAND] model facts started:", orchestrator)
        self.assertIn("[UNDERSTAND] checkpoint saved:", orchestrator)
        self.assertIn("[UNDERSTAND] reused checkpoint:", orchestrator)
        self.assertIn("flush=True", orchestrator)


    def test_baseline_launcher_enables_truthful_live_workbench(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_ECHO_BASELINE_RECONCILIATION.cmd").read_text(encoding="ascii")
        self.assertIn('set "WORKSPACE_LIVE_VIEW=1"', launcher)
        self.assertIn('set "WORKSPACE_LIVE_STYLE=construction"', launcher)
        self.assertIn("WORKSPACE_LIVE_LOG", launcher)
        self.assertIn("REPAIR WORKSITE", launcher)
        self.assertIn("plain language", launcher)
        self.assertIn("original app stays locked until exact owner approval", launcher)

    def test_live_progress_module_is_shipped_and_provider_stream_is_instrumented(self):
        release_root = Path(__file__).resolve().parents[1]
        live = (release_root / "workspace" / "live_progress.py").read_text(encoding="utf-8")
        providers = (release_root / "workspace" / "providers.py").read_text(encoding="utf-8")
        orchestrator = (release_root / "workspace" / "orchestrator.py").read_text(encoding="utf-8")
        self.assertIn("WORKSPACE_LIVE_VIEW", live)
        self.assertIn("WORKSPACE_LIVE_LOG", live)
        self.assertIn("progress_callback", providers)
        self.assertIn("model_stream", providers)
        self.assertIn("candidate materialized", orchestrator)
        self.assertIn("contract ready for inspection", orchestrator)

    def test_local_launchers_use_only_shipped_local_config(self):
        release_root = Path(__file__).resolve().parents[1]
        local_config = "examples\\config\\workspace.local-ollama.json"
        for name in [
            "RUN_ECHO_PREFLIGHT.cmd",
            "RUN_LOCAL_MODEL_ACCEPTANCE.cmd",
            "RUN_ECHO_BASELINE_RECONCILIATION.cmd",
            "RUN_PHASE8_CONTRACT.cmd",
        ]:
            launcher = (release_root / name).read_text(encoding="utf-8")
            self.assertIn(local_config, launcher)

    def test_local_model_launcher_streams_progress_and_preserves_exit_code(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_LOCAL_MODEL_ACCEPTANCE.cmd").read_text(encoding="ascii")
        self.assertIn("Tee-Object", launcher)
        self.assertIn("WORKSPACE_LOCAL_ACCEPTANCE_LOG", launcher)
        self.assertIn("exit $LASTEXITCODE", launcher)
        self.assertIn("See the typed provider failure above", launcher)
        self.assertIn("2>&1 | Tee-Object", launcher)
        self.assertNotIn("2^>^&1", launcher)
        self.assertNotIn('> "%LOG%" 2>&1', launcher)

    def test_local_model_launcher_uses_powershell_compatible_redirection(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_LOCAL_MODEL_ACCEPTANCE.cmd").read_text(encoding="ascii")
        self.assertIn("2>&1 | Tee-Object", launcher)
        self.assertNotIn("2^>^&1", launcher)

    def test_rejected_router_architecture_scan_uses_manifest_owned_files_only(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            release_root = Path(temporary_directory)
            sealed = release_root / "sealed.txt"
            sealed.write_text("clean release file", encoding="utf-8")
            runtime = release_root / "runtime" / "tasks" / "fixture" / "build.json"
            runtime.parent.mkdir(parents=True, exist_ok=True)
            runtime.write_text("historical token 20" + "128", encoding="utf-8")
            manifest = {
                "schema": "workspace-v7-release-manifest-1",
                "release_id": "fixture",
                "files": [
                    {
                        "path": "sealed.txt",
                        "sha256": sha256_file(sealed),
                        "size_bytes": sealed.stat().st_size,
                    }
                ],
            }
            (release_root / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(self._rejected_router_architecture_violations(release_root), [])
            sealed.write_text("forbidden token 20" + "128", encoding="utf-8")
            violations = self._rejected_router_architecture_violations(release_root)
            self.assertEqual(violations, ["sealed.txt: 20" + "128"])

    @staticmethod
    def _rejected_router_architecture_violations(release_root: Path):
        forbidden = [
            ("omni" + "route").casefold(),
            "20" + "128",
            "workspace." + "omni" + "route-and-ollama.json",
        ]
        manifest = json.loads((release_root / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
        violations = []
        for item in manifest.get("files", []):
            relative = item["path"]
            path = release_root / relative
            if path.suffix.lower() not in {".py", ".md", ".json", ".cmd", ".ps1", ".txt"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore").casefold()
            for token in forbidden:
                if token in text:
                    violations.append(f"{relative}: {token}")
        return violations

    def test_release_contains_no_rejected_router_architecture_references(self):
        release_root = Path(__file__).resolve().parents[1]
        self.assertEqual(self._rejected_router_architecture_violations(release_root), [])

    def test_phase8_launcher_fails_closed_on_dirty_tree_then_runs_shipped_request(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_PHASE8_CONTRACT.cmd").read_text(encoding="utf-8")
        self.assertIn("status --porcelain=v1 --untracked-files=all", launcher)
        self.assertIn("PHASE8_START_BLOCKED", launcher)
        self.assertIn("exit /b 20", launcher)
        self.assertIn("run-task", launcher)
        self.assertIn("echo-phase8-technical-metadata.json", launcher)

    def test_baseline_launcher_uses_shipped_guarded_request(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_ECHO_BASELINE_RECONCILIATION.cmd").read_text(encoding="utf-8")
        self.assertIn("run-task", launcher)
        self.assertIn("resume-task", launcher)
        self.assertIn(r"runtime\tasks\%TASK_ID%\state.json", launcher)
        self.assertIn("echo-baseline-reconciliation.json", launcher)
        request = json.loads((release_root / "examples" / "requests" / "echo-baseline-reconciliation.json").read_text())
        self.assertEqual(request["required_git_head"], "3ff05fc21552aec3d044fc2ef84c75a1588fb70d")
        self.assertEqual(len(request["required_file_sha256"]), 4)
        self.assertEqual(len(request["adopt_existing_paths"]), 3)
        self.assertTrue(request["require_device"])

    def test_echo_profile_does_not_pin_a_stale_git_head(self):
        release_root = Path(__file__).resolve().parents[1]
        profile = json.loads((release_root / "examples" / "projects" / "echo-music.json").read_text())
        self.assertNotIn("git_head", profile)
        self.assertEqual(profile["git_branch"], "master")

    def test_windows_launchers_are_ascii_crlf(self):
        release_root = Path(__file__).resolve().parents[1]
        for path in release_root.glob("*.cmd"):
            data = path.read_bytes()
            self.assertTrue(data.isascii(), path.name)
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""), path.name)

    def test_owner_acceptance_orders_local_model_gate_before_install(self):
        release_root = Path(__file__).resolve().parents[1]
        launcher = (release_root / "RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd").read_text(encoding="utf-8")
        self.assertLess(launcher.index("RUN_OFFLINE_ACCEPTANCE.cmd"), launcher.index("RUN_LOCAL_MODEL_ACCEPTANCE.cmd"))
        self.assertLess(launcher.index("RUN_LOCAL_MODEL_ACCEPTANCE.cmd"), launcher.index("INSTALL_WORKSPACE_V7.ps1"))
        self.assertLess(launcher.index("INSTALL_WORKSPACE_V7.ps1"), launcher.index("RUN_ECHO_PREFLIGHT.cmd"))

    def test_detailed_continuity_documentation_is_shipped(self):
        release_root = Path(__file__).resolve().parents[1]
        required = [
            "docs/MASTER_SYSTEM_VISION.md",
            "docs/WORKSPACE_GATE_1_8_DETAILED_LEDGER.md",
            "docs/WORKSPACE_FILE_RESPONSIBILITY_MAP.md",
            "docs/WORKSPACE_RELEASE_AND_FAILURE_HISTORY.md",
            "docs/ECHO_MUSIC_PHASE_1_10_DETAILED_MIRROR.md",
            "docs/CURRENT_OPERATIONAL_HANDOFF.md",
            "docs/SOURCE_AND_EVIDENCE_REGISTER.md",
            "docs/CONFLICT_AND_UNKNOWN_REGISTER.md",
            "docs/DOCUMENTATION_GOVERNANCE.md",
            "docs/GATE4_REQUIRED_TARGET_COMPLETENESS_AND_CONSTRUCTION_VIEW_REFINEMENT.md",
            "GATE4_REQUIRED_TARGET_OMISSION_REAL_EVIDENCE_REPLAY.json",
            "docs/GATE4_CONTROLLER_OWNED_GOAL_CRITERIA_AND_WORKSITE_ACCURACY_CORRECTION.md",
            "GATE4_CONTROLLER_OWNED_GOAL_CRITERIA_REAL_EVIDENCE_REPLAY.json",
            "docs/GATE4_STAGE5_RECOVERY_SIGNATURE_AND_WORKSITE_FAILURE_EXPLANATION_CORRECTION.md",
            "GATE4_STAGE5_RECOVERY_RECEIPT_LOCATION_REAL_EVIDENCE_REPLAY.json",
            "GATE4_STAGE5_RECOVERY_SIGNATURE_AND_WORKSITE_FAILURE_EXPLANATION_CORRECTION.patch",
            "docs/GATE4_CURRENT_DURABLE_RETRY_SIGNATURE_CORRECTION.md",
            "GATE4_CURRENT_DURABLE_RETRY_SIGNATURE_REAL_EVIDENCE_REPLAY.json",
            "GATE4_CURRENT_DURABLE_RETRY_SIGNATURE_CORRECTION.patch",
            "tests/test_gate4_controller_owned_goal.py",
            "docs/context/current_state.json",
            "docs/context/gate_matrix.json",
            "docs/context/workspace_file_map.json",
            "docs/context/echo_phase_matrix.json",
            "docs/context/source_index.json",
            "docs/echo-draft/PRODUCT_MASTER_VISION.md",
            "docs/echo-draft/PHASE_1_10_DETAILED_LEDGER.md",
            "docs/echo-draft/FEATURE_AND_ARCHITECTURE_MAP.md",
            "docs/echo-draft/FILE_RESPONSIBILITY_MAP.md",
            "docs/echo-draft/AUDIO_ENGINEERING_VISION.md",
            "docs/echo-draft/UI_UX_CUSTOMIZATION_AND_POLISHING_VISION.md",
            "docs/echo-draft/VERIFIED_BASELINE.md",
            "docs/echo-draft/FUTURE_PHASES_AND_BACKLOG.md",
            "docs/echo-draft/WORKSPACE_INTEGRATION.md",
            "docs/echo-draft/HISTORY_CONFLICTS_AND_GAPS.md",
            "docs/echo-draft/context/current_state.json",
            "docs/echo-draft/context/phase_matrix.json",
            "docs/echo-draft/context/file_map.json",
            "docs/echo-draft/context/feature_map.json",
            "docs/echo-draft/context/verification_matrix.json",
        ]
        missing = [item for item in required if not (release_root / item).is_file()]
        self.assertEqual(missing, [])
        current = json.loads((release_root / "docs/context/current_state.json").read_text())
        self.assertEqual(current["workspace"]["gates"]["4"], "ADOPT_CONTEXT_REVIEW_BOUNDARY_CORRECTION_PENDING_OWNER_RUN")
        self.assertEqual(
            current["workspace"]["latest_stage5_failure"]["request_sha256"],
            "7095139b328684257ef9022eec74c0e79f1d0ad3b077c08ebcc56b2424400044",
        )
        echo_map = json.loads((release_root / "docs/echo-draft/context/file_map.json").read_text())
        self.assertGreaterEqual(len(echo_map), 1200)

    def test_single_session_launcher_quarantines_only_an_incomplete_unapproved_plan_before_resume(self):
        release_root = Path(__file__).resolve().parents[1]
        session = (release_root / "workspace" / "construction_site.py").read_text(encoding="utf-8")
        self.assertIn("prepare-required-target-plan", session)
        self.assertIn("FAILED OR INCOMPLETE PLANNING DRAFT", session)
        self.assertIn("controller-owned exact criteria", session)
        self.assertNotIn("a529ebf33e5315e882517beccc0616f6be7325401332d1fd862f379c4f70d662", session)
        self.assertLess(
            session.index("prepare-required-target-plan"),
            session.index("RUN_ECHO_BASELINE_RECONCILIATION.cmd"),
        )


    def test_release_unexpected_file_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._seal(root)
            (root / "extra.txt").write_text("x")
            with self.assertRaises(EvidenceError):
                verify_release(root)


if __name__ == "__main__":
    unittest.main()
