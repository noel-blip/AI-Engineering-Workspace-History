from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

EXPECTED_TEST_COUNT = 439
REQUIRED_CONTROLS = {
    "README-FIRST.md",
    "RUN_PYTHON_GATE.py",
    "RUN_RESUME_AUTONOMOUS_ECHO.cmd",
    "RUN_UPDATE.cmd",
    "UPDATE_PLAN.md",
    "UPDATE_WORKSPACE_R8_ADB_RESILIENCE.ps1",
    "VERIFY_UPDATE_PACKAGE.py",
    "run_autonomous_echo_r8.py",
    "tools/run_r8_adb_resilience_probe.py",
}
REQUIRED_PAYLOAD = {
    "workspace/device_verify.py",
    "tests/test_device_faults.py",
    "RELEASE_MANIFEST.json",
}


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
    if supplied != hashlib.sha256(canonical).hexdigest():
        raise SystemExit("UPDATE_MANIFEST seal mismatch")
    if int(data.get("expected_test_count", -1)) != EXPECTED_TEST_COUNT:
        raise SystemExit(f"R8 must seal the exact {EXPECTED_TEST_COUNT}-test count")
    if data.get("expected_release_id") != "AI-ENGINEERING-WORKSPACE-V7-GATE5-NATIVE-VISION-BOUNDED-PROTOCOL-SMALL-UPDATE-20260912-R7":
        raise SystemExit("R8 preimage must be exact R7")
    if data.get("target_release_id") != "AI-ENGINEERING-WORKSPACE-V7-ADB-RESILIENCE-EXACT-INSTALLED-SKIP-SMALL-UPDATE-20260913-R8":
        raise SystemExit("Unexpected R8 target release")
    if bool(data.get("echo_music_mutation_allowed")):
        raise SystemExit("Echo Music mutation must remain forbidden")

    expected_payload = {item["path"] for item in data["files"]}
    actual_payload = {
        p.relative_to(root / "payload").as_posix()
        for p in (root / "payload").rglob("*")
        if p.is_file()
    }
    if expected_payload != REQUIRED_PAYLOAD or actual_payload != REQUIRED_PAYLOAD:
        raise SystemExit(
            f"Payload file set mismatch: manifest={sorted(expected_payload)} actual={sorted(actual_payload)}"
        )
    for item in data["files"]:
        p = root / "payload" / item["path"]
        if p.stat().st_size != int(item["post_size_bytes"]):
            raise SystemExit(f"Payload size mismatch: {item['path']}")
        if sha256(p) != item["post_sha256"]:
            raise SystemExit(f"Payload SHA-256 mismatch: {item['path']}")

    controls = data.get("control_files")
    if not isinstance(controls, list):
        raise SystemExit("Control-file seal is missing")
    expected_controls = {item["path"] for item in controls}
    if expected_controls != REQUIRED_CONTROLS:
        raise SystemExit(
            f"Control-file set mismatch: missing={sorted(REQUIRED_CONTROLS-expected_controls)} "
            f"unexpected={sorted(expected_controls-REQUIRED_CONTROLS)}"
        )
    for item in controls:
        p = root / item["path"]
        if not p.is_file():
            raise SystemExit(f"Control file missing: {item['path']}")
        if p.stat().st_size != int(item["size_bytes"]):
            raise SystemExit(f"Control file size mismatch: {item['path']}")
        if sha256(p) != item["sha256"]:
            raise SystemExit(f"Control file SHA-256 mismatch: {item['path']}")

    updater = (root / "UPDATE_WORKSPACE_R8_ADB_RESILIENCE.ps1").read_text("ascii")
    required_updater_markers = (
        "function Invoke-AtomicReplace",
        "function Recover-KnownFailedUpdateResidue",
        "function Run-PreinstallGates",
        "function Run-PostinstallGates",
        "run_r8_adb_resilience_probe.py",
        "validate-local-models",
        "self-test",
        "ROLLBACK_VERIFICATION=PASS",
    )
    for marker in required_updater_markers:
        if marker not in updater:
            raise SystemExit(f"Updater marker missing: {marker}")
    forbidden_updater = ("native-vision-device-probe", "run_gate5_visual_navigation_probe.py")
    for marker in forbidden_updater:
        if marker in updater:
            raise SystemExit(f"R8 updater contains unrelated expensive vision gate: {marker}")

    device_text = (root / "payload" / "workspace" / "device_verify.py").read_text("utf-8")
    for marker in (
        "SKIPPED_EXACT_MATCH",
        "_probe_exact_installed_artifact",
        "_install_exact_apk",
        "not found",
    ):
        if marker not in device_text:
            raise SystemExit(f"R8 device-verifier marker missing: {marker}")

    tests_text = (root / "payload" / "tests" / "test_device_faults.py").read_text("utf-8")
    for marker in (
        "test_serial_quoted_device_not_found_reconnects_exact_device_once_then_retries",
        "test_exact_preinstalled_apk_skips_reinstall_and_preserves_verified_identity",
        "test_streamed_install_transport_loss_probes_reconnect_and_retries_once",
    ):
        if marker not in tests_text:
            raise SystemExit(f"R8 regression missing: {marker}")

    resume = (root / "run_autonomous_echo_r8.py").read_text("utf-8")
    if data["target_release_id"] not in resume or data["target_release_manifest_seal"] not in resume:
        raise SystemExit("Included autonomous-resume harness is not bound to exact R8")

    print(json.dumps({
        "verified": True,
        "update_id": data["update_id"],
        "payload_files": len(data["files"]),
        "control_files": len(controls),
        "manifest_sha256": supplied,
        "expected_test_count": data["expected_test_count"],
        "target_release_id": data["target_release_id"],
        "resume_harness": "INCLUDED_ATTENDED_DEVICE_CONTROL",
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
