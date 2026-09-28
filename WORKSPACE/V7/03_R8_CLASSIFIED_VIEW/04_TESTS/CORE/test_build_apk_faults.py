from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from workspace.build_verify import (
    ApkMetadata,
    ApkMetadataReader,
    BuildVerifier,
    _windows_batch_argv,
    gradle_argv,
)
from workspace.errors import VerificationError
from workspace.models import ArtifactSpec
from workspace.process_runner import ProcessRunner

from helpers import make_apk, make_contract, make_zip, write_python_build_wrapper


class BuildApkFaultCertificationTests(unittest.TestCase):
    def _script(self, root: Path, source: str) -> Path:
        return write_python_build_wrapper(root, source)

    def test_stale_preexisting_artifact_cannot_satisfy_successful_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            stale = root / "artifact.zip"
            make_zip(stale, {"old.txt": "stale"})
            stale_hash = BuildVerifier._fingerprint(stale)["sha256"]
            self._script(root, "print('success without producing artifact')")
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("artifact.zip")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertFalse(stale.exists())
            self.assertEqual(result.prebuild_artifacts[0].sha256, stale_hash)
            self.assertTrue(any("missing" in item.lower() for item in result.failures))
            receipt = json.loads((root / "logs" / "prebuild-artifacts.json").read_text())
            self.assertTrue(receipt["artifacts"][0]["existed_before_build"])

    def test_preexisting_artifact_is_removed_and_current_build_output_is_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_zip(root / "artifact.zip", {"payload.txt": "same"})
            self._script(
                root,
                "import zipfile; z=zipfile.ZipFile('artifact.zip','w'); "
                "z.writestr('payload.txt','same'); z.close()",
            )
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("artifact.zip")]),
                root / "logs",
            )
            self.assertTrue(result.success, result.failures)
            record = result.artifacts[0]
            self.assertTrue(record.produced_by_current_build)
            self.assertTrue(record.existed_before_build)
            self.assertIsNotNone(record.prebuild_sha256)

    def test_zero_byte_artifact_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "from pathlib import Path; Path('artifact.zip').write_bytes(b'')")
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("artifact.zip")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue(any("empty" in item.lower() for item in result.failures))

    def test_truncated_apk_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "from pathlib import Path; Path('app.apk').write_bytes(b'PK\\x03\\x04broken')")
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("app.apk")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue(any("valid readable" in item.lower() for item in result.failures))

    def test_wrong_output_filename_blocks_even_when_another_apk_exists(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(
                root,
                "import zipfile; z=zipfile.ZipFile('other.apk','w'); "
                "z.writestr('AndroidManifest.xml','x'); z.close()",
            )
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("expected.apk")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue((root / "other.apk").exists())
            self.assertTrue(any("expected.apk" in item and "missing" in item.lower() for item in result.failures))

    def test_apk_metadata_requires_apk_extension(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "print('must not run')")
            result = BuildVerifier().run(
                root,
                make_contract(
                    root,
                    artifacts=[ArtifactSpec("app.bin", package_name="pkg", require_apk_metadata=True)],
                ),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertIsNone(result.command)
            self.assertTrue(any(".apk" in item for item in result.failures))

    def test_sealed_identity_without_metadata_verification_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "print('must not run')")
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("app.apk", package_name="pkg")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertIsNone(result.command)
            self.assertTrue(any("without mandatory" in item for item in result.failures))

    def test_wrong_version_name_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(
                root,
                "import zipfile; z=zipfile.ZipFile('app.apk','w'); "
                "z.writestr('AndroidManifest.xml','x'); z.close()",
            )
            contract = make_contract(
                root,
                artifacts=[ArtifactSpec(
                    "app.apk", package_name="pkg", version_name="2.0", version_code="7", require_apk_metadata=True
                )],
            )
            verifier = BuildVerifier()
            verifier.metadata_reader.read = lambda *args: ApkMetadata("pkg", "1.0", "7", "fixture")
            result = verifier.run(root, contract, root / "logs")
            self.assertFalse(result.success)
            self.assertTrue(any("versionName mismatch" in item for item in result.failures))

    def test_wrong_version_code_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(
                root,
                "import zipfile; z=zipfile.ZipFile('app.apk','w'); "
                "z.writestr('AndroidManifest.xml','x'); z.close()",
            )
            contract = make_contract(
                root,
                artifacts=[ArtifactSpec(
                    "app.apk", package_name="pkg", version_name="2.0", version_code="7", require_apk_metadata=True
                )],
            )
            verifier = BuildVerifier()
            verifier.metadata_reader.read = lambda *args: ApkMetadata("pkg", "2.0", "8", "fixture")
            result = verifier.run(root, contract, root / "logs")
            self.assertFalse(result.success)
            self.assertTrue(any("versionCode mismatch" in item for item in result.failures))

    def test_archive_parent_traversal_member_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(
                root,
                "import zipfile; z=zipfile.ZipFile('artifact.zip','w'); "
                "z.writestr('../escape.txt','bad'); z.close()",
            )
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("artifact.zip")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue(any("unsafe archive member" in item.lower() for item in result.failures))

    def test_archive_duplicate_member_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(
                root,
                "import warnings,zipfile; warnings.simplefilter('ignore'); "
                "z=zipfile.ZipFile('artifact.zip','w'); z.writestr('x','one'); "
                "z.writestr('x','two'); z.close()",
            )
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("artifact.zip")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue(any("duplicate member" in item.lower() for item in result.failures))

    def test_archive_symbolic_link_member_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = (
                "import stat,zipfile; z=zipfile.ZipFile('artifact.zip','w'); "
                "i=zipfile.ZipInfo('link'); i.create_system=3; "
                "i.external_attr=(stat.S_IFLNK | 0o777) << 16; z.writestr(i,'target'); z.close()"
            )
            self._script(root, source)
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("artifact.zip")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue(any("symbolic-link member" in item.lower() for item in result.failures))

    def test_artifact_replacement_during_metadata_verification_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(
                root,
                "import zipfile; z=zipfile.ZipFile('app.apk','w'); "
                "z.writestr('AndroidManifest.xml','x'); z.close()",
            )
            verifier = BuildVerifier()

            def mutate(apk_path: Path, _log_dir: Path) -> ApkMetadata:
                make_zip(apk_path, {"AndroidManifest.xml": "x", "replacement.txt": "changed"})
                return ApkMetadata("pkg", "1", "1", "fixture")

            verifier.metadata_reader.read = mutate
            result = verifier.run(
                root,
                make_contract(
                    root,
                    artifacts=[ArtifactSpec(
                        "app.apk", package_name="pkg", version_name="1", version_code="1", require_apk_metadata=True
                    )],
                ),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue(any("changed while" in item.lower() for item in result.failures))

    def test_build_timeout_blocks_and_stale_output_does_not_survive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            make_zip(root / "artifact.zip")
            self._script(root, "import time; time.sleep(2)")
            result = BuildVerifier(ProcessRunner(wall_timeout=0.2, idle_timeout=0)).run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("artifact.zip")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertTrue(result.command and result.command.timed_out)
            self.assertFalse((root / "artifact.zip").exists())
            self.assertTrue(any("timeout=wall" in item for item in result.failures))

    def test_duplicate_artifact_paths_block_before_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "print('must not run')")
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("a.zip"), ArtifactSpec("A.ZIP")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertIsNone(result.command)
            self.assertTrue(any("duplicate artifact" in item.lower() for item in result.failures))

    def test_artifact_cannot_overlap_source_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "print('must not run')")
            result = BuildVerifier().run(
                root,
                make_contract(root, artifacts=[ArtifactSpec("app.txt")]),
                root / "logs",
            )
            self.assertFalse(result.success)
            self.assertIsNone(result.command)
            self.assertTrue(any("overlap a source target" in item for item in result.failures))

    def test_build_wrapper_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self._script(root, "print('must not run')")
            with patch.object(Path, "is_symlink", return_value=True):
                result = BuildVerifier().run(root, make_contract(root), root / "logs")
            self.assertFalse(result.success)
            self.assertIsNone(result.command)
            self.assertTrue(any("build wrapper" in item.lower() and "symbolic" in item.lower() for item in result.failures))

    def test_artifact_fingerprint_rejects_symbolic_link(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "artifact.zip"
            make_zip(path)
            with patch.object(Path, "is_symlink", return_value=True):
                with self.assertRaises(VerificationError):
                    BuildVerifier._fingerprint(path)

    def test_desktop_receipt_is_written_on_preflight_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            result = BuildVerifier().run(root, make_contract(root, build_wrapper="missing.bat"), root / "logs")
            self.assertFalse(result.success)
            receipt = json.loads((root / "logs" / "desktop-verification.json").read_text())
            self.assertFalse(receipt["success"])
            self.assertEqual(receipt["schema"], "workspace-v7-desktop-verification-2")
            self.assertTrue(receipt["failures"])

    def test_android_tool_version_sort_handles_numeric_and_latest_directories(self):
        paths = [
            Path("/sdk/cmdline-tools/9/bin/apkanalyzer"),
            Path("/sdk/cmdline-tools/12/bin/apkanalyzer"),
            Path("/sdk/cmdline-tools/latest/bin/apkanalyzer"),
        ]
        ordered = sorted(paths, key=ApkMetadataReader._version_sort_key, reverse=True)
        self.assertEqual(set(ordered), set(paths))

    def test_windows_batch_tools_use_call_tokens_and_execute_through_process_runner(self):
        wrapper = Path(r"C:\Workspace With Space\gradlew.bat")
        analyzer = Path(r"C:\Android SDK\apkanalyzer.bat")
        with patch("workspace.build_verify.os.name", "nt"):
            argv = gradle_argv(wrapper, ["assembleArm64FossDebug"])
            tool = _windows_batch_argv(analyzer, ["manifest", "application-id", "app.apk"])

        self.assertEqual(
            argv,
            [
                "cmd.exe",
                "/d",
                "/s",
                "/c",
                "call",
                str(wrapper),
                "assembleArm64FossDebug",
                "--no-daemon",
                "--stacktrace",
            ],
        )
        self.assertEqual(
            tool,
            [
                "cmd.exe",
                "/d",
                "/s",
                "/c",
                "call",
                str(analyzer),
                "manifest",
                "application-id",
                "app.apk",
            ],
        )
        serialized = subprocess.list2cmdline(argv)
        self.assertIn('call "C:\\Workspace With Space\\gradlew.bat"', serialized)
        self.assertNotIn('\\"C:\\Workspace With Space', serialized)

        if os.name != "nt":
            return

        with tempfile.TemporaryDirectory(prefix="Workspace Batch Quote Probe ") as temp:
            root = Path(temp)
            real_wrapper = root / "gradlew.bat"
            real_wrapper.write_text(
                "@echo off\r\n"
                'if not "%~1"=="assembleArm64FossDebug" exit /b 91\r\n'
                'if not "%~2"=="--no-daemon" exit /b 92\r\n'
                'if not "%~3"=="--stacktrace" exit /b 93\r\n'
                "echo WINDOWS_BATCH_QUOTE_PROBE_PASS\r\n"
                "exit /b 0\r\n",
                encoding="ascii",
            )
            result = ProcessRunner(wall_timeout=30, idle_timeout=10).run(
                gradle_argv(real_wrapper, ["assembleArm64FossDebug"]),
                cwd=root,
            )
            self.assertEqual(result.returncode, 0)
            self.assertIn("WINDOWS_BATCH_QUOTE_PROBE_PASS", result.stdout)
            self.assertNotIn("is not recognized", result.stderr)


if __name__ == "__main__":
    unittest.main()
