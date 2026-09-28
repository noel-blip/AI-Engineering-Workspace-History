from __future__ import annotations
import ast
import pathlib
import re
import sys

root = pathlib.Path(__file__).resolve().parent
required = [
    root / "factory_hybrid_v3.py",
    root / "RUN_FACTORY_HYBRID_V3.cmd",
    root / "vendor" / "clawd" / "src" / "context_system" / "microcompact.py",
    root / "vendor" / "clawd" / "src" / "token_estimation.py",
    root / "vendor" / "ecc" / "verification-loop.SKILL.md",
    root / "vendor" / "ecc" / "strategic-compact.SKILL.md",
]
missing = [str(x) for x in required if not x.is_file()]
if missing:
    print("SELFTEST FAIL missing:", missing)
    raise SystemExit(1)
for p in [root / "factory_hybrid_v3.py", root / "SELFTEST.py", root / "vendor" / "clawd" / "src" / "context_system" / "microcompact.py", root / "vendor" / "clawd" / "src" / "token_estimation.py"]:
    ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
main = (root / "factory_hybrid_v3.py").read_text(encoding="utf-8")
for bad in ["powershell.exe", "pwsh.exe"]:
    if bad.lower() in main.lower():
        print("SELFTEST FAIL forbidden executable token:", bad)
        raise SystemExit(1)
if re.search(r"subprocess\.(?:run|Popen)\([^\n]*shell\s*=\s*True", main):
    print("SELFTEST FAIL shell=True subprocess usage")
    raise SystemExit(1)
cmd = (root / "RUN_FACTORY_HYBRID_V3.cmd").read_text(encoding="utf-8")
if "powershell" in cmd.lower():
    print("SELFTEST FAIL PowerShell in CMD launcher")
    raise SystemExit(1)
print("PACKAGE_SELF_TEST: PASS")
