from __future__ import annotations
import ast, hashlib, json, pathlib, re
ROOT=pathlib.Path(__file__).resolve().parent
runner=ROOT/'factory_v4_1_closure.py'; cmd=ROOT/'RUN_FACTORY_V4_1.cmd'; manifest=ROOT/'MANIFEST.json'
assert runner.is_file() and cmd.is_file() and manifest.is_file()
text=runner.read_text(encoding='utf-8'); ast.parse(text)
assert 'shell=True' not in text
assert re.search(r'\bpowershell(?:\.exe)?\b', text, re.I) is None
ct=cmd.read_text(encoding='ascii')
assert re.search(r'\bpowershell(?:\.exe)?\b', ct, re.I) is None
assert 'RETURN_TO_CHATGPT_FACTORY_V4_1.zip' in text
assert 'RUNTIME_PASS_PRESERVED_EVIDENCE' in text
assert 'RUNTIME_PASS_WITH_LOCAL_PROVIDER_ADAPTER' in text
assert 'EVIDENCE_MANIFEST.json' in text and '.sha256' in text
m=json.loads(manifest.read_text(encoding='utf-8'))
for name,rec in m['files'].items():
 p=ROOT/name
 assert p.is_file(), name
 assert hashlib.sha256(p.read_bytes()).hexdigest()==rec['sha256'], name
print('V4_1_PACKAGE_SELFTEST: PASS')
