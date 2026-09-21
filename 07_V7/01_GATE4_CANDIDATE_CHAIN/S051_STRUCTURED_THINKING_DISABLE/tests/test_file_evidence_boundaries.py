from __future__ import annotations

import json
import os
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest import mock

from workspace.errors import EvidenceError
from workspace.evidence import EvidenceCollector
from workspace.evidence_bundle import create_evidence_bundle, verify_evidence_bundle
from workspace.io_utils import decode_text, detect_newline, sha256_bytes
from workspace.models import ProjectProfile, TaskRequest


_FIXED_TIME = (1980, 1, 1, 0, 0, 0)
_FIXED_MODE = 0o100644 << 16


def _info(name: str, *, timestamp=_FIXED_TIME) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=timestamp)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = _FIXED_MODE
    info.create_system = 3
    return info


class FileEvidenceBoundaryTests(unittest.TestCase):
    def _collector(self, root: Path, *, extensions=None, request_overrides=None) -> EvidenceCollector:
        profile = ProjectProfile(
            project_id="p",
            project_root=str(root),
            project_type="generic-git",
            source_roots=["src"],
            document_paths=[],
            include_extensions=extensions or [".kt", ".xml", ".gradle", ".json", ".md", ".txt"],
            exclude_globs=[],
        )
        values = dict(
            task_id="t",
            project_id="p",
            goal="inspect complete evidence",
            requested_roles=[],
            forbidden_scope=[],
            success_criteria=["complete"],
            apply_verified_state=False,
            commit_verified_state=False,
        )
        values.update(request_overrides or {})
        return EvidenceCollector(profile, TaskRequest(**values), root / "task")

    def test_supported_text_file_matrix_is_hashed_exactly(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            src.mkdir()
            payloads = {
                "A.kt": b"class A\n",
                "layout.xml": b"<root>\r\n</root>\r\n",
                "build.gradle": b"plugins {}\n",
                "config.json": b'{"ok":true}\n',
                "README.md": b"# Title\n",
                "bom.txt": b"\xef\xbb\xbfhello\n",
                "utf16.txt": "hello\r\nworld\r\n".encode("utf-16"),
                "utf16be.txt": b"\xfe\xff" + "hello\n".encode("utf-16-be"),
                "mixed.txt": b"one\r\ntwo\nthree\r",
            }
            for name, data in payloads.items():
                (src / name).write_bytes(data)
            records = self._collector(root).build_inventory()
            by_name = {Path(item.relative_path).name: item for item in records}
            self.assertEqual(set(by_name), set(payloads))
            for name, data in payloads.items():
                self.assertEqual(by_name[name].sha256, sha256_bytes(data))
                self.assertEqual(by_name[name].size_bytes, len(data))
            self.assertEqual(by_name["A.kt"].encoding, "utf-8")
            self.assertEqual(by_name["bom.txt"].encoding, "utf-8-sig")
            self.assertEqual(by_name["utf16.txt"].encoding, "utf-16-le-bom")
            self.assertEqual(by_name["utf16be.txt"].encoding, "utf-16-be-bom")
            self.assertEqual(by_name["layout.xml"].newline, "CRLF")
            self.assertEqual(by_name["mixed.txt"].newline, "MIXED")

    def test_invalid_utf8_blocks_instead_of_silent_skip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Broken.kt").write_bytes(b"class Broken {\xff}\n")
            with self.assertRaises(EvidenceError) as caught:
                self._collector(root).build_inventory()
            self.assertIn("Broken.kt", str(caught.exception))
            self.assertEqual(caught.exception.code, "MISSING_EVIDENCE")

    def test_binary_disguised_as_source_text_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Fake.kt").write_bytes(b"PK\x03\x04\x00\x00\x00\x00")
            with self.assertRaises(EvidenceError):
                self._collector(root).build_inventory()

    def test_unreadable_source_blocks_with_typed_evidence_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            src.mkdir()
            target = src / "Locked.kt"
            target.write_text("class Locked\n", encoding="utf-8")
            original = Path.read_bytes

            def guarded(path: Path):
                if path == target:
                    raise PermissionError("denied by fixture")
                return original(path)

            with mock.patch.object(Path, "read_bytes", guarded):
                with self.assertRaises(EvidenceError) as caught:
                    self._collector(root).build_inventory()
            self.assertEqual(caught.exception.details["error_type"], "PermissionError")

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink unavailable")
    def test_symlink_inside_source_root_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            outside = root / "outside"
            src.mkdir()
            outside.mkdir()
            (outside / "Escaped.kt").write_text("class Escaped\n")
            try:
                os.symlink(outside / "Escaped.kt", src / "Link.kt")
            except OSError as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            with self.assertRaises(EvidenceError) as caught:
                self._collector(root).build_inventory()
            self.assertIn("symlink or junction", str(caught.exception))

    def test_windows_junction_detection_path_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            src.mkdir()
            target = src / "Junction.kt"
            target.write_text("class Junction\n")
            with mock.patch("workspace.evidence.os.path.isjunction", side_effect=lambda value: Path(value) == target, create=True):
                with self.assertRaises(EvidenceError) as caught:
                    self._collector(root).build_inventory()
            self.assertIn("symlink or junction", str(caught.exception))

    def test_case_colliding_paths_block(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            src.mkdir()
            (src / "Case.kt").write_text("class One\n")
            other = src / "case.kt"
            other.write_text("class Two\n")
            if len(list(src.glob("*.kt"))) < 2:
                self.skipTest("case-insensitive filesystem")
            with self.assertRaises(EvidenceError) as caught:
                self._collector(root).build_inventory()
            self.assertIn("case-colliding", str(caught.exception))

    def test_huge_single_line_is_split_without_truncation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            src.mkdir()
            text = "αβγ" * 6000
            (src / "Huge.kt").write_text(text, encoding="utf-8")
            collector = self._collector(root)
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            chunks = collector.chunks_for(manifest.selected[0], chunk_bytes=257)
            self.assertTrue(all(chunk.byte_count <= 257 for chunk in chunks))
            reconstructed = "".join(record.text for chunk in chunks for record in chunk.records)
            self.assertEqual(reconstructed, text)
            self.assertTrue(all(record.line_number == 1 for chunk in chunks for record in chunk.records))

    def test_zero_chunk_boundary_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "A.kt").write_text("class A\n")
            collector = self._collector(root)
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            with self.assertRaises(EvidenceError):
                collector.chunks_for(manifest.selected[0], chunk_bytes=0)

    def test_selected_file_count_and_byte_limits_are_exact_and_fail_before_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            src.mkdir()
            (src / "A.kt").write_text("a")
            (src / "B.kt").write_text("bb")
            collector = self._collector(root, request_overrides={"max_selected_files": 1, "max_selected_bytes": 3})
            records = collector.build_inventory()
            with self.assertRaises(EvidenceError) as caught:
                collector.complete_selection([item.key for item in records])
            self.assertEqual(caught.exception.details["selected_files"], 2)
            self.assertFalse(collector.selected_copy_root.exists())

            collector = self._collector(root, request_overrides={"max_selected_files": 2, "max_selected_bytes": 2})
            records = collector.build_inventory()
            with self.assertRaises(EvidenceError) as caught:
                collector.complete_selection([item.key for item in records])
            self.assertEqual(caught.exception.details["selected_bytes"], 3)
            self.assertFalse(collector.selected_copy_root.exists())

    def test_rename_delete_or_content_drift_after_inventory_blocks(self):
        for mutation in ("rename", "delete", "modify"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                src = root / "src"
                src.mkdir()
                target = src / "A.kt"
                target.write_text("class A\n")
                collector = self._collector(root)
                item = collector.build_inventory()[0]
                if mutation == "rename":
                    target.rename(src / "Renamed.kt")
                elif mutation == "delete":
                    target.unlink()
                else:
                    target.write_text("class Changed\n")
                with self.assertRaises(EvidenceError):
                    collector.complete_selection([item.key])

    def test_failed_snapshot_refresh_preserves_previous_complete_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "src"
            src.mkdir()
            (src / "A.kt").write_text("class A\n")
            (src / "B.kt").write_text("class B\n")
            collector = self._collector(root)
            records = collector.build_inventory()
            by_name = {Path(item.relative_path).name: item for item in records}
            collector.complete_selection([by_name["A.kt"].key])
            previous = (collector.selected_copy_root / "src" / "A.kt").read_bytes()
            (src / "B.kt").write_text("class Drifted\n")
            with self.assertRaises(EvidenceError):
                collector.complete_selection([by_name["A.kt"].key, by_name["B.kt"].key])
            self.assertEqual((collector.selected_copy_root / "src" / "A.kt").read_bytes(), previous)
            self.assertFalse((collector.selected_copy_root / "src" / "B.kt").exists())

    def test_decode_and_newline_helpers_reject_ambiguous_bytes(self):
        with self.assertRaises(UnicodeDecodeError):
            decode_text(b"\x81\x8d\x8f")
        self.assertEqual(detect_newline(b"one\r\ntwo\n"), "MIXED")


class EvidenceBundleBoundaryTests(unittest.TestCase):
    def _make_bundle(self, root: Path) -> Path:
        task = root / "task"
        task.mkdir()
        (task / "a.txt").write_text("safe\n", encoding="utf-8")
        create_evidence_bundle(task, root / "bundle.zip")
        return root / "bundle.zip"

    def _rewrite(self, source: Path, destination: Path, transform):
        with zipfile.ZipFile(source, "r") as archive:
            entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
        entries = transform(entries)
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for info, data in entries:
                archive.writestr(info, data)

    def test_apk_png_and_arbitrary_binary_are_preserved_exactly(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            payloads = {
                "app.apk": b"PK\x03\x04\x00\x00APK\xff",
                "screen.png": b"\x89PNG\r\n\x1a\n\x00\xff",
                "blob.bin": bytes(range(256)),
            }
            for name, data in payloads.items():
                (task / name).write_bytes(data)
            bundle = create_evidence_bundle(task, root / "bundle.zip")
            with zipfile.ZipFile(bundle["archive_path"], "r") as archive:
                for name, data in payloads.items():
                    self.assertEqual(archive.read(name), data)
            self.assertTrue(verify_evidence_bundle(bundle["archive_path"])["verified"])

    def test_secret_matrix_is_redacted_while_original_hash_is_recorded(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            original = (
                '{"api_key":"GENERICSECRETVALUE","password":"ANOTHERSECRETVALUE"}\n'
                'authorization = "Bearer abcdefghijklmnop"\n'
                'token = "ghp_abcdefghijklmnopqrstuvwxyz"\n'
            ).encode("utf-8")
            (task / "secrets.txt").write_bytes(original)
            create_evidence_bundle(task, root / "bundle.zip")
            with zipfile.ZipFile(root / "bundle.zip", "r") as archive:
                bundled = archive.read("secrets.txt")
                manifest = json.loads(archive.read("EVIDENCE_BUNDLE_MANIFEST.json"))
            self.assertNotIn(b"GENERICSECRETVALUE", bundled)
            self.assertNotIn(b"ANOTHERSECRETVALUE", bundled)
            self.assertNotIn(b"abcdefghijklmnop", bundled)
            record = next(item for item in manifest["files"] if item["path"] == "secrets.txt")
            self.assertTrue(record["redacted"])
            self.assertEqual(record["original_sha256"], sha256_bytes(original))

    def test_bundle_source_symlink_and_case_collision_block(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task"
            task.mkdir()
            (task / "A.txt").write_text("a")
            (task / "a.txt").write_text("b")
            if len(list(task.glob("*.txt"))) >= 2:
                with self.assertRaises(EvidenceError):
                    create_evidence_bundle(task, root / "case.zip")

        if hasattr(os, "symlink"):
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                task = root / "task"
                task.mkdir()
                outside = root / "outside.txt"
                outside.write_text("outside")
                try:
                    os.symlink(outside, task / "link.txt")
                except OSError:
                    return
                with self.assertRaises(EvidenceError):
                    create_evidence_bundle(task, root / "link.zip")

    def test_delete_replace_reorder_timestamp_and_path_tampering_block(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = self._make_bundle(root)

            deleted = root / "deleted.zip"
            self._rewrite(original, deleted, lambda entries: [entry for entry in entries if entry[0].filename != "a.txt"])
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(deleted)

            replaced = root / "replaced.zip"
            self._rewrite(
                original,
                replaced,
                lambda entries: [(info, b"tampered") if info.filename == "a.txt" else (info, data) for info, data in entries],
            )
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(replaced)

            reordered = root / "reordered.zip"
            self._rewrite(original, reordered, lambda entries: list(reversed(entries)))
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(reordered)

            timestamp = root / "timestamp.zip"
            def change_time(entries):
                result = []
                for info, data in entries:
                    if info.filename == "a.txt":
                        info = _info(info.filename, timestamp=(2026, 7, 31, 12, 0, 0))
                    result.append((info, data))
                return result
            self._rewrite(original, timestamp, change_time)
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(timestamp)

            traversal = root / "traversal.zip"
            with zipfile.ZipFile(original, "r") as archive:
                entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
            with zipfile.ZipFile(traversal, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(_info("../evil.txt"), b"evil")
                for info, data in entries:
                    archive.writestr(info, data)
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(traversal)

    def test_duplicate_and_case_colliding_zip_members_block(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = self._make_bundle(root)
            with zipfile.ZipFile(original, "r") as archive:
                entries = [(info, archive.read(info.filename)) for info in archive.infolist()]

            duplicate = root / "duplicate.zip"
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(duplicate, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    for info, data in entries:
                        archive.writestr(info, data)
                    archive.writestr(_info("a.txt"), b"safe\n")
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(duplicate)

            case_collision = root / "case-collision.zip"
            with zipfile.ZipFile(case_collision, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(_info("A.txt"), b"safe\n")
                for info, data in entries:
                    archive.writestr(info, data)
            with self.assertRaises(EvidenceError):
                verify_evidence_bundle(case_collision)

    def test_manifest_count_total_and_order_tamper_block(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            original = self._make_bundle(root)
            with zipfile.ZipFile(original, "r") as archive:
                entries = [(info, archive.read(info.filename)) for info in archive.infolist()]

            for field, value in (("file_count", 99), ("total_bytes", 99)):
                destination = root / f"manifest-{field}.zip"
                rewritten = []
                for info, data in entries:
                    if info.filename == "EVIDENCE_BUNDLE_MANIFEST.json":
                        manifest = json.loads(data)
                        manifest[field] = value
                        data = json.dumps(manifest, sort_keys=True, indent=2).encode() + b"\n"
                    rewritten.append((info, data))
                with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    for info, data in rewritten:
                        archive.writestr(info, data)
                with self.assertRaises(EvidenceError):
                    verify_evidence_bundle(destination)


if __name__ == "__main__":
    unittest.main()
