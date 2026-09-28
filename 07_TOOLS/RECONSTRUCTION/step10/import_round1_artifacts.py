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

MANIFEST = REPO / "00_INDEX" / "STEP10D_R1_ARTIFACT_IMPORT.json"
DISCOVERY_PUBLIC = REPO / "00_INDEX" / "STEP10_R1_DISCOVERY_RECEIPT.json"
DISCOVERY_LOCAL = USERPROFILE / "WORKSPACE_JOURNEY_RECONSTRUCTION" / "STEP10_R1_DISCOVERY" / "LOCAL_REPORT.json"
EVIDENCE_INDEX = REPO / "00_INDEX" / "STEP10_R1_EVIDENCE_INDEX.json"
PROVENANCE = REPO / "00_INDEX" / "STEP10_R1_PROVENANCE_RECEIPT.json"
CLASSIFICATION = REPO / "00_INDEX" / "STEP10_R1_CLASSIFICATION.json"
RECEIPT = REPO / "00_INDEX" / "STEP10_R1_IMPORT_RECEIPT.json"
DEST = REPO / "08_FACTORY" / "ROUND_1"

ROOTS = [
    USERPROFILE / "Downloads",
    USERPROFILE / "Documents",
    USERPROFILE / "Desktop",
]

STATE_DIRS = {
    "R1":"R1_INITIAL_QUALIFIER",
    "R1_1":"R1_1_PRODUCTION_QUALIFIER_REBUILD",
    "R1_2":"R1_2_PRODUCTION_QUALIFIER_CLOSURE",
    "R1_3":"R1_3_PRODUCTION_CERTIFICATION_CLOSURE",
    "R1_4":"R1_4_FINAL_ROLE_CERTIFICATION_CLOSURE",
    "R1_5":"R1_5_FINAL_ROLE_CONTRACT_CERTIFICATION",
}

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

def git(*args: str, check: bool=True) -> str:
    p=subprocess.run(
        ["git","-C",str(REPO),*args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and p.returncode != 0:
        fail("git "+" ".join(args)+" failed: "+p.stderr.strip())
    return p.stdout.strip()

def sha256_file(path: Path) -> str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    return h.hexdigest()

def tree_records(root: Path):
    dirs=[]
    files=[]
    for base,dirnames,filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        bp=Path(base)
        for d in dirnames:
            p=bp/d
            if p.is_symlink():
                fail("symlink directory not supported: "+str(p))
            dirs.append(["D",p.relative_to(root).as_posix()])
        for n in filenames:
            p=bp/n
            if p.is_symlink():
                fail("symlink file not supported: "+str(p))
            files.append(["F",p.relative_to(root).as_posix(),p.stat().st_size,sha256_file(p)])
    dirs.sort(key=lambda x:x[1])
    files.sort(key=lambda x:x[1])
    return dirs,files

def fingerprint_tree(root: Path) -> dict:
    dirs,files=tree_records(root)
    payload=json.dumps(dirs+files,ensure_ascii=False,separators=(",",":")).encode("utf-8")
    return {
        "file_count":len(files),
        "byte_count":sum(int(x[2]) for x in files),
        "directory_count":len(dirs),
        "tree_sha256":hashlib.sha256(payload).hexdigest(),
    }

def nested_git_paths(root: Path) -> list[str]:
    found=[]
    for base,dirs,_files in os.walk(root):
        if ".git" in dirs:
            found.append((Path(base)/".git").relative_to(root).as_posix())
    return sorted(found)

def create_tree_archive(src: Path,dst: Path) -> dict:
    dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():
        fail("destination already exists: "+str(dst))
    dirs,files=tree_records(src)
    with zipfile.ZipFile(dst,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as zf:
        for _kind,rel in dirs:
            info=zipfile.ZipInfo(str(rel).rstrip("/")+"/",(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=(0o40755<<16)|0x10
            zf.writestr(info,b"")
        for _kind,rel,_size,_sha in files:
            info=zipfile.ZipInfo(str(rel),(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=0o100644<<16
            zf.writestr(info,(src/Path(str(rel))).read_bytes())
    return {"size_bytes":dst.stat().st_size,"sha256":sha256_file(dst)}

def scan_bytes(data: bytes,label: str) -> None:
    for pat in SECRET_PATTERNS:
        if pat.search(data):
            fail("possible credential/private-key material detected in "+label)

def scan_file(path: Path) -> None:
    if path.stat().st_size > 25*1024*1024:
        return
    data=path.read_bytes()
    scan_bytes(data,path.name)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path,"r") as zf:
            bad=zf.testzip()
            if bad is not None:
                fail("ZIP integrity failure: "+path.name+" -> "+str(bad))
            for info in zf.infolist():
                if info.is_dir() or info.file_size > 10*1024*1024:
                    continue
                scan_bytes(zf.read(info.filename),path.name+"::"+info.filename)

def scan_tree(root: Path) -> None:
    for base,_dirs,files in os.walk(root):
        for n in files:
            scan_file(Path(base)/n)

def find_all(name: str) -> list[Path]:
    out={}
    for root in ROOTS:
        if not root.exists():
            continue
        for base,dirs,files in os.walk(root):
            if name in files:
                p=Path(base)/name
                out[str(p.resolve()).lower()]=p
            if name in dirs:
                p=Path(base)/name
                out[str(p.resolve()).lower()]=p
    return sorted(out.values(),key=lambda p:str(p).lower())

def identical_file(name: str,expected_sha: str|None=None) -> tuple[Path,dict]:
    hits=[p for p in find_all(name) if p.is_file()]
    if not hits:
        fail(name+" not found")
    hashes=[(p,sha256_file(p)) for p in hits]
    distinct=sorted({h for _p,h in hashes})
    if len(distinct)!=1:
        fail(name+" has differing preserved copies")
    if expected_sha and distinct[0]!=expected_sha:
        fail(name+" SHA-256 differs from prior evidence")
    return hits[0],{
        "preserved_copy_count":len(hits),
        "all_copies_byte_identical":True,
        "sha256":distinct[0],
    }

def classify_extracted_dirs(name: str) -> tuple[list[tuple[Path,dict]],dict]:
    hits=[p for p in find_all(name) if p.is_dir()]
    if not hits:
        fail(name+" extracted directory not found")

    items=[]
    for p in hits:
        fp=fingerprint_tree(p)
        items.append((p,fp))

    # Full tree identity includes empty-directory topology.
    full_groups={}
    for p,fp in items:
        key=(
            fp["file_count"],
            fp["byte_count"],
            fp["directory_count"],
            fp["tree_sha256"],
        )
        full_groups.setdefault(key,[]).append(p)

    # File-content identity ignores directory-only topology. This lets us
    # distinguish a harmless empty-directory extraction difference from a
    # real file-content divergence, without collapsing the variants.
    file_maps=[]
    for p,_fp in items:
        _dirs,files=tree_records(p)
        file_payload=json.dumps(files,ensure_ascii=False,separators=(",",":")).encode("utf-8")
        file_maps.append({
            "path":p,
            "file_count":len(files),
            "byte_count":sum(int(x[2]) for x in files),
            "file_tree_sha256":hashlib.sha256(file_payload).hexdigest(),
        })

    file_keys={
        (x["file_count"],x["byte_count"],x["file_tree_sha256"])
        for x in file_maps
    }

    variants=[]
    for index,(key,paths) in enumerate(
        sorted(full_groups.items(),key=lambda kv:(kv[0][3],str(kv[1][0]).lower())),
        start=1,
    ):
        fp={
            "file_count":key[0],
            "byte_count":key[1],
            "directory_count":key[2],
            "tree_sha256":key[3],
        }
        variants.append({
            "variant_id":"VARIANT_"+str(index),
            "preserved_copy_count":len(paths),
            "fingerprint":fp,
            "representative":sorted(paths,key=lambda p:str(p).lower())[0],
        })

    return items,{
        "preserved_copy_count":len(hits),
        "variant_count":len(variants),
        "all_file_content_identical":len(file_keys)==1,
        "directory_topology_differs":len(full_groups)>1 and len(file_keys)==1,
        "file_content_differs":len(file_keys)>1,
        "variants":[
            {
                "variant_id":v["variant_id"],
                "preserved_copy_count":v["preserved_copy_count"],
                "fingerprint":v["fingerprint"],
            }
            for v in variants
        ],
        "_variant_representatives":variants,
    }

def copy_file(src: Path,dst: Path) -> None:
    dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():
        fail("destination already exists: "+str(dst))
    shutil.copyfile(src,dst)

def copy_tree(src: Path,dst: Path) -> None:
    if dst.exists():
        fail("destination already exists: "+str(dst))
    shutil.copytree(src,dst,copy_function=shutil.copyfile)

def prepare() -> None:
    if git("status","--porcelain"):
        fail("local repository has uncommitted changes")
    git("fetch","origin")
    if git("rev-parse","--abbrev-ref","HEAD")!=BRANCH:
        git("switch",BRANCH)
    git("merge","--ff-only","origin/"+BRANCH)
    if git("status","--porcelain"):
        fail("worktree dirty after branch preparation")

def core_expected_tree(source: dict) -> dict:
    return {
        "file_count":source["file_count"],
        "byte_count":source["byte_count"],
        "directory_count":source["directory_count"],
        "tree_sha256":source["tree_sha256"],
    }

def main() -> int:
    prepare()

    manifest=json.loads(MANIFEST.read_text(encoding="utf-8"))
    discovery=json.loads(DISCOVERY_PUBLIC.read_text(encoding="utf-8"))
    evidence=json.loads(EVIDENCE_INDEX.read_text(encoding="utf-8"))
    provenance=json.loads(PROVENANCE.read_text(encoding="utf-8"))
    classification=json.loads(CLASSIFICATION.read_text(encoding="utf-8"))

    if discovery.get("status")!="PASS":
        fail("Step-10 discovery is not PASS")
    if provenance.get("status")!="PASS":
        fail("Step-10 provenance is not PASS")

    receipt={
        "schema":"workspace-step10-r1-import-receipt-1",
        "status":"IN_PROGRESS",
        "package_states":{},
        "baselines":{},
        "baseline_audit":{},
        "historical_acceptance_inferred":False,
    }

    package_map=manifest["package_ids"]
    result_map=manifest["results"]
    marker_map=manifest["result_markers"]

    for state_id,package_name in package_map.items():
        state_root=DEST/STATE_DIRS[state_id]
        package_expected=discovery["expected_packages"][package_name]["copies"][0]
        package_src,package_dups=identical_file(package_name,package_expected["sha256"])
        extracted_items,extracted_dups=classify_extracted_dirs(Path(package_name).stem)

        scan_file(package_src)
        for extracted_src,_fp in extracted_items:
            scan_tree(extracted_src)

        package_dst=state_root/"PACKAGE"/package_name
        copy_file(package_src,package_dst)
        if sha256_file(package_dst)!=package_expected["sha256"]:
            fail(state_id+" package destination hash mismatch")

        if extracted_dups["file_content_differs"]:
            fail(state_id+" preserved extracted package variants differ in file content")

        variant_records=[]
        variant_reps=extracted_dups.pop("_variant_representatives")
        if len(variant_reps)==1:
            extracted_src=variant_reps[0]["representative"]
            source_tree=fingerprint_tree(extracted_src)
            nested=nested_git_paths(extracted_src)
            if nested:
                archive_dst=state_root/"EXTRACTED_PACKAGE_TREE_ARCHIVE.zip"
                archive_info=create_tree_archive(extracted_src,archive_dst)
                variant_records.append({
                    "variant_id":variant_reps[0]["variant_id"],
                    "representation":"EXACT_LOGICAL_TREE_ARCHIVE",
                    "nested_git_paths":nested,
                    "source_tree":source_tree,
                    "archive":archive_info,
                })
            else:
                extracted_dst=state_root/"EXTRACTED_PACKAGE"
                copy_tree(extracted_src,extracted_dst)
                copied_tree=fingerprint_tree(extracted_dst)
                if copied_tree!=source_tree:
                    fail(state_id+" extracted package tree mismatch")
                variant_records.append({
                    "variant_id":variant_reps[0]["variant_id"],
                    "representation":"DIRECT_BROWSABLE_TREE",
                    "source_tree":source_tree,
                    "destination_tree":copied_tree,
                })
        else:
            # Divergent directory-only topology must be preserved, not merged.
            # Each unique logical tree gets its own exact archive.
            for v in variant_reps:
                extracted_src=v["representative"]
                source_tree=fingerprint_tree(extracted_src)
                nested=nested_git_paths(extracted_src)
                archive_dst=state_root/"EXTRACTED_PACKAGE_VARIANTS"/(v["variant_id"]+".zip")
                archive_info=create_tree_archive(extracted_src,archive_dst)
                variant_records.append({
                    "variant_id":v["variant_id"],
                    "representation":"EXACT_LOGICAL_TREE_ARCHIVE",
                    "nested_git_paths":nested,
                    "source_tree":source_tree,
                    "archive":archive_info,
                })

        extracted_repr={
            "representation":"MULTI_VARIANT" if len(variant_records)>1 else variant_records[0]["representation"],
            "provenance":extracted_dups,
            "variants":variant_records,
        }

        result_name=result_map[state_id]
        if state_id=="R1":
            expected_result_sha=provenance["original_r1_result"]["sha256"]
        else:
            label=state_id.replace("_",".")
            expected_result_sha=evidence["result_pairs"][label]["zip"]["sha256"]

        result_src,result_dups=identical_file(result_name,expected_result_sha)
        scan_file(result_src)
        result_dst=state_root/"RESULT"/result_name
        copy_file(result_src,result_dst)
        if sha256_file(result_dst)!=expected_result_sha:
            fail(state_id+" result destination hash mismatch")

        markers=[]
        if state_id in marker_map:
            marker_name=marker_map[state_id]
            marker_src,marker_dups=identical_file(marker_name)
            scan_file(marker_src)
            marker_dst=state_root/"RESULT"/marker_name
            copy_file(marker_src,marker_dst)
            markers.append({
                "filename":marker_name,
                "size_bytes":marker_src.stat().st_size,
                "sha256":sha256_file(marker_src),
                "duplicate_provenance":marker_dups,
            })

        receipt["package_states"][state_id]={
            "classification":classification["packages"].get(state_id.replace("_","."),classification["packages"].get(state_id)),
            "package":{
                "filename":package_name,
                "size_bytes":package_src.stat().st_size,
                "sha256":sha256_file(package_src),
                "duplicate_provenance":package_dups,
            },
            "extracted_package":extracted_repr,
            "result":{
                "filename":result_name,
                "size_bytes":result_src.stat().st_size,
                "sha256":sha256_file(result_src),
                "duplicate_provenance":result_dups,
            },
            "result_markers":markers,
        }

    for baseline_name in manifest["baselines"]:
        discovery_items=[
            x for x in discovery["related_candidates"]
            if x.get("basename")==baseline_name and x.get("kind")=="file"
        ]
        if len(discovery_items)!=1:
            fail(baseline_name+" not uniquely represented in discovery receipt")
        expected_sha=discovery_items[0]["sha256"]
        src,dups=identical_file(baseline_name,expected_sha)
        scan_file(src)
        dst=DEST/"BASELINES"/baseline_name
        copy_file(src,dst)
        if sha256_file(dst)!=expected_sha:
            fail(baseline_name+" destination hash mismatch")
        receipt["baselines"][baseline_name]={
            "size_bytes":src.stat().st_size,
            "sha256":expected_sha,
            "duplicate_provenance":dups,
            "classification":"SEALED_BASELINE_DISTINCT_FROM_RESULT_ACCEPTANCE",
        }

    audit_expected=provenance["baseline_audit"]["sha256"]
    audit_src,audit_dups=identical_file(manifest["baseline_audit"],audit_expected)
    scan_file(audit_src)
    audit_dst=DEST/"BASELINES"/manifest["baseline_audit"]
    copy_file(audit_src,audit_dst)
    if sha256_file(audit_dst)!=audit_expected:
        fail("baseline audit destination hash mismatch")
    receipt["baseline_audit"]={
        "filename":manifest["baseline_audit"],
        "size_bytes":audit_src.stat().st_size,
        "sha256":audit_expected,
        "duplicate_provenance":audit_dups,
        "logical_document_count":1,
    }

    receipt["status"]="PASS"
    RECEIPT.write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")

    allowed_prefix="08_FACTORY/ROUND_1/"
    receipt_rel=RECEIPT.relative_to(REPO).as_posix()
    changed=git("status","--porcelain=v1").splitlines()
    unexpected=[]
    for line in changed:
        path=line[3:].replace("\\","/")
        if not (path.startswith(allowed_prefix) or path==receipt_rel):
            unexpected.append(path)
    if unexpected:
        fail("unexpected repository changes: "+repr(unexpected))

    git("add","--","08_FACTORY/ROUND_1",receipt_rel)
    staged=git("diff","--cached","--name-only").splitlines()
    if not staged:
        fail("nothing staged")
    if any(not (p.startswith(allowed_prefix) or p==receipt_rel) for p in staged):
        fail("unexpected staged path")

    git("commit","-m","Import exact Factory Round-1 lineage artifacts")
    commit=git("rev-parse","HEAD")
    git("push","origin","HEAD:"+BRANCH)
    git("fetch","origin",BRANCH)
    if git("rev-parse","origin/"+BRANCH)!=commit:
        fail("remote verification failed")

    print()
    print("STEP10D_R1_IMPORT=PASS")
    print("PACKAGE_STATES_IMPORTED=6/6")
    print("RUN_RESULTS_IMPORTED=6/6")
    print("BASELINES_IMPORTED=3/3")
    print("BASELINE_AUDIT_DUPLICATES_VERIFIED="+str(audit_dups["preserved_copy_count"]))
    print("ROUND1_TERMINAL_CLOSURE=R1.5")
    print("ROUND1_PRODUCTION_GRADE_PASSED=FALSE")
    print("IMPORT_COMMIT="+commit)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
