import json
import subprocess
import sys
import unittest
from pathlib import Path


class WorkloadTests(unittest.TestCase):
    def test_engineering_workload_runs(self):
        root = Path(__file__).resolve().parents[1]
        p = subprocess.run([sys.executable, str(root / "tools" / "engineering_workload.py"), "--seconds", "0.2", "--files", "8"], capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0)
        obj = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertEqual(obj["status"], "WORKLOAD_OK")
        self.assertGreaterEqual(obj["cycles"], 1)


if __name__ == "__main__":
    unittest.main()
