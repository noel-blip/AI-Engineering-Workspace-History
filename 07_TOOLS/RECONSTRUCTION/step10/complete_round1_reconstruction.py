from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[2]
BRANCH = "organized-history-v1"
USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))

DEST = REPO / "08_FACTORY" / "ROUND_1"
STAGE_ROOT = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP10_R1_FINAL_STAGING"
STAGE = STAGE_ROOT / "ROUND_1"

DISCOVERY = REPO / "00_INDEX" / "STEP10_R1_DISCOVERY_RECEIPT.json"
EVIDENCE = REPO / "00_INDEX" / "STEP10_R1_EVIDENCE_INDEX.json"
PROVENANCE = REPO / "00_INDEX" / "STEP10_R1_PROVENANCE_RECEIPT.json"
CLASSIFICATION = REPO / "00_INDEX" / "STEP10_R1_CLASSIFICATION.json"
IMPORT_RECEIPT = REPO / "00_INDEX" / "STEP10_R1_IMPORT_RECEIPT.json"
CLOSURE_RECEIPT = REPO / "00_INDEX" / "STEP10_CLOSURE_RECEIPT.json"
CLOSURE_REPORT = REPO / "00_INDEX" / "STEP10_CLOSURE_REPORT.md"
STATUS_FILE = DEST / "STATUS.md"

ROOTS = [
    USERPROFILE / "Downloads",
    USERPROFILE / "Documents",
    USERPROFILE / "Desktop",
]

PACKAGE_NAMES = {
    "R1": "ECHO_FACTORY_EQUIPMENT_R1_LOCAL_BRAIN_QUALIFIER_WINDOWS.zip",
    "R1_1": "ECHO_FACTORY_EQUIPMENT_R1_1_PRODUCTION_QUALIFIER_REBUILD_WINDOWS.zip",
    "R1_2": "ECHO_FACTORY_EQUIPMENT_R1_2_PRODUCTION_QUALIFIER_CLOSURE_WINDOWS.zip",
    "R1_3": "ECHO_FACTORY_EQUIPMENT_R1_3_PRODUCTION_CERTIFICATION_CLOSURE_WINDOWS.zip",
    "R1_4": "ECHO_FACTORY_EQUIPMENT_R1_4_FINAL_ROLE_CERTIFICATION_CLOSURE_WINDOWS.zip",
    "R1_5": "ECHO_FACTORY_EQUIPMENT_R1_5_FINAL_ROLE_CONTRACT_CERTIFICATION_WINDOWS.zip",
}

RESULT_NAMES = {
    "R1": "20260919_201442.zip",
    "R1_1": "LATEST_R1_1_RESULT.zip",
    "R1_2": "LATEST_R1_2_RESULT.zip",
    "R1_3": "LATEST_R1_3_RESULT.zip",
    "R1_4": "LATEST_R1_4_RESULT.zip",
    "R1_5": "LATEST_R1_5_RESULT.zip",
}

MARKER_NAMES = {
    "R1_1": "LATEST_R1_1_RESULT.txt",
    "R1_2": "LATEST_R1_2_RESULT.txt",
    "R1_3": "LATEST_R1_3_RESULT.txt",
    "R1_4": "LATEST_R1_4_RESULT.txt",
    "R1_5": "LATEST_R1_5_RESULT.txt",
}

STATE_DIRS = {
    "R1": "R1_INITIAL_QUALIFIER",
    "R1_1": "R1_1_PRODUCTION_QUALIFIER_REBUILD",
    "R1_2": "R1_2_PRODUCTION_QUALIFIER_CLOSURE",
    "R1_3": "R1_3_PRODUCTION_CERTIFICATION_CLOSURE",
    "R1_4": "R1_4_FINAL_ROLE_CERTIFICATION_CLOSURE",
    "R1_5": "R1_5_FINAL_ROLE_CONTRACT_CERTIFICATION",
}

BASELINES = [
    "baseline_r1_2_20260920_151729.zip",
    "baseline_r1_3_20260920_220831.zip",
    "baseline_r1_4_20260921_204145.zip",
]
BASELINE_AUDIT = "R1_BASELINE_AUDIT.md"

HISTORICAL_HEADS = {
    "legacy-v1-v4": "a61b730bb0c6f3e2e12c63db57b337832525445b",
    "consolidated-v6": "5d5386b41642f98459f0314f0afa7f8cab3b1ba5",
    "rebuilt-v7": "2c23983e2df178c934978079028cd52b4b95d089",
    "accepted-v7-r-series": "71b38654d927b850880670a7eb7147e6c4468b24",
}

GENERATED_PATHS = [
    *(f"08_FACTORY/ROUND_1/{name}" for name in STATE_DIRS.values()),
    "08_FACTORY/ROUND_1/BASELINES",
    "00_INDEX/STEP10_R1_IMPORT_RECEIPT.json",
    "00_INDEX/STEP10_CLOSURE_RECEIPT.json",
    "00_INDEX/STEP10_CLOSURE_REPORT.md",
]

SECRET_PATTERNS = [
    re.compile(rb"-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9_]{30,}"),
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


def find_all(name: str) -> list[Path]:
    hits: dict[str, Path] = {}
    for root in ROOTS:
        if not root.exists():
            continue
        for base, dirs, files in os.walk(root):
            bp = Path(base)
            if name in files:
                p = bp / name
                hits[str(p.resolve()).lower()] = p
            if name in dirs:
                p = bp / name
                hits[str(p.resolve()).lower()] = p
    return sorted(hits.values(), key=lambda p: str(p).lower())


def tree_records(root: Path) -> tuple[list[list[object]], list[list[object]]]:
    dirs: list[list[object]] = []
    files: list[list[object]] = []
    for base, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        bp = Path(base)
        for d in dirnames:
            p = bp / d
            if p.is_symlink():
                fail("symlink directory cannot be preserved safely: " + str(p))
            dirs.append(["D", p.relative_to(root).as_posix()])
        for n in filenames:
            p = bp / n
            if p.is_symlink():
                fail("symlink file cannot be preserved safely: " + str(p))
            files.append([
                "F",
                p.relative_to(root).as_posix(),
                p.stat().st_size,
                sha256_file(p),
            ])
    dirs.sort(key=lambda x: str(x[1]))
    files.sort(key=lambda x: str(x[1]))
    return dirs, files


def fingerprint_records(dirs: list[list[object]], files: list[list[object]]) -> dict:
    payload = json.dumps(dirs + files, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    file_payload = json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {
        "file_count": len(files),
        "byte_count": sum(int(x[2]) for x in files),
        "directory_count": len(dirs),
        "tree_sha256": hashlib.sha256(payload).hexdigest(),
        "file_content_tree_sha256": hashlib.sha256(file_payload).hexdigest(),
    }


def fingerprint_tree(root: Path) -> dict:
    return fingerprint_records(*tree_records(root))


def nested_git_paths(root: Path) -> list[str]:
    found = []
    for base, dirs, _files in os.walk(root):
        if ".git" in dirs:
            found.append((Path(base) / ".git").relative_to(root).as_posix())
    return sorted(found)


def scan_bytes(data: bytes, label: str) -> None:
    for pat in SECRET_PATTERNS:
        if pat.search(data):
            fail("possible credential/private-key material detected in " + label)


def scan_file(path: Path) -> None:
    if path.stat().st_size > 30 * 1024 * 1024:
        return
    data = path.read_bytes()
    scan_bytes(data, path.name)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                fail("ZIP integrity failure: " + path.name + " -> " + str(bad))
            for info in zf.infolist():
                if info.is_dir() or info.file_size > 12 * 1024 * 1024:
                    continue
                scan_bytes(zf.read(info.filename), path.name + "::" + info.filename)


def scan_tree(root: Path) -> None:
    for base, _dirs, files in os.walk(root):
        for n in files:
            scan_file(Path(base) / n)


def safe_extract_zip(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    base = dst.resolve()
    with zipfile.ZipFile(src, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            fail("ZIP integrity failure: " + src.name + " -> " + str(bad))
        for info in zf.infolist():
            pure = PurePosixPath(info.filename)
            if pure.is_absolute() or ".." in pure.parts:
                fail("unsafe ZIP entry in " + src.name + ": " + info.filename)
            target = dst.joinpath(*pure.parts)
            resolved = target.resolve()
            try:
                resolved.relative_to(base)
            except ValueError:
                fail("ZIP path traversal detected in " + src.name)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(info.filename))


def create_exact_tree_archive(src: Path, dst: Path) -> dict:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dirs, files = tree_records(src)
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for _kind, rel in dirs:
            info = zipfile.ZipInfo(str(rel).rstrip("/") + "/", (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o40755 << 16) | 0x10
            zf.writestr(info, b"")
        for _kind, rel, _size, _sha in files:
            info = zipfile.ZipInfo(str(rel), (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, (src / Path(str(rel))).read_bytes())
    return {
        "filename": dst.name,
        "size_bytes": dst.stat().st_size,
        "sha256": sha256_file(dst),
        "logical_tree_fingerprint": fingerprint_tree(src),
    }


def copy_file_exact(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        fail("staging destination already exists: " + str(dst))
    shutil.copyfile(src, dst)


def copy_tree_exact(src: Path, dst: Path) -> None:
    if dst.exists():
        fail("staging destination already exists: " + str(dst))
    shutil.copytree(src, dst, copy_function=shutil.copyfile)


def select_expected_file(name: str, expected_sha: str) -> tuple[Path, dict]:
    hits = [p for p in find_all(name) if p.is_file()]
    if not hits:
        fail(name + " not found")
    by_hash: dict[str, list[Path]] = {}
    for p in hits:
        h = sha256_file(p)
        by_hash.setdefault(h, []).append(p)
    if expected_sha not in by_hash:
        fail(name + " expected SHA-256 not found among preserved copies")
    canonical = sorted(by_hash[expected_sha], key=lambda p: str(p).lower())[0]
    variants = []
    for h, paths in sorted(by_hash.items()):
        variants.append({
            "sha256": h,
            "preserved_copy_count": len(paths),
            "size_bytes": paths[0].stat().st_size,
            "matches_expected": h == expected_sha,
        })
    return canonical, {
        "preserved_copy_count": len(hits),
        "unique_hash_count": len(by_hash),
        "expected_sha256": expected_sha,
        "variants": variants,
    }


def preserve_extra_file_variants(name: str, expected_sha: str, destination: Path) -> list[dict]:
    hits = [p for p in find_all(name) if p.is_file()]
    by_hash: dict[str, Path] = {}
    counts: dict[str, int] = {}
    for p in hits:
        h = sha256_file(p)
        counts[h] = counts.get(h, 0) + 1
        by_hash.setdefault(h, p)
    records = []
    for h, p in sorted(by_hash.items()):
        if h == expected_sha:
            continue
        target = destination / ("VARIANT_" + h[:12] + "__" + name)
        copy_file_exact(p, target)
        records.append({
            "filename": target.name,
            "sha256": h,
            "size_bytes": p.stat().st_size,
            "preserved_copy_count": counts[h],
        })
    return records


def expected_package_sha(discovery: dict, name: str) -> str:
    copies = discovery["expected_packages"][name]["copies"]
    hashes = sorted({x["sha256"] for x in copies})
    if len(hashes) != 1:
        fail(name + " discovery contains multiple expected package hashes")
    return hashes[0]


def expected_result_sha(state_id: str, evidence: dict, provenance: dict) -> str:
    if state_id == "R1":
        return provenance["original_r1_result"]["sha256"]
    label = state_id.replace("_", ".")
    return evidence["result_pairs"][label]["zip"]["sha256"]


def expected_marker_sha(state_id: str, evidence: dict) -> str:
    label = state_id.replace("_", ".")
    return evidence["result_pairs"][label]["txt"]["sha256"]


def expected_baseline_sha(discovery: dict, name: str) -> str:
    hits = [
        x for x in discovery["related_candidates"]
        if x.get("basename") == name and x.get("kind") == "file"
    ]
    hashes = sorted({x["sha256"] for x in hits if x.get("sha256")})
    if len(hashes) != 1:
        fail(name + " discovery baseline hash is ambiguous")
    return hashes[0]


def preserve_extracted_variants(package_stem: str, state_stage: Path, canonical_fp: dict) -> dict:
    hits = [p for p in find_all(package_stem) if p.is_dir()]
    if not hits:
        fail(package_stem + " preserved extracted directory not found")
    groups: dict[str, dict] = {}
    for p in hits:
        scan_tree(p)
        fp = fingerprint_tree(p)
        key = fp["tree_sha256"]
        if key not in groups:
            groups[key] = {
                "representative": p,
                "fingerprint": fp,
                "count": 0,
                "nested_git_paths": nested_git_paths(p),
            }
        groups[key]["count"] += 1

    out_dir = state_stage / "PRESERVED_EXTRACTION_VARIANTS"
    records = []
    for index, (_tree_sha, group) in enumerate(sorted(groups.items()), start=1):
        archive = out_dir / ("VARIANT_" + str(index).zfill(2) + ".zip")
        archive_info = create_exact_tree_archive(group["representative"], archive)
        records.append({
            "variant_id": "VARIANT_" + str(index).zfill(2),
            "preserved_copy_count": group["count"],
            "fingerprint": group["fingerprint"],
            "nested_git_paths": group["nested_git_paths"],
            "matches_canonical_package_extraction": group["fingerprint"]["tree_sha256"] == canonical_fp["tree_sha256"],
            "archive": archive_info,
        })
    return {
        "preserved_directory_copy_count": len(hits),
        "unique_logical_tree_variants": len(records),
        "variants": records,
    }


def clean_previous_generated_output() -> None:
    git("clean", "-fd", "--", *GENERATED_PATHS)


def prepare_repository() -> None:
    clean_previous_generated_output()
    dirty = git("status", "--porcelain")
    if dirty:
        fail("repository has non-generated uncommitted changes: " + dirty.replace("\n", " | "))
    git("fetch", "origin")
    if git("rev-parse", "--abbrev-ref", "HEAD") != BRANCH:
        git("switch", BRANCH)
    git("merge", "--ff-only", "origin/" + BRANCH)
    clean_previous_generated_output()
    dirty = git("status", "--porcelain")
    if dirty:
        fail("repository is not clean after synchronization")


def historical_invariants() -> dict:
    result = {}
    for branch, expected in HISTORICAL_HEADS.items():
        actual = git("rev-parse", "origin/" + branch)
        if actual != expected:
            fail(branch + " historical head changed unexpectedly")
        result[branch] = actual
    tags = [x for x in git("tag", "--list").splitlines() if x.strip()]
    if len(tags) != 31:
        fail("accepted tag count changed: expected 31, got " + str(len(tags)))
    return {"heads": result, "accepted_tag_count": len(tags)}


def build_stage(discovery: dict, evidence: dict, provenance: dict, classification: dict) -> dict:
    if STAGE_ROOT.exists():
        shutil.rmtree(STAGE_ROOT)
    STAGE.mkdir(parents=True, exist_ok=True)

    receipt = {
        "schema": "workspace-step10-r1-import-receipt-2",
        "status": "IN_PROGRESS",
        "canonical_package_source": "ORIGINAL_PACKAGE_ZIP",
        "canonical_browsable_extraction": "DERIVED_FROM_ORIGINAL_PACKAGE_ZIP",
        "preserved_local_extractions": "ALL_UNIQUE_LOGICAL_TREE_VARIANTS_ARCHIVED",
        "package_states": {},
        "baselines": {},
        "baseline_audit": {},
        "historical_acceptance_inferred": False,
    }

    for state_id, package_name in PACKAGE_NAMES.items():
        print("VERIFY", state_id, package_name)
        state_stage = STAGE / STATE_DIRS[state_id]

        package_sha = expected_package_sha(discovery, package_name)
        package_src, package_prov = select_expected_file(package_name, package_sha)
        scan_file(package_src)
        package_dst = state_stage / "PACKAGE" / package_name
        copy_file_exact(package_src, package_dst)
        if sha256_file(package_dst) != package_sha:
            fail(state_id + " staged package hash mismatch")
        package_extra = preserve_extra_file_variants(
            package_name,
            package_sha,
            state_stage / "PACKAGE" / "ALTERNATE_PRESERVED_COPIES",
        )

        canonical_tmp = STAGE_ROOT / "canonical_extract" / state_id
        safe_extract_zip(package_src, canonical_tmp)
        scan_tree(canonical_tmp)
        canonical_fp = fingerprint_tree(canonical_tmp)
        canonical_nested = nested_git_paths(canonical_tmp)

        if canonical_nested:
            canonical_archive = state_stage / "CANONICAL_PACKAGE_CONTENT_ARCHIVE.zip"
            canonical_representation = {
                "representation": "EXACT_LOGICAL_TREE_ARCHIVE",
                "nested_git_paths": canonical_nested,
                "archive": create_exact_tree_archive(canonical_tmp, canonical_archive),
                "tree_fingerprint": canonical_fp,
            }
        else:
            canonical_dst = state_stage / "CANONICAL_PACKAGE_CONTENT"
            copy_tree_exact(canonical_tmp, canonical_dst)
            copied_fp = fingerprint_tree(canonical_dst)
            if copied_fp != canonical_fp:
                fail(state_id + " canonical package extraction copy mismatch")
            canonical_representation = {
                "representation": "DIRECT_BROWSABLE_TREE",
                "tree_fingerprint": canonical_fp,
                "destination_tree_fingerprint": copied_fp,
            }

        extraction_variants = preserve_extracted_variants(
            Path(package_name).stem,
            state_stage,
            canonical_fp,
        )

        result_name = RESULT_NAMES[state_id]
        result_sha = expected_result_sha(state_id, evidence, provenance)
        result_src, result_prov = select_expected_file(result_name, result_sha)
        scan_file(result_src)
        result_dst = state_stage / "RESULT" / result_name
        copy_file_exact(result_src, result_dst)
        if sha256_file(result_dst) != result_sha:
            fail(state_id + " staged result hash mismatch")
        result_extra = preserve_extra_file_variants(
            result_name,
            result_sha,
            state_stage / "RESULT" / "ALTERNATE_PRESERVED_COPIES",
        )

        markers = []
        if state_id in MARKER_NAMES:
            marker_name = MARKER_NAMES[state_id]
            marker_sha = expected_marker_sha(state_id, evidence)
            marker_src, marker_prov = select_expected_file(marker_name, marker_sha)
            scan_file(marker_src)
            marker_dst = state_stage / "RESULT" / marker_name
            copy_file_exact(marker_src, marker_dst)
            marker_extra = preserve_extra_file_variants(
                marker_name,
                marker_sha,
                state_stage / "RESULT" / "ALTERNATE_PRESERVED_COPIES",
            )
            markers.append({
                "filename": marker_name,
                "sha256": marker_sha,
                "size_bytes": marker_src.stat().st_size,
                "provenance": marker_prov,
                "alternate_variants": marker_extra,
            })

        class_key = state_id.replace("_", ".")
        receipt["package_states"][state_id] = {
            "classification": classification["packages"].get(
                class_key,
                classification["packages"].get(state_id),
            ),
            "package": {
                "filename": package_name,
                "sha256": package_sha,
                "size_bytes": package_src.stat().st_size,
                "provenance": package_prov,
                "alternate_variants": package_extra,
            },
            "canonical_package_content": canonical_representation,
            "preserved_extraction_variants": extraction_variants,
            "result": {
                "filename": result_name,
                "sha256": result_sha,
                "size_bytes": result_src.stat().st_size,
                "provenance": result_prov,
                "alternate_variants": result_extra,
            },
            "result_markers": markers,
        }

    for name in BASELINES:
        print("VERIFY BASELINE", name)
        expected = expected_baseline_sha(discovery, name)
        src, prov = select_expected_file(name, expected)
        scan_file(src)
        dst = STAGE / "BASELINES" / name
        copy_file_exact(src, dst)
        if sha256_file(dst) != expected:
            fail(name + " staged baseline mismatch")
        extras = preserve_extra_file_variants(
            name,
            expected,
            STAGE / "BASELINES" / "ALTERNATE_PRESERVED_COPIES",
        )
        receipt["baselines"][name] = {
            "classification": "SEALED_BASELINE_DISTINCT_FROM_RESULT_ACCEPTANCE",
            "sha256": expected,
            "size_bytes": src.stat().st_size,
            "provenance": prov,
            "alternate_variants": extras,
        }

    audit_sha = provenance["baseline_audit"]["sha256"]
    audit_src, audit_prov = select_expected_file(BASELINE_AUDIT, audit_sha)
    scan_file(audit_src)
    audit_dst = STAGE / "BASELINES" / BASELINE_AUDIT
    copy_file_exact(audit_src, audit_dst)
    if sha256_file(audit_dst) != audit_sha:
        fail("staged baseline audit mismatch")
    receipt["baseline_audit"] = {
        "filename": BASELINE_AUDIT,
        "sha256": audit_sha,
        "size_bytes": audit_src.stat().st_size,
        "logical_document_count": 1,
        "provenance": audit_prov,
        "seven_copy_identity_preverified": provenance["baseline_audit"]["all_copies_byte_identical"],
    }

    receipt["status"] = "PASS"
    return receipt


def install_stage() -> None:
    for state_dir in STATE_DIRS.values():
        src = STAGE / state_dir
        dst = DEST / state_dir
        if not src.exists():
            fail("staged state missing: " + state_dir)
        if dst.exists():
            fail("repository destination unexpectedly exists: " + str(dst))
        shutil.copytree(src, dst, copy_function=shutil.copyfile)

    src_baselines = STAGE / "BASELINES"
    dst_baselines = DEST / "BASELINES"
    if dst_baselines.exists():
        fail("repository baseline destination unexpectedly exists")
    shutil.copytree(src_baselines, dst_baselines, copy_function=shutil.copyfile)


def write_import_receipt(receipt: dict) -> None:
    IMPORT_RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


def verify_repo_scope_before_import_commit() -> None:
    receipt_rel = IMPORT_RECEIPT.relative_to(REPO).as_posix()
    allowed_prefixes = [
        "08_FACTORY/ROUND_1/R1_INITIAL_QUALIFIER/",
        "08_FACTORY/ROUND_1/R1_1_PRODUCTION_QUALIFIER_REBUILD/",
        "08_FACTORY/ROUND_1/R1_2_PRODUCTION_QUALIFIER_CLOSURE/",
        "08_FACTORY/ROUND_1/R1_3_PRODUCTION_CERTIFICATION_CLOSURE/",
        "08_FACTORY/ROUND_1/R1_4_FINAL_ROLE_CERTIFICATION_CLOSURE/",
        "08_FACTORY/ROUND_1/R1_5_FINAL_ROLE_CONTRACT_CERTIFICATION/",
        "08_FACTORY/ROUND_1/BASELINES/",
    ]
    changed = git("status", "--porcelain=v1").splitlines()
    unexpected = []
    for line in changed:
        path = line[3:].replace("\\", "/")
        if path == receipt_rel:
            continue
        if any(path.startswith(prefix) for prefix in allowed_prefixes):
            continue
        unexpected.append(path)
    if unexpected:
        fail("unexpected repository changes before import commit: " + repr(unexpected))


def commit_import() -> str:
    receipt_rel = IMPORT_RECEIPT.relative_to(REPO).as_posix()
    git(
        "add",
        "--",
        *(f"08_FACTORY/ROUND_1/{name}" for name in STATE_DIRS.values()),
        "08_FACTORY/ROUND_1/BASELINES",
        receipt_rel,
    )
    staged = git("diff", "--cached", "--name-only").splitlines()
    if not staged:
        fail("nothing staged for Round-1 import")
    allowed_prefix = "08_FACTORY/ROUND_1/"
    if any(not (p.startswith(allowed_prefix) or p == receipt_rel) for p in staged):
        fail("unexpected staged import path")
    git("commit", "-m", "Import exact Factory Round-1 lineage artifacts")
    commit = git("rev-parse", "HEAD")
    git("push", "origin", "HEAD:" + BRANCH)
    git("fetch", "origin", BRANCH)
    if git("rev-parse", "origin/" + BRANCH) != commit:
        fail("Round-1 import remote verification failed")
    return commit


def import_scope(commit: str) -> dict:
    names = [
        x for x in git("diff-tree", "--no-commit-id", "--name-only", "-r", commit).splitlines()
        if x
    ]
    unrelated = [
        p for p in names
        if not (
            p.startswith("08_FACTORY/ROUND_1/")
            or p == "00_INDEX/STEP10_R1_IMPORT_RECEIPT.json"
        )
    ]
    if unrelated:
        fail("Round-1 import commit contains unrelated paths: " + repr(unrelated))
    return {"changed_file_count": len(names), "unrelated_changed_files": unrelated}


def write_closure(import_commit: str, scope: dict, invariants: dict, import_receipt: dict) -> None:
    closure = {
        "schema": "workspace-step10-closure-receipt-1",
        "date": "2026-09-28",
        "status": "PASS",
        "goal_achieved": True,
        "round1_terminal_closure": "R1.5",
        "round1_production_grade_passed": False,
        "import_commit": import_commit,
        "import_scope": scope,
        "package_states_imported": "6/6",
        "run_results_imported": "6/6",
        "baselines_imported": "3/3",
        "baseline_audit_logical_document_count": 1,
        "baseline_audit_preserved_copy_count": import_receipt["baseline_audit"]["provenance"]["preserved_copy_count"],
        "historical_invariants": invariants,
        "remaining_round1_gap": "CHEAP_SCOUT has no certified primary",
        "historical_acceptance_inferred": False,
        "next_boundary": "Post-Round-1 Factory continuation",
    }
    CLOSURE_RECEIPT.write_text(json.dumps(closure, indent=2) + "\n", encoding="utf-8")

    variant_lines = []
    for state_id, state in import_receipt["package_states"].items():
        p = state["preserved_extraction_variants"]
        variant_lines.append(
            "- " + state_id + ": "
            + str(p["preserved_directory_copy_count"])
            + " preserved extracted copies, "
            + str(p["unique_logical_tree_variants"])
            + " unique logical-tree variant(s)."
        )

    report_lines = [
        "# Step 10 - Factory Round-1 reconstruction closure",
        "",
        "Date: 2026-09-28",
        "",
        "## Verdict",
        "",
        "**STEP 10 CLOSED - GOAL_ACHIEVED.**",
        "",
        "The complete preserved Round-1 qualification lineage from the original R1 qualifier through R1.5 has been classified and archived without converting failed or limited qualification states into false passes.",
        "",
        "## Imported lineage",
        "",
        "- package states: **6/6**",
        "- run-result archives: **6/6**",
        "- sealed baselines: **3/3**",
        "- baseline audit: one logical document representing all verified identical preserved copies",
        "- original timestamped R1 result: preserved and linked to R1",
        "- import commit: " + import_commit,
        "- import changed files: **" + str(scope["changed_file_count"]) + "**",
        "- unrelated changed files: **0**",
        "",
        "## Extracted-package provenance",
        "",
        "The original package ZIP is canonical for each package.",
        "",
        "A browsable canonical package-content view is derived directly from that exact ZIP. Independently preserved local extraction directories remain provenance evidence and are preserved as exact logical-tree archives by unique tree fingerprint.",
        "",
        *variant_lines,
        "",
        "No differing extraction was silently discarded or declared authoritative.",
        "",
        "## Qualification interpretation",
        "",
        "R1 was an initial provisional qualifier.",
        "",
        "R1.1-R1.4 progressively closed infrastructure, evidence and role-certification defects but did not achieve production-grade Round-1 sign-off.",
        "",
        "R1.5 is the **terminal Round-1 closure with known role limitation**:",
        "",
        "- Investigator: qwen3.5 9B primary - PASS",
        "- Implementer: qwen3.5 9B primary - PASS",
        "- Reviewer: qwen3.5 9B primary; Gemma 4 12B secondary - PASS",
        "- Visual Runtime: qwen3.5 9B primary - PASS",
        "- Cheap Scout: no certified primary - FAIL",
        "",
        "Therefore:",
        "",
        "- HARNESS_GOAL_ACHIEVED=false",
        "- ROUND1_PRODUCTION_GRADE_PASSED=false",
        "",
        "That limitation is preserved as evidence. The benchmark was not weakened to manufacture a pass.",
        "",
        "## Historical invariants",
        "",
        "- historical branch heads unchanged",
        "- accepted tags: **31/31**",
        "- package/result/baseline provenance kept separate",
        "- no historical acceptance inferred from numbering",
        "",
        "## Success condition",
        "",
        "Required: preserve the exact Round-1 package/result/baseline journey, resolve conflicting extraction provenance without discarding evidence, retain the real qualification outcomes, and prove no unrelated historical state was modified.",
        "",
        "Result: **GOAL_ACHIEVED**",
        "",
        "## Next boundary",
        "",
        "Post-Round-1 Factory continuation.",
        "",
    ]
    CLOSURE_REPORT.write_text("\n".join(report_lines), encoding="utf-8")

    STATUS_FILE.write_text(
        "# Factory Round 1 reconstruction - Step 10\n\n"
        "**CLOSED - GOAL_ACHIEVED**\n\n"
        "Terminal qualification state: **R1.5**.\n\n"
        "ROUND1_PRODUCTION_GRADE_PASSED=false is intentionally preserved. "
        "The unresolved Cheap Scout primary is a real equipment limitation, not a reconstruction gap.\n\n"
        "See 00_INDEX/STEP10_CLOSURE_REPORT.md.\n",
        encoding="utf-8",
    )


def commit_closure() -> str:
    files = [
        CLOSURE_RECEIPT.relative_to(REPO).as_posix(),
        CLOSURE_REPORT.relative_to(REPO).as_posix(),
        STATUS_FILE.relative_to(REPO).as_posix(),
    ]
    git("add", "--", *files)
    staged = git("diff", "--cached", "--name-only").splitlines()
    if sorted(staged) != sorted(files):
        fail("unexpected Step-10 closure staging scope: " + repr(staged))
    git("commit", "-m", "Close Step 10 Round-1 reconstruction")
    commit = git("rev-parse", "HEAD")
    git("push", "origin", "HEAD:" + BRANCH)
    git("fetch", "origin", BRANCH)
    if git("rev-parse", "origin/" + BRANCH) != commit:
        fail("Step-10 closure remote verification failed")
    return commit


def main() -> int:
    print("PREPARE: cleaning only prior generated Step-10 output")
    prepare_repository()

    discovery = json.loads(DISCOVERY.read_text(encoding="utf-8"))
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    classification = json.loads(CLASSIFICATION.read_text(encoding="utf-8"))

    if discovery.get("status") != "PASS":
        fail("Step-10 discovery receipt is not PASS")
    if provenance.get("status") != "PASS":
        fail("Step-10 provenance receipt is not PASS")

    print("VERIFY: historical branch/tag invariants")
    invariants = historical_invariants()

    print("STAGE: verifying all sources before repository installation")
    receipt = build_stage(discovery, evidence, provenance, classification)

    print("INSTALL: all source verification passed; installing staged artifacts")
    install_stage()
    write_import_receipt(receipt)
    verify_repo_scope_before_import_commit()

    print("COMMIT: exact Round-1 artifact import")
    import_commit = commit_import()
    scope = import_scope(import_commit)

    print("CLOSE: writing final Step-10 audit")
    write_closure(import_commit, scope, invariants, receipt)
    closure_commit = commit_closure()

    if STAGE_ROOT.exists():
        shutil.rmtree(STAGE_ROOT)

    print()
    print("STEP10_FINAL=PASS")
    print("STEP10_GOAL_ACHIEVED=TRUE")
    print("PACKAGE_STATES_IMPORTED=6/6")
    print("RUN_RESULTS_IMPORTED=6/6")
    print("BASELINES_IMPORTED=3/3")
    print("BASELINE_AUDIT_DUPLICATES_VERIFIED=" + str(receipt["baseline_audit"]["provenance"]["preserved_copy_count"]))
    print("ROUND1_TERMINAL_CLOSURE=R1.5")
    print("ROUND1_PRODUCTION_GRADE_PASSED=FALSE")
    print("IMPORT_COMMIT=" + import_commit)
    print("CLOSURE_COMMIT=" + closure_commit)
    print("NEXT_BOUNDARY=POST_ROUND1_FACTORY_CONTINUATION")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
