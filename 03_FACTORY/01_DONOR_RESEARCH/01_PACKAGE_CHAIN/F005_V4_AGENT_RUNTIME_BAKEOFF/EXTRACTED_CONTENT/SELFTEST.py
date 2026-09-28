from __future__ import annotations
import hashlib, json, py_compile, sys
from pathlib import Path

root = Path(__file__).resolve().parent
manifest = json.loads((root / "MANIFEST.json").read_text(encoding="utf-8"))
errors = []
for rel, expected in manifest["files"].items():
    p = root / rel
    if not p.is_file():
        errors.append(f"missing:{rel}")
        continue
    got = hashlib.sha256(p.read_bytes()).hexdigest()
    if got != expected:
        errors.append(f"hash:{rel}:{got}")
try:
    py_compile.compile(str(root / "factory_v4_agent_bakeoff.py"), doraise=True)
except Exception as e:
    errors.append(f"compile:{e}")
launcher = (root / "RUN_FACTORY_V4_AGENT_BAKEOFF.cmd").read_text(encoding="ascii")
if "powershell" in launcher.lower():
    errors.append("launcher invokes PowerShell")
script = (root / "factory_v4_agent_bakeoff.py").read_text(encoding="utf-8")
if "shell=True" in script.replace(" ", ""):
    errors.append("shell=True found")
if errors:
    print("PACKAGE_SELF_TEST: FAIL")
    for e in errors:
        print(e)
    raise SystemExit(1)
print("PACKAGE_SELF_TEST: PASS")
print("MANIFEST_FILES:", len(manifest["files"]))
