from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

module_path = Path(__file__).with_name("apply_v4_0_2_exact_hotfix.py")
spec = importlib.util.spec_from_file_location("v402_hotfix", module_path)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

checks = module.run_targeted_acceptance()
assert len(checks) == 5
assert module.OLD_BLOCK.count('elif answer == "SKIP":') == 1
assert module.NEW_BLOCK.count('elif answer == "SKIP":') == 1
print("v4.0.2 PACKAGE ACCEPTANCE: PASS")
