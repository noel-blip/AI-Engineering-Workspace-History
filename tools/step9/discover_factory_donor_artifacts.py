from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess

REPO = Path(__file__).resolve().parents[2]
MANIFEST = REPO / "00_INDEX" / "STEP9_FACTORY_DONOR_DISCOVERY.json"
RECEIPT = REPO / "00_INDEX" / "STEP9_FACTORY_DONOR_DISCOVERY_RECEIPT.json"
BRANCH = "organized-history-v1"

USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))
LOCAL_REPORT_DIR = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP9_FACTORY_DONOR_DISCOVERY"
LOCAL_REPORT = LOCAL_REPORT_DIR / "LOCAL_REPORT.json"

MAX_FINGERPRINT_FILES = 10000
MAX_FINGERPRINT_BYTES = 1024 * 1024 * 1024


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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint_tree(root: Path) -> dict:
    dirs = []
    files = []
    total = 0
    count = 0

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
                return {"status": "BLOCKED_SYMLINK", "name": root.name}

            size = p.stat().st_size
            total += size
            count += 1

            if count > MAX_FINGERPRINT_FILES or total > MAX_FINGERPRINT_BYTES:
                return {
                    "status": "BOUNDED",
                    "name": root.name,
                    "observed_files": count,
                    "observed_bytes": total,
                }

            files.append([
                "F",
                p.relative_to(root).as_posix(),
                size,
                sha256_file(p),
            ])

    dirs.sort(key=lambda x: str(x[1]))
    files.sort(key=lambda x: str(x[1]))
    payload = json.dumps(
        dirs + files,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    return {
        "status": "PASS",
        "name": root.name,
        "file_count": len(files),
        "byte_count": total,
        "directory_count": len(dirs),
        "tree_sha256": hashlib.sha256(payload).hexdigest(),
    }


def root_label(path: Path, roots: dict[str, Path]) -> str:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path

    for label, root in roots.items():
        try:
            resolved.relative_to(root.resolve())
            return label
        except (ValueError, OSError):
            continue

    return "OTHER"


def prepare_branch() -> None:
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


def walk_once(
    roots: dict[str, Path],
    wanted_files: set[str],
    wanted_dirs: set[str],
) -> tuple[dict[str, list[Path]], dict[str, list[Path]], list[Path]]:
    file_hits = {name: [] for name in wanted_files}
    dir_hits = {name: [] for name in wanted_dirs}
    related = []

    related_tokens = (
        "ECHO_FACTORY_DONOR_HARVEST",
        "ECHO_FACTORY_HYBRID_RUNTIME",
        "ECHO_FACTORY_V4_",
        "RETURN_TO_CHATGPT",
        "DONOR_HARVEST",
        "PI_FACTORY_TEST",
    )

    for root in roots.values():
        if not root.exists():
            continue

        for base, dirnames, filenames in os.walk(root):
            basep = Path(base)

            for name in dirnames:
                p = basep / name
                if name in wanted_dirs:
                    dir_hits[name].append(p)

                upper = name.upper()
                if any(token in upper for token in related_tokens):
                    related.append(p)

            for name in filenames:
                p = basep / name
                if name in wanted_files:
                    file_hits[name].append(p)

                upper = name.upper()
                if any(token in upper for token in related_tokens):
                    related.append(p)

    return file_hits, dir_hits, related


def sanitize_file(path: Path, roots: dict[str, Path]) -> dict:
    return {
        "basename": path.name,
        "source_root": root_label(path, roots),
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def sanitize_dir(path: Path, roots: dict[str, Path]) -> dict:
    result = fingerprint_tree(path)
    result["source_root"] = root_label(path, roots)
    return result


def main() -> int:
    prepare_branch()

    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    roots = {
        "DOWNLOADS": USERPROFILE / "Downloads",
        "DOCUMENTS": USERPROFILE / "Documents",
        "DESKTOP": USERPROFILE / "Desktop",
    }

    packages = data["package_chain"]
    wanted_files = {item["filename"] for item in packages}
    wanted_dirs = {Path(item["filename"]).stem for item in packages}
    wanted_dirs.update(data["preharvest_directory_names"])

    file_hits, dir_hits, related_hits = walk_once(
        roots,
        wanted_files,
        wanted_dirs,
    )

    local = {
        "schema": "workspace-step9-factory-donor-local-discovery-1",
        "branch": BRANCH,
        "roots": {k: str(v) for k, v in roots.items()},
        "packages": {},
        "preharvest": {},
        "related_candidates": sorted({str(p) for p in related_hits}),
    }

    sanitized_packages = {}
    package_found = 0

    for item in packages:
        name = item["filename"]
        hits = file_hits.get(name, [])
        extracted = dir_hits.get(Path(name).stem, [])

        if hits:
            package_found += 1

        local["packages"][item["id"]] = {
            "filename": name,
            "paths": [str(p) for p in hits],
            "extracted_paths": [str(p) for p in extracted],
        }

        sanitized_packages[item["id"]] = {
            "filename": name,
            "found_zip_count": len(hits),
            "zip_copies": [sanitize_file(p, roots) for p in hits],
            "found_extracted_count": len(extracted),
            "extracted_copies": [sanitize_dir(p, roots) for p in extracted],
            "historical_role": item["historical_role"],
        }

    preharvest_found = 0
    sanitized_preharvest = {}

    for name in data["preharvest_directory_names"]:
        hits = dir_hits.get(name, [])
        if hits:
            preharvest_found += 1

        local["preharvest"][name] = [str(p) for p in hits]
        sanitized_preharvest[name] = {
            "found_count": len(hits),
            "copies": [sanitize_dir(p, roots) for p in hits],
        }

    related_sanitized = []
    seen_related = set()

    for p in related_hits:
        key = (p.name, root_label(p, roots), p.is_dir())
        if key in seen_related:
            continue

        seen_related.add(key)
        related_sanitized.append({
            "basename": p.name,
            "source_root": root_label(p, roots),
            "kind": "directory" if p.is_dir() else "file",
        })

    related_sanitized.sort(
        key=lambda x: (x["basename"].lower(), x["source_root"], x["kind"])
    )

    LOCAL_REPORT_DIR.mkdir(parents=True, exist_ok=True)
    LOCAL_REPORT.write_text(
        json.dumps(local, indent=2) + "\n",
        encoding="utf-8",
    )

    package_total = len(packages)
    preharvest_total = len(data["preharvest_directory_names"])
    status = (
        "PASS"
        if package_found == package_total
        and preharvest_found == preharvest_total
        else "PARTIAL"
    )

    receipt = {
        "schema": "workspace-step9-factory-donor-discovery-receipt-1",
        "status": status,
        "branch": BRANCH,
        "scope": "DISCOVERY_ONLY_NO_IMPORT",
        "round1_excluded": True,
        "package_total": package_total,
        "package_ids_with_zip_found": package_found,
        "preharvest_total": preharvest_total,
        "preharvest_ids_found": preharvest_found,
        "packages": sanitized_packages,
        "preharvest": sanitized_preharvest,
        "related_candidate_basenames": related_sanitized,
        "absolute_paths_written_to_public_repo": False,
        "artifact_bytes_imported": False,
        "historical_branches_modified": False,
        "accepted_tags_modified": False,
    }

    RECEIPT.write_text(
        json.dumps(receipt, indent=2) + "\n",
        encoding="utf-8",
    )

    changed = git("status", "--porcelain=v1").splitlines()
    allowed = str(RECEIPT.relative_to(REPO)).replace("\\", "/")
    unexpected = []

    for line in changed:
        path = line[3:].replace("\\", "/")
        if path != allowed:
            unexpected.append(path)

    if unexpected:
        die(f"unexpected repository changes: {unexpected}")

    git("add", "--", allowed)
    staged = git("diff", "--cached", "--name-only").splitlines()

    if staged != [allowed]:
        die(f"unexpected staged scope: {staged}")

    git("commit", "-m", "Record Step 9 Factory donor artifact discovery")
    commit = git("rev-parse", "HEAD")
    git("push", "origin", f"HEAD:{BRANCH}")
    git("fetch", "origin", BRANCH)
    remote = git("rev-parse", f"origin/{BRANCH}")

    if remote != commit:
        die(f"remote verification failed: local={commit} remote={remote}")

    print()
    print(f"STEP9_DONOR_DISCOVERY={status}")
    print(f"PACKAGES_FOUND={package_found}/{package_total}")
    print(f"PREHARVEST_FOUND={preharvest_found}/{preharvest_total}")
    print(f"RELATED_CANDIDATES={len(related_sanitized)}")
    print(f"RECEIPT_COMMIT={commit}")
    print(f"LOCAL_REPORT={LOCAL_REPORT}")

    if status != "PASS":
        print("DISCOVERY IS PARTIAL. No donor artifact bytes were imported.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
