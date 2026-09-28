import tempfile
import unittest
from pathlib import Path

from qualifier.console import OperatorConsole
from qualifier.engine import QualifierEngine
from qualifier.state import StateStore


class ProvenanceTests(unittest.TestCase):
    def test_resume_rejects_changed_qualifier_package(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            pkg = base / "pkg"; pkg.mkdir()
            (pkg / "config").mkdir()
            (pkg / "config" / "profiles.json").write_text("{}", encoding="utf-8")
            (pkg / "config" / "candidates.json").write_text("{}", encoding="utf-8")
            (pkg / "VERSION").write_text("test", encoding="utf-8")
            run = base / "run"; run.mkdir()
            store = StateStore(run / "LIVE_STATUS.json"); state = store.create("run")
            engine = QualifierEngine(pkg, run, store, state, OperatorConsole())
            engine.prepare_provenance()
            (pkg / "changed.txt").write_text("changed", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                engine.prepare_provenance()


if __name__ == "__main__":
    unittest.main()
