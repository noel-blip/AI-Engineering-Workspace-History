from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BRANCH = "organized-history-v1"
USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))

DISCOVERY_LOCAL = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP9_FACTORY_DONOR_DISCOVERY" / "LOCAL_REPORT.json"
DISCOVERY_PUBLIC = REPO / "00_INDEX" / "STEP9_FACTORY_DONOR_DISCOVERY_RECEIPT.json"
CLASSIFICATION = REPO / "00_INDEX" / "STEP9_FACTORY_DONOR_CLASSIFICATION.json"
V41_AUDIT = REPO / "00_INDEX" / "STEP9_V4_1_RETURN_EVIDENCE_AUDIT.json"
RECEIPT = REPO / "00_INDEX" / "STEP9_FACTORY_DONOR_IMPORT_RECEIPT.json"
DEST_ROOT = REPO / "08_FACTORY" / "00_DONOR_RESEARCH"

PACKAGE_NAMES = {
    "F001": "ECHO_FACTORY_DONOR_HARVEST_V1_WINDOWS.zip",
    "F002": "ECHO_FACTORY_HYBRID_RUNTIME_V2_WINDOWS.zip",
    "F003": "ECHO_FACTORY_HYBRID_RUNTIME_V2_1_VERIFIER_RESUME_WINDOWS.zip",
    "F004": "ECHO_FACTORY_HYBRID_RUNTIME_V3_WINDOWS.zip",
    "F005": "ECHO_FACTORY_V4_AGENT_RUNTIME_HARVEST_BAKEOFF_WINDOWS.zip",
    "F006": "ECHO_FACTORY_V4_1_TARGETED_CLOSURE_WINDOWS.zip",
    "F007": "ECHO_FACTORY_V4_1_1_TWO_BUG_CLOSURE_WINDOWS.zip",
    "F008": "ECHO_FACTORY_V4_1_2_WORKSPACE_ROOT_RESUME_WINDOWS.zip",
    "F009": "ECHO_FACTORY_V4_1_3_WORKSPACE_DEPENDENCY_CLOSURE_WINDOWS.zip",
    "F010": "ECHO_FACTORY_V4_1_4_CRLF_EVIDENCE_PARSER_RESUME_WINDOWS.zip",
    "F011": "ECHO_FACTORY_V4_1_5_HERMES_WINDOWS_CLINE_SPAWN_CLOSURE_WINDOWS.zip",
    "F012": "ECHO_FACTORY_V4_1_6_HERMES_ADAPTER_SYNTAX_CLOSURE_WINDOWS.zip",
    "F013": "ECHO_FACTORY_V4_1_7_HERMES_OFFLINE_TOKENIZER_CACHE_CLOSURE_WINDOWS.zip",
}

RETURN_NAMES = {
    "F001": "RETURN_TO_CHATGPT_DONOR_HARVEST.zip",
    "F002": "RETURN_TO_CHATGPT_FACTORY_HYBRID_V2.zip",
    "F003": "RETURN_TO_CHATGPT_FACTORY_HYBRID_V2_1.zip",
    "F004": "RETURN_TO_CHATGPT_FACTORY_HYBRID_V3.zip",
    "F005": "RETURN_TO_CHATGPT_FACTORY_V4.zip",
    "F006": "RETURN_TO_CHATGPT_FACTORY_V4_1.zip",
    "F007": "RETURN_TO_CHATGPT_FACTORY_V4_1_1.zip",
    "F008": "RETURN_TO_CHATGPT_FACTORY_V4_1_2.zip",
    "F009": "RETURN_TO_CHATGPT_FACTORY_V4_1_3.zip",
    "F010": "RETURN_TO_CHATGPT_FACTORY_V4_1_4.zip",
    "F011": "RETURN_TO_CHATGPT_FACTORY_V4_1_5.zip",
    "F012": "RETURN_TO_CHATGPT_FACTORY_V4_1_6.zip",
    "F013": "RETURN_TO_CHATGPT_FACTORY_V4_1_7.zip",
}

DIR_NAMES = {
    "F001": "F001_DONOR_HARVEST_V1",
    "F002": "F002_HYBRID_RUNTIME_V2",
    "F003": "F003_V2_1_VERIFIER_RESUME",
    "F004": "F004_HYBRID_RUNTIME_V3",
    "F005": "F005_V4_AGENT_RUNTIME_BAKEOFF",
    "F006": "F006_V4_1_TARGETED_CLOSURE",
    "F007": "F007_V4_1_1_TWO_BUG_CLOSURE",
    "F008": "F008_V4_1_2_WORKSPACE_ROOT_RESUME",
    "F009": "F009_V4_1_3_WORKSPACE_DEPENDENCY_CLOSURE",
    "F010": "F010_V4_1_4_CRLF_EVIDENCE_PARSER_RESUME",
    "F011": "F011_V4_1_5_HERMES_CLINE_SPAWN",
    "F012": "F012_V4_1_6_HERMES_ADAPTER_SYNTAX",
    "F013": "F013_V4_1_7_HERMES_TOKENIZER_CACHE",
}

PREHARVEST = ["TOOL_SMOKE_01", "SUPERPOWERS_GATE_01", "REAL_BENCH_01"]

SECRET_PATTERNS = [
    re.compile(rb"-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9_]{30,}"),
    re.compile(rb"sk-[A-Za-z0-9]{20,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"xox[baprs]-[A-Za-z0-9-]{20,}"),
]

def fail(msg: str) -> None:
    print("BLOCKED: " + msg)
    raise SystemExit(2)

def git(*args: str, check: bool = True) -> str:
    p = subprocess.run(
        ["git", "-C", str(REPO), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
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

def tree_records(root: Path) -> tuple[list[list[object]], list[list[object]]]:
    dirs: list[list[object]] = []
    files: list[list[object]] = []
    for base, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        basep = Path(base)
        for d in dirnames:
            p = basep / d
            if p.is_symlink():
                fail("symlink directory not supported in exact import: " + str(p))
            dirs.append(["D", p.relative_to(root).as_posix()])
        for n in filenames:
            p = basep / n
            if p.is_symlink():
                fail("symlink file not supported in exact import: " + str(p))
            files.append(["F", p.relative_to(root).as_posix(), p.stat().st_size, sha256_file(p)])
    dirs.sort(key=lambda x: str(x[1]))
    files.sort(key=lambda x: str(x[1]))
    return dirs, files

def fingerprint_from_records(dirs: list[list[object]], files: list[list[object]]) -> dict:
    payload = json.dumps(dirs + files, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {
        "file_count": len(files),
        "byte_count": sum(int(item[2]) for item in files),
        "directory_count": len(dirs),
        "tree_sha256": hashlib.sha256(payload).hexdigest(),
    }

def fingerprint_tree(root: Path) -> dict:
    dirs, files = tree_records(root)
    return fingerprint_from_records(dirs, files)

def nested_git_paths(root: Path) -> list[str]:
    found = []
    for base, dirnames, _filenames in os.walk(root):
        if ".git" in dirnames:
            found.append((Path(base) / ".git").relative_to(root).as_posix())
    return sorted(found)

def scan_bytes(data: bytes, label: str) -> None:
    for pat in SECRET_PATTERNS:
        if pat.search(data):
            fail("possible credential/private-key material detected in " + label)

def scan_file(path: Path) -> None:
    if path.stat().st_size > 20 * 1024 * 1024:
        return
    data = path.read_bytes()
    scan_bytes(data, path.name)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                fail("ZIP integrity failure: " + path.name + " -> " + bad)
            for info in zf.infolist():
                if info.is_dir() or info.file_size > 20 * 1024 * 1024:
                    continue
                scan_bytes(zf.read(info.filename), path.name + "::" + info.filename)

def scan_tree(root: Path) -> None:
    for base, _dirnames, filenames in os.walk(root):
        for n in filenames:
            scan_file(Path(base) / n)

def create_exact_tree_archive(src: Path, archive: Path) -> None:
    if archive.exists():
        fail("destination already exists: " + str(archive))
    archive.parent.mkdir(parents=True, exist_ok=True)
    dirs, files = tree_records(src)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for _kind, rel in dirs:
            info = zipfile.ZipInfo(str(rel).rstrip("/") + "/", (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o40755 << 16) | 0x10
            zf.writestr(info, b"")
        for _kind, rel, _size, _sha in files:
            p = src / Path(str(rel))
            info = zipfile.ZipInfo(str(rel), (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, p.read_bytes())

def fingerprint_tree_archive(archive: Path) -> dict:
    dirs: list[list[object]] = []
    files: list[list[object]] = []
    with zipfile.ZipFile(archive, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            fail("generated exact-tree archive failed ZIP integrity: " + bad)
        for info in zf.infolist():
            if info.is_dir():
                dirs.append(["D", info.filename.rstrip("/")])
            else:
                data = zf.read(info.filename)
                files.append(["F", info.filename, len(data), hashlib.sha256(data).hexdigest()])
    dirs.sort(key=lambda x: str(x[1]))
    files.sort(key=lambda x: str(x[1]))
    return fingerprint_from_records(dirs, files)

def find_verified_identical(paths: list[str], basename: str) -> tuple[Path, dict]:
    raw_hits = [Path(p) for p in paths if Path(p).name == basename and Path(p).exists()]

    unique_by_resolved: dict[str, Path] = {}
    for p in raw_hits:
        try:
            key = str(p.resolve()).lower()
        except OSError:
            key = str(p.absolute()).lower()
        unique_by_resolved[key] = p

    hits = sorted(unique_by_resolved.values(), key=lambda p: str(p).lower())
    if not hits:
        fail(basename + " was not found")

    hashes = [(p, sha256_file(p)) for p in hits]
    distinct_hashes = sorted({h for _p, h in hashes})
    if len(distinct_hashes) != 1:
        fail(basename + " has " + str(len(hits)) + " preserved copies with DIFFERENT SHA-256 values; manual provenance classification is required")

    common_sha = distinct_hashes[0]
    sidecar_verified = 0
    sidecar_candidates: list[Path] = []
    for p, h in hashes:
        sc = sidecar(p)
        if sc is not None:
            verify_sidecar(p, h)
            sidecar_verified += 1
            sidecar_candidates.append(p)

    chosen = sorted(sidecar_candidates, key=lambda p: str(p).lower())[0] if sidecar_candidates else hits[0]

    return chosen, {
        "preserved_copy_count": len(hits),
        "all_copies_byte_identical": True,
        "sha256": common_sha,
        "sidecars_verified": sidecar_verified,
        "selection_rule": "first_identical_copy_with_valid_sidecar" if sidecar_candidates else "first_identical_copy",
    }

def sidecar(path: Path) -> Path | None:
    for candidate in [path.with_name(path.name + ".sha256"), path.with_suffix(".sha256")]:
        if candidate.exists() and candidate.is_file():
            return candidate
    return None

def verify_sidecar(path: Path, actual: str) -> dict:
    sc = sidecar(path)
    if sc is None:
        return {"present": False, "verified": None}
    text = sc.read_text(encoding="utf-8", errors="replace")
    hashes = re.findall(r"\b[a-fA-F0-9]{64}\b", text)
    expected = hashes[0].lower() if hashes else None
    if expected != actual.lower():
        fail("SHA-256 sidecar mismatch: " + path.name)
    return {
        "present": True,
        "basename": sc.name,
        "sha256": sha256_file(sc),
        "verified": True,
    }

def copy_tree_exact(src: Path, dst: Path) -> None:
    if dst.exists():
        fail("destination already exists: " + str(dst))
    shutil.copytree(src, dst, copy_function=shutil.copyfile)

def copy_file_exact(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        fail("destination already exists: " + str(dst))
    shutil.copyfile(src, dst)

def prepare() -> None:
    if git("status", "--porcelain"):
        fail("local repository has uncommitted changes")
    git("fetch", "origin")
    if git("rev-parse", "--abbrev-ref", "HEAD") != BRANCH:
        git("switch", BRANCH)
    git("merge", "--ff-only", "origin/" + BRANCH)
    if git("status", "--porcelain"):
        fail("worktree dirty after branch preparation")

def main() -> int:
    prepare()

    if not DISCOVERY_LOCAL.exists():
        fail("local Step-9 discovery report is missing")

    local = json.loads(DISCOVERY_LOCAL.read_text(encoding="utf-8"))
    public = json.loads(DISCOVERY_PUBLIC.read_text(encoding="utf-8"))
    classification = json.loads(CLASSIFICATION.read_text(encoding="utf-8"))
    v41 = json.loads(V41_AUDIT.read_text(encoding="utf-8"))

    if public.get("status") != "PASS":
        fail("Step-9 discovery receipt is not PASS")
    if classification.get("final_donor_closure") != "F013":
        fail("classification does not identify F013 as final donor closure")
    if v41.get("status") != "PASS":
        fail("V4.1 return-evidence audit is not PASS")

    related = local.get("related_candidates", [])
    receipt = {
        "schema": "workspace-step9-factory-donor-import-receipt-2",
        "status": "IN_PROGRESS",
        "round1_excluded": True,
        "preharvest": {},
        "packages": {},
        "final_donor_closure": "F013",
    }

    pre_root = DEST_ROOT / "00_PREHARVEST"
    chain_root = DEST_ROOT / "01_PACKAGE_CHAIN"
    pre_root.mkdir(parents=True, exist_ok=True)
    chain_root.mkdir(parents=True, exist_ok=True)

    for name in PREHARVEST:
        paths = [Path(p) for p in local.get("preharvest", {}).get(name, []) if Path(p).exists()]
        if len(paths) != 1:
            fail(name + " expected exactly once, found " + str(len(paths)))

        src = paths[0]
        expected = public["preharvest"][name]["copies"][0]
        actual = fingerprint_tree(src)
        expected_core = {
            "file_count": expected["file_count"],
            "byte_count": expected["byte_count"],
            "directory_count": expected["directory_count"],
            "tree_sha256": expected["tree_sha256"],
        }
        if actual != expected_core:
            fail(name + " source fingerprint changed since discovery")

        scan_tree(src)
        git_dirs = nested_git_paths(src)
        state_root = pre_root / name

        if git_dirs:
            archive = state_root / "EXACT_TREE_ARCHIVE.zip"
            create_exact_tree_archive(src, archive)
            logical = fingerprint_tree_archive(archive)
            if logical != actual:
                fail(name + " archived logical tree fingerprint mismatch")
            note = {
                "schema": "workspace-step9-nested-git-archive-note-1",
                "source_tree": name,
                "representation": "EXACT_LOGICAL_TREE_ARCHIVE",
                "reason": "Nested .git metadata cannot be represented as ordinary files inside the outer reconstruction Git repository without altering Git semantics.",
                "nested_git_paths": git_dirs,
                "original_tree_fingerprint": actual,
                "archive": {
                    "filename": archive.name,
                    "size_bytes": archive.stat().st_size,
                    "sha256": sha256_file(archive),
                    "logical_tree_fingerprint": logical,
                    "compression": "ZIP_STORED",
                    "timestamps": "fixed_1980_01_01_for_deterministic_container_only",
                },
                "original_structure_changed_inside_archive": False,
            }
            (state_root / "ARCHIVAL_NOTE.json").write_text(
                json.dumps(note, indent=2) + "\n",
                encoding="utf-8",
            )
            receipt["preharvest"][name] = {
                "representation": "EXACT_LOGICAL_TREE_ARCHIVE",
                "nested_git_paths": git_dirs,
                "source": actual,
                "archive": note["archive"],
            }
        else:
            dst = state_root / "CONTENT"
            copy_tree_exact(src, dst)
            copied = fingerprint_tree(dst)
            if copied != actual:
                fail(name + " destination fingerprint mismatch")
            receipt["preharvest"][name] = {
                "representation": "DIRECT_BROWSABLE_TREE",
                "source": actual,
                "destination": copied,
            }

    for state_id in sorted(PACKAGE_NAMES):
        local_state = local["packages"][state_id]
        package_paths = [Path(p) for p in local_state.get("paths", []) if Path(p).exists()]
        extracted_paths = [Path(p) for p in local_state.get("extracted_paths", []) if Path(p).exists()]
        if len(package_paths) != 1 or len(extracted_paths) != 1:
            fail(state_id + " source package/extracted tree not unique")

        package_src = package_paths[0]
        extracted_src = extracted_paths[0]
        expected = public["packages"][state_id]

        package_sha = sha256_file(package_src)
        expected_sha = expected["zip_copies"][0]["sha256"]
        if package_sha != expected_sha:
            fail(state_id + " package ZIP hash changed since discovery")

        actual_tree = fingerprint_tree(extracted_src)
        expected_tree = expected["extracted_copies"][0]
        expected_tree_core = {
            "file_count": expected_tree["file_count"],
            "byte_count": expected_tree["byte_count"],
            "directory_count": expected_tree["directory_count"],
            "tree_sha256": expected_tree["tree_sha256"],
        }
        if actual_tree != expected_tree_core:
            fail(state_id + " extracted tree changed since discovery")

        return_src, duplicate_record = find_verified_identical(related, RETURN_NAMES[state_id])
        return_sha = sha256_file(return_src)

        if state_id in v41["nested_bundles"]:
            if return_sha != v41["nested_bundles"][state_id]["sha256"]:
                fail(state_id + " return ZIP differs from audited uploaded evidence")

        scan_file(package_src)
        scan_tree(extracted_src)
        scan_file(return_src)

        if nested_git_paths(extracted_src):
            fail(state_id + " extracted package unexpectedly contains nested .git; classify separately before import")

        state_root = chain_root / DIR_NAMES[state_id]
        original_dst = state_root / "ORIGINAL_PACKAGE" / PACKAGE_NAMES[state_id]
        extracted_dst = state_root / "EXTRACTED_CONTENT"
        return_dst = state_root / "RETURN_EVIDENCE" / RETURN_NAMES[state_id]

        copy_file_exact(package_src, original_dst)
        copy_tree_exact(extracted_src, extracted_dst)
        copy_file_exact(return_src, return_dst)

        sc = sidecar(return_src)
        sidecar_record = {"present": False}
        if sc is not None:
            copy_file_exact(sc, state_root / "RETURN_EVIDENCE" / sc.name)
            sidecar_record = verify_sidecar(return_src, return_sha)

        if sha256_file(original_dst) != package_sha:
            fail(state_id + " copied package ZIP mismatch")
        copied_tree = fingerprint_tree(extracted_dst)
        if copied_tree != actual_tree:
            fail(state_id + " copied extracted tree mismatch")
        if sha256_file(return_dst) != return_sha:
            fail(state_id + " copied return ZIP mismatch")

        receipt["packages"][state_id] = {
            "classification": classification["packages"][state_id],
            "package": {
                "filename": PACKAGE_NAMES[state_id],
                "size_bytes": package_src.stat().st_size,
                "sha256": package_sha,
            },
            "extracted_tree": actual_tree,
            "return_evidence": {
                "filename": RETURN_NAMES[state_id],
                "size_bytes": return_src.stat().st_size,
                "sha256": return_sha,
                "sidecar": sidecar_record,
                "duplicate_provenance": duplicate_record,
            },
        }

    receipt["status"] = "PASS"
    RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    allowed_prefix = "08_FACTORY/00_DONOR_RESEARCH/"
    receipt_rel = RECEIPT.relative_to(REPO).as_posix()
    changed = git("status", "--porcelain=v1").splitlines()
    unexpected = []
    for line in changed:
        path = line[3:].replace("\\", "/")
        if not (path.startswith(allowed_prefix) or path == receipt_rel):
            unexpected.append(path)
    if unexpected:
        fail("unexpected repository changes: " + repr(unexpected))

    git("add", "--", "08_FACTORY/00_DONOR_RESEARCH/00_PREHARVEST", "08_FACTORY/00_DONOR_RESEARCH/01_PACKAGE_CHAIN", receipt_rel)

    staged = git("diff", "--cached", "--name-only").splitlines()
    if not staged:
        fail("nothing staged")
    if any(not (p.startswith(allowed_prefix) or p == receipt_rel) for p in staged):
        fail("unexpected staged path")

    git("commit", "-m", "Import exact pre-Round-1 Factory donor artifacts")
    commit = git("rev-parse", "HEAD")
    git("push", "origin", "HEAD:" + BRANCH)
    git("fetch", "origin", BRANCH)
    remote = git("rev-parse", "origin/" + BRANCH)
    if remote != commit:
        fail("remote commit verification failed")

    print()
    print("STEP9C_DONOR_IMPORT=PASS")
    print("PREHARVEST_IMPORTED=3/3")
    print("PACKAGE_CHAIN_IMPORTED=13/13")
    print("NESTED_GIT_ARCHIVED=REAL_BENCH_01")
    print("FINAL_DONOR_CLOSURE=F013")
    print("ROUND1_EXCLUDED=TRUE")
    print("IMPORT_COMMIT=" + commit)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
