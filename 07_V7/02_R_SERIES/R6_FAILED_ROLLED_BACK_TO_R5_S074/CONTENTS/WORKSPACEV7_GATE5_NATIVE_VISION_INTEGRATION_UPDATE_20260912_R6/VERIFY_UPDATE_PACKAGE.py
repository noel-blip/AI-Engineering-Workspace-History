from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent))
    args = parser.parse_args()
    root = Path(args.root).resolve()
    manifest_path = root / "UPDATE_MANIFEST.json"
    data = json.loads(manifest_path.read_text("utf-8"))
    if data.get("schema") != "workspace-v7-small-transactional-update-1":
        raise SystemExit("Unsupported update manifest schema")

    supplied = data.get("manifest_sha256")
    canonical = json.dumps(
        {k: v for k, v in data.items() if k != "manifest_sha256"},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    calculated = hashlib.sha256(canonical).hexdigest()
    if supplied != calculated:
        raise SystemExit("UPDATE_MANIFEST seal mismatch")

    expected_payload = {item["path"] for item in data["files"]}
    actual_payload = {
        p.relative_to(root / "payload").as_posix()
        for p in (root / "payload").rglob("*")
        if p.is_file()
    }
    if expected_payload != actual_payload:
        raise SystemExit(
            f"Payload file set mismatch: missing={sorted(expected_payload-actual_payload)} "
            f"unexpected={sorted(actual_payload-expected_payload)}"
        )
    for item in data["files"]:
        p = root / "payload" / item["path"]
        if p.stat().st_size != item["post_size_bytes"]:
            raise SystemExit(f"Payload size mismatch: {item['path']}")
        if sha256(p) != item["post_sha256"]:
            raise SystemExit(f"Payload SHA-256 mismatch: {item['path']}")

    control_records = data.get("control_files")
    if not isinstance(control_records, list) or not control_records:
        raise SystemExit("Control-file seal is missing")
    expected_controls = set()
    for item in control_records:
        relative = item.get("path")
        if not isinstance(relative, str) or not relative or relative.startswith(("/", "\\")) or ".." in Path(relative).parts:
            raise SystemExit("Invalid control-file path in manifest")
        expected_controls.add(relative)
        p = root / relative
        if not p.is_file():
            raise SystemExit(f"Control file missing: {relative}")
        if p.stat().st_size != int(item["size_bytes"]):
            raise SystemExit(f"Control file size mismatch: {relative}")
        if sha256(p) != item["sha256"]:
            raise SystemExit(f"Control file SHA-256 mismatch: {relative}")

    required_controls = {
        "README-FIRST.md",
        "RUN_PYTHON_GATE.py",
        "RUN_UPDATE.cmd",
        "UPDATE_PLAN.md",
        "UPDATE_WORKSPACE_GATE5_VISION.ps1",
        "tools/run_gate5_visual_navigation_probe.py",
        "VERIFY_UPDATE_PACKAGE.py",
    }
    if expected_controls != required_controls:
        raise SystemExit(
            f"Control-file set mismatch: missing={sorted(required_controls-expected_controls)} "
            f"unexpected={sorted(expected_controls-required_controls)}"
        )

    updater_text = (root / "UPDATE_WORKSPACE_GATE5_VISION.ps1").read_text("ascii")
    if "[IO.File]::Replace($TempDestination, $Destination, $null)" in updater_text:
        raise SystemExit("Unsafe PowerShell 5.1 null File.Replace backup-path call is forbidden")
    required_updater_markers = {
        "function Invoke-AtomicReplace",
        "function Test-AtomicReplacePrimitive",
        "function Recover-KnownFailedUpdateResidue",
        "[IO.File]::Replace($PreparedSource, $Destination, $TransientBackup)",
        "run_gate5_visual_navigation_probe.py",
        "_require_visual_dependencies",
        "validate-native-vision",
        "native-vision-device-probe",
    }
    missing_markers = sorted(marker for marker in required_updater_markers if marker not in updater_text)
    if missing_markers:
        raise SystemExit(f"Updater atomic-replace safety markers missing: {missing_markers}")

    probe_text = (root / "tools" / "run_gate5_visual_navigation_probe.py").read_text("utf-8")
    required_probe_markers = {
        'purpose="visual"' if False else "LocalModelEchoNavigationPlanner",
        "expected_node_id",
        "screenshot_sha256",
        "phone_used",
        "echo_modified",
    }
    missing_probe_markers = sorted(marker for marker in required_probe_markers if marker not in probe_text)
    if missing_probe_markers:
        raise SystemExit(f"Gate-5 visual-navigation probe markers missing: {missing_probe_markers}")

    print(
        json.dumps(
            {
                "verified": True,
                "update_id": data["update_id"],
                "payload_files": len(data["files"]),
                "control_files": len(control_records),
                "manifest_sha256": supplied,
                "expected_test_count": data["expected_test_count"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
