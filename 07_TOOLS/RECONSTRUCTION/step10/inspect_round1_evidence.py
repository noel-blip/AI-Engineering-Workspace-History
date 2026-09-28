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
MANIFEST = REPO / "00_INDEX" / "STEP10B_R1_EVIDENCE_INSPECTION.json"
DISCOVERY = REPO / "00_INDEX" / "STEP10_R1_DISCOVERY_RECEIPT.json"
LOCAL_DISCOVERY = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP10_R1_DISCOVERY" / "LOCAL_REPORT.json"
PUBLIC_INDEX = REPO / "00_INDEX" / "STEP10_R1_EVIDENCE_INDEX.json"
LOCAL_DIR = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP10_R1_EVIDENCE"
LOCAL_REPORT = LOCAL_DIR / "LOCAL_REPORT.json"

TEXT_EXTENSIONS = {
    ".txt", ".md", ".json", ".log", ".csv", ".yaml", ".yml", ".toml", ".ini", ".cfg"
}

SIGNALS = (
    "GOAL_ACHIEVED", "PASS", "FAIL", "FAILED", "BLOCKED", "QUALIFIED",
    "DISQUALIFIED", "VERDICT", "STATUS", "RESULT", "ROLE", "SCOUT",
    "INVESTIGATOR", "IMPLEMENTER", "REVIEWER", "VISION", "FALLBACK",
    "QWEN", "GEMMA", "MINISTRAL", "MODEL", "TIMEOUT", "LATENCY",
    "RUNTIME", "PRODUCTION", "BASELINE", "CERTIF", "CONTRACT"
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


def sanitize(line: str) -> str | None:
    if TOKENISH.search(line):
        return None
    line = ABS_PATH.sub("<LOCAL_PATH>", line)
    line = EMAIL.sub("<EMAIL>", line)
    line = USER_ID.sub("<USER>", line)
    line = line.strip()
    if not line or len(line) > 700:
        return None
    return line


def evidence_lines(text: str, limit: int = 120) -> list[str]:
    out = []
    seen = set()
    for raw in text.splitlines():
        upper = raw.upper()
        if not any(sig in upper for sig in SIGNALS):
            continue
        line = sanitize(raw)
        if line is None or line in seen:
            continue
        seen.add(line)
        out.append(line)
        if len(out) >= limit:
            break
    return out


def inspect_text_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    return {
        "basename": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "evidence_lines": evidence_lines(text),
    }


def inspect_zip(path: Path) -> dict:
    result = {
        "basename": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "zip_test": "NOT_RUN",
        "entry_count": 0,
        "entries": [],
        "evidence_files": [],
    }
    try:
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            result["zip_test"] = "PASS" if bad is None else "FAIL:" + str(bad)
            for info in zf.infolist():
                if info.is_dir():
                    result["entries"].append({
                        "name": info.filename,
                        "kind": "directory",
                        "size_bytes": 0,
                    })
                    continue
                data = zf.read(info.filename)
                item = {
                    "name": info.filename,
                    "kind": "file",
                    "size_bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "crc32": format(info.CRC, "08x"),
                }
                result["entries"].append(item)
                ext = Path(info.filename).suffix.lower()
                if ext in TEXT_EXTENSIONS and len(data) <= 5 * 1024 * 1024:
                    text = data.decode("utf-8", errors="replace")
                    lines = evidence_lines(text)
                    if lines:
                        result["evidence_files"].append({
                            "name": info.filename,
                            "size_bytes": len(data),
                            "sha256": item["sha256"],
                            "evidence_lines": lines,
                        })
            result["entry_count"] = len(result["entries"])
    except zipfile.BadZipFile:
        result["zip_test"] = "FAIL:BAD_ZIP"
    return result


def prepare() -> None:
    if git("status", "--porcelain"):
        fail("local repository has uncommitted changes")
    git("fetch", "origin")
    if git("rev-parse", "--abbrev-ref", "HEAD") != BRANCH:
        git("switch", BRANCH)
    git("merge", "--ff-only", "origin/" + BRANCH)
    if git("status", "--porcelain"):
        fail("worktree dirty after branch preparation")


def unique_existing(paths: list[str], basename: str) -> list[Path]:
    seen = {}
    for raw in paths:
        p = Path(raw)
        if p.name != basename or not p.exists():
            continue
        try:
            key = str(p.resolve()).lower()
        except OSError:
            key = str(p.absolute()).lower()
        seen[key] = p
    return sorted(seen.values(), key=lambda p: str(p).lower())


def find_all_under_roots(basename: str) -> list[Path]:
    hits = []
    roots = [
        USERPROFILE / "Downloads",
        USERPROFILE / "Documents",
        USERPROFILE / "Desktop",
    ]
    for root in roots:
        if not root.exists():
            continue
        for base, _dirs, files in os.walk(root):
            if basename in files:
                hits.append(Path(base) / basename)
    unique = {}
    for p in hits:
        try:
            key = str(p.resolve()).lower()
        except OSError:
            key = str(p.absolute()).lower()
        unique[key] = p
    return sorted(unique.values(), key=lambda p: str(p).lower())


def main() -> int:
    prepare()
    if not LOCAL_DISCOVERY.exists():
        fail("local Step-10 discovery report is missing")

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    discovery = json.loads(DISCOVERY.read_text(encoding="utf-8"))
    local = json.loads(LOCAL_DISCOVERY.read_text(encoding="utf-8"))

    if discovery.get("status") != "PASS":
        fail("Step-10 discovery receipt is not PASS")

    related = local.get("related_candidates", [])
    public = {
        "schema":"workspace-step10-r1-evidence-index-1",
        "status":"IN_PROGRESS",
        "branch":BRANCH,
        "artifact_bytes_imported":False,
        "result_pairs":{},
        "baselines":{},
        "baseline_audit":None,
        "generic_return_candidates":[],
        "original_r1_result_status":"UNRESOLVED",
    }
    local_out = {"schema":"workspace-step10-r1-local-evidence-1","paths":{}}

    all_pairs = True
    all_integrity = True

    for label, zip_name, txt_name in manifest["result_pairs"]:
        zips = unique_existing(related, zip_name)
        txts = unique_existing(related, txt_name)
        if len(zips) != 1 or len(txts) != 1:
            all_pairs = False

        zip_info = inspect_zip(zips[0]) if len(zips) == 1 else None
        txt_info = inspect_text_file(txts[0]) if len(txts) == 1 else None
        if zip_info is not None and zip_info["zip_test"] != "PASS":
            all_integrity = False

        public["result_pairs"][label] = {
            "zip_present_exactly_once":len(zips) == 1,
            "txt_present_exactly_once":len(txts) == 1,
            "zip":zip_info,
            "txt":txt_info,
        }
        local_out["paths"][label] = {
            "zip":[str(p) for p in zips],
            "txt":[str(p) for p in txts],
        }

    for name in manifest["baselines"]:
        hits = unique_existing(related, name)
        if len(hits) != 1:
            # Discovery may have found the baseline while the local report
            # contains an alias; fall back to an exact basename search.
            hits = find_all_under_roots(name)
        if len(hits) != 1:
            all_pairs = False
            public["baselines"][name] = {"present_exactly_once":False,"copies":len(hits)}
            local_out["paths"][name] = [str(p) for p in hits]
            continue
        info = inspect_zip(hits[0])
        if info["zip_test"] != "PASS":
            all_integrity = False
        # Baselines are indexed structurally; verdict excerpts are not used to
        # classify them as releases.
        info["evidence_files"] = []
        public["baselines"][name] = {
            "present_exactly_once":True,
            "zip":info,
        }
        local_out["paths"][name] = [str(hits[0])]

    audit_hits = unique_existing(related, manifest["baseline_audit"])
    if len(audit_hits) != 1:
        audit_hits = find_all_under_roots(manifest["baseline_audit"])
    if len(audit_hits) == 1:
        public["baseline_audit"] = inspect_text_file(audit_hits[0])
        local_out["paths"]["baseline_audit"] = [str(audit_hits[0])]
    else:
        all_pairs = False
        public["baseline_audit"] = {"present_exactly_once":False,"copies":len(audit_hits)}
        local_out["paths"]["baseline_audit"] = [str(p) for p in audit_hits]

    # Probe generic return bundles because the original R1 run may have used a
    # generic filename. Only candidates whose entry/evidence names or bounded
    # evidence lines mention R1 / qualifier / model roles are retained.
    generic = find_all_under_roots(manifest["generic_return_probe"])
    for p in generic:
        info = inspect_zip(p)
        searchable = json.dumps({
            "entries":[e["name"] for e in info["entries"]],
            "evidence":info["evidence_files"],
        }).upper()
        if any(token in searchable for token in ("R1", "QUALIFIER", "LOCAL_BRAIN", "SCOUT", "IMPLEMENTER", "REVIEWER")):
            public["generic_return_candidates"].append(info)
            local_out["paths"].setdefault("generic_return_candidates",[]).append(str(p))

    if public["generic_return_candidates"]:
        public["original_r1_result_status"] = "GENERIC_CANDIDATE_FOUND"

    public["verification"] = {
        "all_r1_1_through_r1_5_result_pairs_present":all_pairs,
        "all_inspected_zip_integrity_tests_pass":all_integrity,
    }
    if all_pairs and all_integrity:
        public["status"] = "PASS"

    payload = json.dumps(public, indent=2, ensure_ascii=False) + "\n"
    if "C:\\\\Users\\\\" in payload or "91939" in payload:
        fail("public evidence index contains a local path/user identifier")

    PUBLIC_INDEX.write_text(payload, encoding="utf-8")
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    LOCAL_REPORT.write_text(json.dumps(local_out,indent=2)+"\n",encoding="utf-8")

    allowed = PUBLIC_INDEX.relative_to(REPO).as_posix()
    changed = git("status","--porcelain=v1").splitlines()
    unexpected = []
    for line in changed:
        path = line[3:].replace("\\","/")
        if path != allowed:
            unexpected.append(path)
    if unexpected:
        fail("unexpected repository changes: " + repr(unexpected))

    git("add","--",allowed)
    git("commit","-m","Index Step 10 Round-1 result evidence")
    commit = git("rev-parse","HEAD")
    git("push","origin","HEAD:"+BRANCH)
    git("fetch","origin",BRANCH)
    if git("rev-parse","origin/"+BRANCH) != commit:
        fail("remote verification failed")

    print()
    print("STEP10B_R1_EVIDENCE_INDEX=" + public["status"])
    print("RESULT_PAIRS_INDEXED=" + str(len(public["result_pairs"])) + "/5")
    print("BASELINES_INDEXED=" + str(len(public["baselines"])) + "/3")
    print("GENERIC_R1_RETURN_CANDIDATES=" + str(len(public["generic_return_candidates"])))
    print("ARTIFACT_BYTES_IMPORTED=FALSE")
    print("EVIDENCE_COMMIT=" + commit)
    print("LOCAL_REPORT=" + str(LOCAL_REPORT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
