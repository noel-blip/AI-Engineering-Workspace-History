from __future__ import annotations

import argparse
import json
import sys
import unittest
from pathlib import Path

TEST_NAMES = [
    "test_device_faults.DeviceFaultTests.test_serial_quoted_device_not_found_reconnects_exact_device_once_then_retries",
    "test_device_faults.DeviceFaultTests.test_exact_preinstalled_apk_skips_reinstall_and_preserves_verified_identity",
    "test_device_faults.DeviceFaultTests.test_streamed_install_transport_loss_probes_reconnect_and_retries_once",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace-root", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    root = Path(args.workspace_root).resolve()
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(root / "tests"))

    from workspace.device_verify import DeviceVerifier

    exact_real_error = "adb.exe: device 'IRK7QGBEMB4D4XAE' not found"
    if not DeviceVerifier._disconnect_text(exact_real_error):
        raise SystemExit("R8 exact quoted-serial disconnect signature is not recognized")

    suite = unittest.defaultTestLoader.loadTestsFromNames(TEST_NAMES)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    record = {
        "schema": "workspace-v7-r8-adb-resilience-probe-1",
        "workspace_root": str(root),
        "exact_real_disconnect_text": exact_real_error,
        "exact_real_disconnect_recognized": True,
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "status": "PASS" if result.wasSuccessful() else "FAIL",
        "tested_behaviors": [
            "quoted_serial_device_not_found_reconnects_exact_device_once",
            "exact_preinstalled_apk_skips_reinstall",
            "ambiguous_streamed_install_failure_probes_transport_and_retries_after_exact_device_reconnect",
        ],
    }
    (output / "R8_ADB_RESILIENCE_PROBE.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    if not result.wasSuccessful():
        return 2
    print("R8 ADB RESILIENCE PROBE: PASS")
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
