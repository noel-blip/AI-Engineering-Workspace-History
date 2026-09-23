from __future__ import annotations

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from workspace.errors import EvidenceError, ProviderProtocolError, ProviderQuota, ProviderUnavailable
from workspace.evidence import EvidenceCollector
from workspace.models import ProjectProfile, TaskRequest
from workspace.providers import (
    DeterministicFakeProvider,
    ExternalProcessProvider,
    OpenAICompatibleProvider,
    ProviderRouter,
)
from workspace.protocol import FACT_CONTRACT


class ProviderTests(unittest.TestCase):
    def test_fake_provider_validates_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({"facts": {"facts": []}})
            response = provider.call_json(
                purpose="facts",
                system_prompt="x",
                user_payload={},
                response_contract=FACT_CONTRACT,
                call_dir=Path(temp),
            )
            self.assertEqual(response.payload, {"facts": []})

    def test_fake_provider_rejects_unexpected_key(self):
        with tempfile.TemporaryDirectory() as temp:
            provider = DeterministicFakeProvider({"facts": {"facts": [], "extra": True}})
            with self.assertRaises(ProviderProtocolError):
                provider.call_json(
                    purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=Path(temp)
                )

    def test_external_process_provider_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            script = root / "provider.py"
            script.write_text(textwrap.dedent("""
                import json, sys
                request, response = sys.argv[1:3]
                payload = json.load(open(request, encoding='utf-8'))
                json.dump({'model':'fixture','payload':{'facts':[]}}, open(response,'w',encoding='utf-8'))
            """))
            provider = ExternalProcessProvider("fixture", [sys.executable, str(script), "{request}", "{response}"], "fixture")
            result = provider.call_json(
                purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=root / "call"
            )
            self.assertEqual(result.actual_model, "fixture")
            self.assertEqual(result.payload, {"facts": []})

    def test_external_process_missing_response_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            script = root / "provider.py"
            script.write_text("pass\n")
            provider = ExternalProcessProvider("fixture", [sys.executable, str(script), "{request}", "{response}"], "fixture")
            with self.assertRaises(ProviderProtocolError):
                provider.call_json(
                    purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=root / "call"
                )

    def test_external_process_requires_request_and_response_placeholders(self):
        with self.assertRaises(ProviderUnavailable):
            ExternalProcessProvider("fixture", [sys.executable, "provider.py", "{request}"], "fixture")

    def test_router_falls_back_after_quota(self):
        class QuotaProvider:
            provider_id = "quota"
            def call_json(self, **kwargs):
                raise ProviderQuota("quota")
        good = DeterministicFakeProvider({"facts": {"facts": []}})
        good.provider_id = "good"
        router = ProviderRouter([QuotaProvider(), good], {"facts": ["quota", "good"]})
        with tempfile.TemporaryDirectory() as temp:
            result = router.call_json(
                purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=Path(temp)
            )
        self.assertEqual(result.provider_id, "good")

    def test_router_reports_all_quota(self):
        class QuotaProvider:
            def __init__(self, provider_id): self.provider_id = provider_id
            def call_json(self, **kwargs): raise ProviderQuota("quota")
        router = ProviderRouter([QuotaProvider("a"), QuotaProvider("b")], {"facts": ["a", "b"]})
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ProviderQuota):
            router.call_json(purpose="facts", system_prompt="x", user_payload={}, response_contract=FACT_CONTRACT, call_dir=Path(temp))


    def test_cloud_provider_blocks_sensitive_high_risk_payload(self):
        provider = OpenAICompatibleProvider(
            "cloud", "http://127.0.0.1:9", "MISSING_KEY", {"implementation":"m"}, high_risk_allowed=True
        )
        import os
        os.environ["MISSING_KEY"] = "not-used"
        try:
            with tempfile.TemporaryDirectory() as temp, self.assertRaises(ProviderUnavailable):
                provider.call_json(
                    purpose="implementation", system_prompt="x",
                    user_payload={"text": 'api_key = "SUPERSECRETVALUE"'},
                    response_contract={"required":[], "allowed":[]}, call_dir=Path(temp)
                )
        finally:
            os.environ.pop("MISSING_KEY", None)

    def test_actual_model_allowlist_blocks_downgrade(self):
        provider = OpenAICompatibleProvider(
            "x", "http://localhost", "KEY", {"default": "strong"}, {"decision": ["strong-*"]}
        )
        with self.assertRaises(ProviderProtocolError):
            provider._check_actual_model("decision", "weak-model")


class EvidenceTests(unittest.TestCase):
    def _profile_request(self, root: Path, **request_overrides):
        profile = ProjectProfile(
            project_id="p",
            project_root=str(root),
            project_type="generic-git",
            source_roots=["src"],
            document_paths=[],
            include_extensions=[".kt", ".txt"],
            exclude_globs=["00_REFERENCE/**"],
        )
        values = dict(
            task_id="t",
            project_id="p",
            goal="scanner metadata UI",
            requested_roles=["scanner", "ui"],
            forbidden_scope=["secret"],
            success_criteria=["works"],
        )
        values.update(request_overrides)
        request = TaskRequest(**values)
        return profile, request

    def test_inventory_stays_inside_configured_roots(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("class Scanner\n")
            (root / "00_REFERENCE").mkdir()
            (root / "00_REFERENCE" / "Huge.kt").write_text("class Huge\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            paths = [item.relative_path for item in collector.build_inventory()]
            self.assertIn("src/Scanner.kt", paths)
            self.assertNotIn("00_REFERENCE/Huge.kt", paths)

    def test_complete_selection_adds_missing_role(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("class Scanner\n")
            (root / "src" / "PlayerScreen.kt").write_text("class PlayerScreen\n")
            profile, request = self._profile_request(root)
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            scanner = next(item for item in records if item.role == "scanner")
            manifest = collector.complete_selection([scanner.key])
            roles = {item.role for item in manifest.selected}
            self.assertEqual(roles, {"scanner", "ui"})

    def test_unknown_selected_key_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("class Scanner\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            collector.build_inventory()
            with self.assertRaises(ProviderProtocolError):
                collector.complete_selection(["missing"])

    def test_large_evidence_blocks_without_truncation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("x" * 2000)
            profile, request = self._profile_request(root, requested_roles=["scanner"], max_selected_bytes=100)
            collector = EvidenceCollector(profile, request, root / "task")
            records = collector.build_inventory()
            with self.assertRaises(EvidenceError):
                collector.complete_selection([records[0].key])

    def test_complete_file_is_chunked_sequentially(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("\n".join(f"line {i}" for i in range(100)) + "\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            chunks = collector.chunks_for(manifest.selected[0], chunk_bytes=80)
            records = [record.record_number for chunk in chunks for record in chunk.records]
            self.assertEqual(records, list(range(1, 101)))
            self.assertGreater(len(chunks), 1)

    def test_fact_range_validation_rejects_out_of_range(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "src").mkdir()
            (root / "src" / "Scanner.kt").write_text("one\ntwo\n")
            profile, request = self._profile_request(root, requested_roles=["scanner"])
            collector = EvidenceCollector(profile, request, root / "task")
            item = collector.build_inventory()[0]
            manifest = collector.complete_selection([item.key])
            chunks = collector.chunks_for(manifest.selected[0])
            with self.assertRaises(ProviderProtocolError):
                collector.validate_facts(manifest.selected[0], chunks, [{"start_record": 9, "end_record": 9, "claim": "bad"}])


if __name__ == "__main__":
    unittest.main()
