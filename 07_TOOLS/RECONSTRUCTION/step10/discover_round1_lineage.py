from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BRANCH = "organized-history-v1"
USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))
MANIFEST = REPO / "00_INDEX" / "STEP10_R1_DISCOVERY.json"
RECEIPT = REPO / "00_INDEX" / "STEP10_R1_DISCOVERY_RECEIPT.json"
LOCAL_DIR = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP10_R1_DISCOVERY"
LOCAL_REPORT = LOCAL_DIR / "LOCAL_REPORT.json"

ROOTS = {
    "DOWNLOADS": USERPROFILE / "Downloads",
    "DOCUMENTS": USERPROFILE / "Documents",
    "DESKTOP": USERPROFILE / "Desktop",
}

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
    try:
        rp = path.resolve()
    except OSError:
        rp = path
    for label, root in ROOTS.items():
        try:
            rp.relative_to(root.resolve())
            return label
        except (ValueError, OSError):
            pass
    return "OTHER"

def prepare() -> None:
    if git("status", "--porcelain"):
        fail("local repository has uncommitted changes")
    git("fetch", "origin")
    if git("rev-parse", "--abbrev-ref", "HEAD") != BRANCH:
        git("switch", BRANCH)
    git("merge", "--ff-only", "origin/" + BRANCH)

def relevant(name: str) -> bool:
    upper = name.upper()
    if "ECHO_FACTORY_EQUIPMENT_R1" in upper:
        return True
    if upper.startswith("BASELINE_R1_4_"):
        return True
    if "LATEST_R1" in upper:
        return True
    if "RETURN_TO_CHATGPT" in upper and "R1" in upper:
        return True
    if "R1" in upper and ("RESULT" in upper or "EVIDENCE" in upper or "BASELINE" in upper):
        return True
    return False

def main() -> int:
    prepare()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    expected = manifest["expected_packages"]

    exact_hits = {name: [] for name in expected}
    related = []

    for label, root in ROOTS.items():
        if not root.exists():
            continue
        for base, dirnames, filenames in os.walk(root):
            basep = Path(base)
            for name in dirnames:
                p = basep / name
                if name == Path(name).name and relevant(name):
                    related.append(p)
            for name in filenames:
                p = basep / name
                if name in exact_hits:
                    exact_hits[name].append(p)
                if relevant(name):
                    related.append(p)

    local = {
        "schema":"workspace-step10-r1-local-discovery-1",
        "roots":{k:str(v) for k,v in ROOTS.items()},
        "expected_packages":{},
        "related_candidates":sorted({str(p) for p in related}),
    }

    public = {
        "schema":"workspace-step10-r1-discovery-receipt-1",
        "status":"IN_PROGRESS",
        "branch":BRANCH,
        "artifact_bytes_imported":False,
        "expected_packages":{},
        "related_candidates":[],
    }

    found = 0
    for name in expected:
        hits = exact_hits[name]
        if hits:
            found += 1
        local["expected_packages"][name] = [str(p) for p in hits]
        copies = []
        for p in hits:
            copies.append({
                "basename":p.name,
                "source_root":root_label(p),
                "size_bytes":p.stat().st_size,
                "sha256":sha256_file(p),
            })
        public["expected_packages"][name] = {
            "found_count":len(hits),
            "copies":copies,
        }

    seen = set()
    for p in related:
        key = (p.name, root_label(p), "directory" if p.is_dir() else "file")
        if key in seen:
            continue
        seen.add(key)
        item = {
            "basename":p.name,
            "source_root":root_label(p),
            "kind":"directory" if p.is_dir() else "file",
        }
        if p.is_file():
            item["size_bytes"] = p.stat().st_size
            item["sha256"] = sha256_file(p)
        public["related_candidates"].append(item)

    public["related_candidates"].sort(key=lambda x:(x["basename"].lower(),x["source_root"],x["kind"]))
    public["expected_package_count"] = len(expected)
    public["expected_package_names_found"] = found
    public["status"] = "PASS" if found == len(expected) else "PARTIAL"

    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    LOCAL_REPORT.write_text(json.dumps(local,indent=2)+"\n",encoding="utf-8")
    RECEIPT.write_text(json.dumps(public,indent=2)+"\n",encoding="utf-8")

    allowed = RECEIPT.relative_to(REPO).as_posix()
    changed = git("status","--porcelain=v1").splitlines()
    unexpected = []
    for line in changed:
        path = line[3:].replace("\\","/")
        if path != allowed:
            unexpected.append(path)
    if unexpected:
        fail("unexpected repository changes: " + repr(unexpected))

    git("add","--",allowed)
    git("commit","-m","Record Step 10 Round-1 artifact discovery")
    commit = git("rev-parse","HEAD")
    git("push","origin","HEAD:"+BRANCH)
    git("fetch","origin",BRANCH)
    if git("rev-parse","origin/"+BRANCH) != commit:
        fail("remote verification failed")

    print()
    print("STEP10_R1_DISCOVERY=" + public["status"])
    print("EXPECTED_PACKAGES_FOUND=" + str(found) + "/" + str(len(expected)))
    print("RELATED_CANDIDATES=" + str(len(public["related_candidates"])))
    print("ARTIFACT_BYTES_IMPORTED=FALSE")
    print("DISCOVERY_COMMIT=" + commit)
    print("LOCAL_REPORT=" + str(LOCAL_REPORT))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
