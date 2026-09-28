from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BRANCH = "organized-history-v1"
USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))
MANIFEST = REPO / "00_INDEX" / "STEP10C_R1_PROVENANCE_RESOLUTION.json"
OUTPUT = REPO / "00_INDEX" / "STEP10_R1_PROVENANCE_RECEIPT.json"
LOCAL_DIR = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP10_R1_PROVENANCE"
LOCAL_REPORT = LOCAL_DIR / "LOCAL_REPORT.json"

ROOTS = {
    "DOWNLOADS": USERPROFILE / "Downloads",
    "DOCUMENTS": USERPROFILE / "Documents",
    "DESKTOP": USERPROFILE / "Desktop",
}

SIGNALS = (
    "GOAL_ACHIEVED", "PASS", "FAIL", "FAILED", "BLOCKED", "VERDICT",
    "STATUS", "QUALIFIED", "CERTIF", "MODEL", "TIMEOUT", "LATENCY",
    "TOOL", "VISION", "QWEN", "GEMMA", "MINISTRAL", "ROUND1",
    "HARNESS", "ROLE", "PROVENANCE", "RESULT"
)

ABS_PATH = re.compile(r"(?i)\b[A-Z]:\\[^\r\n]*")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
USER_ID = re.compile(r"\b91939\b")
TOKENISH = re.compile(r"(?i)(api[_-]?key|token|password|secret|authorization|bearer)\s*[:=]\s*\S+")


def fail(msg: str) -> None:
    print("BLOCKED: " + msg)
    raise SystemExit(2)


def git(*args: str, check: bool = True) -> str:
    p = subprocess.run(
        ["git", "-C", str(REPO), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    if check and p.returncode != 0:
        fail("git " + " ".join(args) + " failed: " + p.stderr.strip())
    return p.stdout.strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def root_label(path: Path) -> str:
    rp = path.resolve()
    for label, root in ROOTS.items():
        try:
            rp.relative_to(root.resolve())
            return label
        except ValueError:
            pass
    return "OTHER"


def find_all(basename: str) -> list[Path]:
    hits = {}
    for root in ROOTS.values():
        if not root.exists():
            continue
        for base, _dirs, files in os.walk(root):
            if basename not in files:
                continue
            p = Path(base) / basename
            hits[str(p.resolve()).lower()] = p
    return sorted(hits.values(), key=lambda p: str(p).lower())


def sanitize(line: str) -> str | None:
    if TOKENISH.search(line):
        return None
    line = ABS_PATH.sub("<LOCAL_PATH>", line)
    line = EMAIL.sub("<EMAIL>", line)
    line = USER_ID.sub("<USER>", line).strip()
    if not line or len(line) > 700:
        return None
    return line


def evidence_lines(text: str, limit: int = 180) -> list[str]:
    out = []
    seen = set()
    for raw in text.splitlines():
        if not any(sig in raw.upper() for sig in SIGNALS):
            continue
        line = sanitize(raw)
        if line is None or line in seen:
            continue
        seen.add(line)
        out.append(line)
        if len(out) >= limit:
            break
    return out


def inspect_zip(path: Path) -> dict:
    result = {
        "basename": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "zip_test": "NOT_RUN",
        "entry_count": 0,
        "evidence_files": [],
    }
    try:
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            result["zip_test"] = "PASS" if bad is None else "FAIL:" + str(bad)
            result["entry_count"] = len(zf.infolist())
            for info in zf.infolist():
                if info.is_dir() or info.file_size > 5 * 1024 * 1024:
                    continue
                ext = Path(info.filename).suffix.lower()
                if ext not in {".txt",".md",".json",".log",".csv",".yaml",".yml"}:
                    continue
                data = zf.read(info.filename)
                text = data.decode("utf-8", errors="replace")
                lines = evidence_lines(text)
                if not lines:
                    continue
                if not (
                    "FINAL" in info.filename.upper()
                    or "SUMMARY" in info.filename.upper()
                    or "REPORT" in info.filename.upper()
                    or "STATUS" in info.filename.upper()
                    or "RESULT" in info.filename.upper()
                ):
                    continue
                result["evidence_files"].append({
                    "name":info.filename,
                    "size_bytes":len(data),
                    "sha256":hashlib.sha256(data).hexdigest(),
                    "evidence_lines":lines,
                })
                if len(result["evidence_files"]) >= 40:
                    break
    except zipfile.BadZipFile:
        result["zip_test"] = "FAIL:BAD_ZIP"
    return result


def prepare() -> None:
    if git("status","--porcelain"):
        fail("local repository has uncommitted changes")
    git("fetch","origin")
    if git("rev-parse","--abbrev-ref","HEAD") != BRANCH:
        git("switch",BRANCH)
    git("merge","--ff-only","origin/"+BRANCH)


def main() -> int:
    prepare()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    audit_hits = find_all(manifest["baseline_audit"])
    if not audit_hits:
        fail("R1 baseline audit was not found")

    hashes = [(p, sha256_file(p)) for p in audit_hits]
    distinct = sorted({h for _p,h in hashes})
    if len(distinct) != 1:
        fail("R1_BASELINE_AUDIT.md preserved copies differ; manual provenance classification required")

    original_hits = find_all(manifest["original_r1_result_archive"])
    if not original_hits:
        original = {
            "status":"NOT_FOUND",
            "expected_basename":manifest["original_r1_result_archive"],
        }
    else:
        original_hashes = [(p,sha256_file(p)) for p in original_hits]
        original_distinct = sorted({h for _p,h in original_hashes})
        if len(original_distinct) != 1:
            fail("original R1 result archive has differing duplicate copies")
        inspected = inspect_zip(original_hits[0])
        if inspected["zip_test"] != "PASS":
            fail("original R1 result archive failed ZIP integrity")
        original = {
            "status":"FOUND_VERIFIED",
            "preserved_copy_count":len(original_hits),
            "all_copies_byte_identical":True,
            "source_roots":sorted({root_label(p) for p in original_hits}),
            **inspected,
        }

    public = {
        "schema":"workspace-step10-r1-provenance-receipt-1",
        "status":"PASS",
        "artifact_bytes_imported":False,
        "baseline_audit":{
            "basename":manifest["baseline_audit"],
            "preserved_copy_count":len(audit_hits),
            "all_copies_byte_identical":True,
            "sha256":distinct[0],
            "source_roots":sorted({root_label(p) for p in audit_hits}),
        },
        "original_r1_result":original,
    }

    LOCAL_DIR.mkdir(parents=True,exist_ok=True)
    LOCAL_REPORT.write_text(json.dumps({
        "baseline_audit_paths":[str(p) for p in audit_hits],
        "original_r1_result_paths":[str(p) for p in original_hits],
    },indent=2)+"\n",encoding="utf-8")

    OUTPUT.write_text(json.dumps(public,indent=2)+"\n",encoding="utf-8")

    allowed=OUTPUT.relative_to(REPO).as_posix()
    changed=git("status","--porcelain=v1").splitlines()
    unexpected=[]
    for line in changed:
        path=line[3:].replace("\\","/")
        if path != allowed:
            unexpected.append(path)
    if unexpected:
        fail("unexpected repository changes: "+repr(unexpected))

    git("add","--",allowed)
    git("commit","-m","Resolve Step 10 Round-1 provenance")
    commit=git("rev-parse","HEAD")
    git("push","origin","HEAD:"+BRANCH)
    git("fetch","origin",BRANCH)
    if git("rev-parse","origin/"+BRANCH) != commit:
        fail("remote verification failed")

    print()
    print("STEP10C_R1_PROVENANCE=PASS")
    print("BASELINE_AUDIT_COPIES="+str(len(audit_hits)))
    print("BASELINE_AUDIT_IDENTICAL=TRUE")
    print("ORIGINAL_R1_RESULT="+original["status"])
    print("ARTIFACT_BYTES_IMPORTED=FALSE")
    print("PROVENANCE_COMMIT="+commit)
    print("LOCAL_REPORT="+str(LOCAL_REPORT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
