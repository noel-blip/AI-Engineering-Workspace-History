from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

module_path = Path(__file__).with_name("apply_v4_0_5_exact_decision_hotfix.py")
spec = importlib.util.spec_from_file_location("v405_hotfix", module_path)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

fixture = (
    "import json\n\n"
    "class Demo:\n"
    "    def repair(self):\n"
    "        deterministic_errors = []\n"
    "        package = {}\n"
    "        records = []\n"
    "        goal = ''\n"
    "        if True:\n"
    + module.OLD_REPAIR_INSERTION
    + "                goal,\n"
      "            )\n"
      "            self._run_bounded_structured_request(stage=\"decision_repair\")\n\n"
      "    def stage_b(self):\n"
      "        can_resume_stage_b = True\n"
      "        saved_stage_b = {}\n"
      "        records = []\n"
      "        goal = ''\n"
      "        checkpoint = {}\n"
    + module.OLD_RESUME_BLOCK
)

patched = module.patch_source(fixture)
ast.parse(patched)
checks = module.targeted_acceptance(patched)
assert len(checks) == 5
print("v4.0.5 PACKAGE ACCEPTANCE: PASS")


assert "validation_candidate = json.loads(json.dumps(package))" in patched
assert "validation_candidate, records, goal," in patched
assert "self._last_decision_package = package" in patched
assert "return package" in patched
print("v4.0.5 RESUME NONMUTATION REGRESSION: PASS")
