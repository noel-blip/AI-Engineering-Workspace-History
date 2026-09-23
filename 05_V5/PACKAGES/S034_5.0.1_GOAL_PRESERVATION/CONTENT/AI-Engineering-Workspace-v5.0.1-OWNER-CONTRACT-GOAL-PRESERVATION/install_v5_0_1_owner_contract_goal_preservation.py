from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

VERSION = "v5.0.1-owner-contract-goal-preservation"
AGENT = Path(
    os.environ.get(
        "AI_WORKSPACE_AGENT",
        r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent",
    )
)
ROOT = Path(__file__).resolve().parent
PAYLOAD = ROOT / "payload" / "Agent"

TARGET = "core/execution_engine.py"
OLD_HASH = 'FB88AEE3D37AE97EAFCFEC694F31F5F554359A940318B10712196BE5DC38E793'
NEW_HASH = '9B5495CB1ACEDA8BA86BD4F5E7C71ABEF07D13767AFACC9FE4DBA2A7FEED75C4'
IMMUTABLE_HASHES = {'main.py': '8C6C565338FA1F105F00DB81FA55A984B51FC4CF4A133D9D489B62845A072747', 'core/orchestrator.py': '03E1C28D0AA27EA502F5B14B675CF0540C6C59C6D84914B5C72FDB9EE913E434', 'engines/planning_engine.py': '4F8A081E63B321417001E1ECEAD320D20F43054A6517B754C300E8B90090F831', 'engines/change_engine.py': 'EC1BBCEF93967AB87A47AB41EFF39E8C6DB95427465D687607DE74B95C365905', 'engines/implementation_engine.py': 'CE96970CD6382EE88325FDA3CE469983A82B4EC8073DAB073210C1FDA4A4AEBE', 'engines/code_review_engine.py': 'E3D685054CD6D5C47F2C354F112F843E04C9A3B8EB5CB51C31AF9D0F616E8B71', 'support/owner_contract.py': '80392376D145157808E1EFE131C1F3AE72FFC826348496B6F34FBA42379F3343'}


class Blocked(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def run(command, cwd: Path, timeout: int):
    return subprocess.run(
        command,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def verify(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise Blocked(f"{label} missing: {path}")
    actual = sha256(path)
    if actual != expected:
        raise Blocked(
            f"{label} hash mismatch: {path}\n"
            f"expected={expected}\nactual={actual}"
        )


def classify() -> str:
    target = AGENT / TARGET
    if not target.is_file():
        raise Blocked(f"Active target missing: {target}")
    actual = sha256(target)
    if actual == OLD_HASH:
        return "PRE_RELEASE"
    if actual == NEW_HASH:
        return "INSTALLED"
    raise Blocked(
        "Active execution engine differs from both approved states:\n"
        f"{actual}"
    )


def verify_v500_baseline() -> None:
    for relative, expected in IMMUTABLE_HASHES.items():
        verify(
            AGENT / relative,
            expected,
            f"v5.0.0 baseline {relative}",
        )


def main() -> int:
    if not AGENT.is_dir():
        raise Blocked("Workspace Agent directory is missing.")

    verify(PAYLOAD / TARGET, NEW_HASH, "Release payload")
    state = classify()
    verify_v500_baseline()

    if state == "INSTALLED":
        print(
            "AI ENGINEERING WORKSPACE v5.0.1 "
            "OWNER-CONTRACT GOAL PRESERVATION: ALREADY INSTALLED"
        )
        return 0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup = (
        AGENT.parent
        / "release-backups"
        / f"v5.0.1-owner-contract-goal-preservation-{stamp}"
    )
    backup.mkdir(parents=True)

    active_target = AGENT / TARGET
    backup_target = backup / TARGET
    backup_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(active_target, backup_target)

    try:
        shutil.copy2(PAYLOAD / TARGET, active_target)
        verify(active_target, NEW_HASH, "Installed execution engine")

        compile_result = run(
            [
                sys.executable,
                "-m",
                "py_compile",
                str(active_target),
            ],
            AGENT,
            300,
        )
        (backup / "py-compile-output.txt").write_text(
            compile_result.stdout,
            encoding="utf-8",
        )
        if compile_result.returncode != 0:
            raise Blocked("Python compilation failed.")

        full = run(
            [
                sys.executable,
                str(AGENT / "workspace_acceptance_test.py"),
            ],
            AGENT,
            5400,
        )
        full_log = backup / "workspace-acceptance-output.txt"
        full_log.write_text(full.stdout, encoding="utf-8")
        if full.returncode != 0:
            raise Blocked(
                "Full existing Workspace acceptance failed: "
                + str(full_log)
            )

        focused = run(
            [
                sys.executable,
                str(ROOT / "focused_acceptance.py"),
                "--agent",
                str(AGENT),
            ],
            ROOT,
            900,
        )
        focused_log = backup / "focused-acceptance-output.txt"
        focused_log.write_text(focused.stdout, encoding="utf-8")
        if focused.returncode != 0:
            raise Blocked(
                "Exact failed-path acceptance failed: "
                + str(focused_log)
            )

        verify(active_target, NEW_HASH, "Post-test execution engine")
        verify_v500_baseline()

        manifest = {
            "version": VERSION,
            "installed_utc": datetime.now(timezone.utc).isoformat(),
            "before_sha256": OLD_HASH,
            "after_sha256": NEW_HASH,
            "full_acceptance_exit_code": full.returncode,
            "focused_acceptance_exit_code": focused.returncode,
            "workspace_files_changed": [TARGET],
            "echo_music_changed": False,
            "git_write": False,
            "real_models_used": False,
            "adb_or_phone_used": False,
        }
        (backup / "release-manifest.json").write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )
    except Exception:
        shutil.copy2(backup_target, active_target)
        raise

    print("=" * 72)
    print(
        "AI ENGINEERING WORKSPACE v5.0.1 "
        "OWNER-CONTRACT GOAL PRESERVATION: PASS"
    )
    print("=" * 72)
    print("Exact one-file Workspace replacement: PASS")
    print("Full existing Workspace acceptance suite: PASS")
    print("Original Phase 8 failure reproduced and prevented: PASS")
    print("Exact multiline owner contract preserved: PASS")
    print("ADD/MODIFY scope reparses during implementation: PASS")
    print("Approved CREATE_FILE path reaches patch generation: PASS")
    print("Echo Music changed: NO")
    print("Git write created: NO")
    print("Real models used during installation: NO")
    print("Phone/ADB touched: NO")
    print(f"Backup and evidence: {backup}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.TimeoutExpired as error:
        print(
            f"RELEASE BLOCKED SAFELY: timeout after {error.timeout}s",
            file=sys.stderr,
        )
        print("The previous execution engine was restored.", file=sys.stderr)
        raise SystemExit(2)
    except Blocked as error:
        print("RELEASE BLOCKED SAFELY:", file=sys.stderr)
        print(str(error), file=sys.stderr)
        print("The previous execution engine was restored.", file=sys.stderr)
        raise SystemExit(2)
    except Exception as error:
        print(
            f"RELEASE FAILED SAFELY: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        print("The previous execution engine was restored.", file=sys.stderr)
        raise SystemExit(3)
