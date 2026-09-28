from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace-root", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    workspace_root = Path(args.workspace_root).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(workspace_root))

    from workspace.device_verify import RealADBTransport, _validate_png, device_inventory, find_adb, select_device
    from workspace.io_utils import atomic_write_bytes, atomic_write_json, sha256_bytes, utc_now

    adb = find_adb()
    selection = select_device(device_inventory(adb))
    if not selection.ready or not selection.serial:
        raise SystemExit(selection.reason)

    serial = selection.serial
    transport = RealADBTransport(adb, serial, log_dir=output_dir / "adb")

    # Read-only evidence only. The command list below contains capture/query operations only.
    screenshot = transport.run_bytes(["exec-out", "screencap", "-p"], timeout=60)
    width, height = _validate_png(screenshot)
    atomic_write_bytes(output_dir / "device-screenshot.png", screenshot)

    window = transport.run(["shell", "dumpsys", "window", "windows"], timeout=60)
    if not window.success:
        raise SystemExit("Could not read foreground-window evidence")
    atomic_write_bytes(output_dir / "foreground-window.txt", window.stdout.encode("utf-8"))

    dump = transport.run(["shell", "uiautomator", "dump", "/sdcard/window.xml"], timeout=90)
    if not dump.success:
        raise SystemExit("Could not create UI hierarchy evidence")
    xml = transport.run(["shell", "cat", "/sdcard/window.xml"], timeout=60)
    if not xml.success or not xml.stdout.strip():
        raise SystemExit("Could not read UI hierarchy evidence")
    atomic_write_bytes(output_dir / "ui-hierarchy.xml", xml.stdout.encode("utf-8"))

    result = {
        "schema": "workspace-v7-readonly-adb-device-proof-1",
        "created_utc": utc_now(),
        "status": "PASS",
        "phone_accessed_via_adb": True,
        "adb_access_mode": "READ_ONLY_CAPTURE",
        "visible_screen_change_expected": False,
        "serial": serial,
        "dimensions": {"width": width, "height": height},
        "screenshot_sha256": sha256_bytes(screenshot),
        "foreground_window_sha256": sha256_bytes(window.stdout.encode("utf-8")),
        "ui_hierarchy_sha256": sha256_bytes(xml.stdout.encode("utf-8")),
        "mutating_commands_performed": [],
    }
    atomic_write_json(output_dir / "readonly-device-proof.json", result)
    print("PHONE READ-ONLY ADB ACCESS: PASS")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
