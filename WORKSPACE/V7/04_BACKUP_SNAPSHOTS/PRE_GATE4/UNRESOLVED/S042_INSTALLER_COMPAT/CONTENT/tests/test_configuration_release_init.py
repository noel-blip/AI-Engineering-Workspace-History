from __future__ import annotations

import json
import sys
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
    def test_literal_secret_key_is_not_supported(self):
        with self.assertRaises(ContractError):
            build_provider_router({
                "providers": [{"id":"p", "type":"openai-compatible", "base_url":"http://x", "api_key":"secret", "models":{"default":"m"}}],
                "routes":{"default":["p"]},
            })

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


    def test_unknown_provider_route_is_rejected(self):
        with self.assertRaises(ContractError):
            build_provider_router({
                "providers":[{
                    "id":"known", "type":"external-process",
                    "argv":[sys.executable, "provider.py", "{request}", "{response}"],
                    "requested_model":"x"
                }],
                "routes":{"facts":["missing"]}
            })

    def test_workspace_policy_can_forbid_owner_closure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            provider = root / "provider.py"
            provider.write_text("pass\n")
            config = root / "config.json"
            config.write_text(json.dumps({
                "runtime_root":"runtime",
                "apply_verified_state":False,
                "commit_verified_state":False,
                "providers":[{
                    "id":"x", "type":"external-process",
                    "argv":[sys.executable, str(provider), "{request}", "{response}"],
                    "requested_model":"x"
                }],
                "routes":{"facts":["x"]}
            }))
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
            provider = root / "provider.py"
            provider.write_text("pass\n")
            config = root / "config.json"
            config.write_text(json.dumps({
                "runtime_root":"runtime",
                "providers":[{
                    "id":"x", "type":"external-process",
                    "argv":[sys.executable, str(provider), "{request}", "{response}"],
                    "requested_model":"x"
                }],
                "routes":{"facts":["x"]}
            }))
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

    def test_release_unexpected_file_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._seal(root)
            (root / "extra.txt").write_text("x")
            with self.assertRaises(EvidenceError):
                verify_release(root)


if __name__ == "__main__":
    unittest.main()
