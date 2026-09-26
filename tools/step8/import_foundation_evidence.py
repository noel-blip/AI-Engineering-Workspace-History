from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

REPO = Path(__file__).resolve().parents[2]
MANIFEST = REPO / "00_INDEX" / "STEP8_FOUNDATION_EVIDENCE_IMPORT.json"
RECEIPT = REPO / "00_INDEX" / "STEP8_FOUNDATION_EVIDENCE_IMPORT_RECEIPT.json"
BRANCH = "organized-history-v1"


def die(msg: str) -> None:
    print(f"BLOCKED: {msg}")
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
        die(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout.strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(root: Path) -> dict:
    if not root.is_dir():
        die(f"missing source tree: {root}")
    dirs = []
    files = []
    total = 0
    for base, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        basep = Path(base)
        for name in dirnames:
            p = basep / name
            dirs.append(["D", p.relative_to(root).as_posix()])
        for name in filenames:
            p = basep / name
            if p.is_symlink():
                die(f"symlink not allowed: {p}")
            rel = p.relative_to(root).as_posix()
            size = p.stat().st_size
            total += size
            files.append(["F", rel, size, sha256(p)])
    dirs.sort(key=lambda x: x[1])
    files.sort(key=lambda x: x[1])
    payload = json.dumps(dirs + files, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {
        "file_count": len(files),
        "byte_count": total,
        "directory_count": len(dirs),
        "tree_sha256": hashlib.sha256(payload).hexdigest(),
    }


def verify(label: str, root: Path, spec: dict) -> dict:
    got = fingerprint(root)
    exp = {
        "file_count": spec["expected_files"],
        "byte_count": spec["expected_bytes"],
        "directory_count": spec["expected_dirs"],
        "tree_sha256": spec["expected_tree_sha256"],
    }
    if got != exp:
        die(f"{label} fingerprint mismatch\nexpected={exp}\nactual={got}")
    print(f"{label}: PASS  files={got['file_count']} bytes={got['byte_count']} tree={got['tree_sha256']}")
    return got


def ensure_branch() -> None:
    if git("status", "--porcelain"):
        die("local repository has uncommitted changes")
    git("fetch", "origin")
    current = git("rev-parse", "--abbrev-ref", "HEAD")
    if current != BRANCH:
        local = git("show-ref", "--verify", f"refs/heads/{BRANCH}", check=False)
        if local:
            git("switch", BRANCH)
        else:
            git("switch", "-c", BRANCH, "--track", f"origin/{BRANCH}")
    git("merge", "--ff-only", f"origin/{BRANCH}")
    if git("status", "--porcelain"):
        die("worktree became dirty during branch preparation")


def copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".step8-", dir=dst.parent))
    staged = temp / "CONTENT"
    try:
        shutil.copytree(src, staged, copy_function=shutil.copy2)
        os.replace(staged, dst)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def main() -> int:
    ensure_branch()
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    states_root = Path(data["states_root"])

    source_results = {}
    for sid, spec in data["states"].items():
        src = states_root / spec["source_relative"]
        source_results[sid] = verify(f"{sid} SOURCE", src, spec)

    destination_results = {}
    destinations = []
    for sid, spec in data["states"].items():
        src = states_root / spec["source_relative"]
        dst = REPO / spec["destination"]
        copy_tree(src, dst)
        destination_results[sid] = verify(f"{sid} DESTINATION", dst, spec)
        destinations.append(spec["destination"])

    allowed = tuple(d.rstrip("/") + "/" for d in destinations)
    changed = git("status", "--porcelain=v1").splitlines()
    unexpected = []
    for line in changed:
        path = line[3:].replace("\\", "/")
        if path == "00_INDEX/STEP8_FOUNDATION_EVIDENCE_IMPORT_RECEIPT.json":
            continue
        if not any(path == d or path.startswith(prefix) for d, prefix in zip(destinations, allowed)):
            unexpected.append(path)
    if unexpected:
        die(f"unexpected repository changes: {unexpected}")

    receipt = {
        "status": "PASS",
        "branch": BRANCH,
        "source_verification": source_results,
        "destination_verification": destination_results,
        "historical_branches_modified": False,
        "accepted_tags_modified": False,
    }
    RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    git("add", "--", *destinations, str(RECEIPT.relative_to(REPO)))
    staged = git("diff", "--cached", "--name-only").splitlines()
    if not staged:
        print("Nothing new to commit; evidence trees are already present.")
        return 0

    git("commit", "-m", "Archive exact early foundation evidence S039-S041")
    commit = git("rev-parse", "HEAD")
    git("push", "origin", f"HEAD:{BRANCH}")
    git("fetch", "origin", BRANCH)
    remote = git("rev-parse", f"origin/{BRANCH}")
    if remote != commit:
        die(f"remote verification failed: local={commit} remote={remote}")

    print()
    print("STEP8_FOUNDATION_EVIDENCE_IMPORT=PASS")
    print(f"COMMIT={commit}")
    print("S039=PASS")
    print("S040=PASS")
    print("S041=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
