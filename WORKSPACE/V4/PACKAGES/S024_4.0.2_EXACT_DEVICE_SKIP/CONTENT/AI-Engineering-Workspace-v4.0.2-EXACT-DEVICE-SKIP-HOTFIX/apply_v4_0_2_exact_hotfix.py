from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

VERSION = "4.0.2-exact-device-skip-hotfix"
AGENT = Path(
    os.environ.get(
        "AI_WORKSPACE_AGENT",
        r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent",
    )
)
TARGET = AGENT / "engines" / "device_engine.py"

OLD_BLOCK = (
    '                elif answer == "SKIP":\n'
    '                    failures.append(f"Runtime check not verified: {requirement} | {note}")\n'
)

NEW_BLOCK = (
    '                elif answer == "SKIP":\n'
    '                    normalized_requirement = " ".join(requirement.casefold().split())\n'
    '                    is_conditional_rollback_policy = (\n'
    '                        normalized_requirement.startswith("on any ")\n'
    '                        and (\n'
    '                            "runtime failure" in normalized_requirement\n'
    '                            or "desktop or runtime failure" in normalized_requirement\n'
    '                        )\n'
    '                        and (\n'
    '                            "restore" in normalized_requirement\n'
    '                            or "rollback" in normalized_requirement\n'
    '                        )\n'
    '                        and "apk" in normalized_requirement\n'
    '                        and (\n'
    '                            ".kt" in normalized_requirement\n'
    '                            or "source" in normalized_requirement\n'
    '                        )\n'
    '                    )\n'
    '                    if not is_conditional_rollback_policy:\n'
    '                        failures.append(\n'
    '                            f"Runtime check not verified: {requirement} | {note}"\n'
    '                        )\n'
)

class HotfixError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_source(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise HotfixError(f"Could not decode {path}")


def classify(requirement: str, answer: str) -> bool:
    answer = answer.strip().upper()
    if answer == "FAIL":
        return True
    if answer == "PASS":
        return False
    if answer != "SKIP":
        return True

    normalized = " ".join(requirement.casefold().split())
    rollback_policy = (
        normalized.startswith("on any ")
        and (
            "runtime failure" in normalized
            or "desktop or runtime failure" in normalized
        )
        and ("restore" in normalized or "rollback" in normalized)
        and "apk" in normalized
        and (".kt" in normalized or "source" in normalized)
    )
    return not rollback_policy


def run_targeted_acceptance() -> list[str]:
    rollback_requirement = (
        "On any desktop or runtime failure, restore the pre-execution "
        "Screens.kt and the pre-build APK before stopping."
    )
    runtime_requirement = (
        "Grouped device block: launch with Collector Mode enabled, disable it "
        "live and prove Echo Music remains alive."
    )
    fake_policy = "On any runtime failure, verify Echo Music remains alive."

    checks = [
        ("PASS stays successful", not classify(runtime_requirement, "PASS")),
        ("FAIL still fails", classify(runtime_requirement, "FAIL")),
        ("real runtime SKIP still fails", classify(runtime_requirement, "SKIP")),
        ("rollback-policy SKIP is accepted", not classify(rollback_requirement, "SKIP")),
        ("fake policy still fails", classify(fake_policy, "SKIP")),
    ]
    failed = [name for name, passed in checks if not passed]
    if failed:
        raise HotfixError("Targeted acceptance failed: " + "; ".join(failed))
    return [f"[PASS] {name}" for name, _ in checks]


def run_command(command: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd),
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    )


def locate_acceptance_suite() -> Path | None:
    preferred = AGENT / "workspace_acceptance_test.py"
    if preferred.is_file():
        return preferred
    candidates = [
        path
        for path in AGENT.glob("*acceptance*.py")
        if path.is_file() and "test" in path.name.casefold()
    ]
    return candidates[0] if len(candidates) == 1 else None


def main() -> int:
    if not TARGET.is_file():
        raise HotfixError(f"Target file not found: {TARGET}")

    source = read_source(TARGET)
    newline = "\r\n" if "\r\n" in source else "\n"
    old = OLD_BLOCK.replace("\n", newline)
    new = NEW_BLOCK.replace("\n", newline)

    old_count = source.count(old)
    new_count = source.count(new)

    if new_count == 1 and old_count == 0:
        print("AI ENGINEERING WORKSPACE v4.0.2 HOTFIX: ALREADY APPLIED")
        print(f"Target: {TARGET}")
        print(f"SHA-256: {sha256(TARGET)}")
        return 0

    if old_count != 1:
        raise HotfixError(
            f"Expected exactly one confirmed original SKIP branch, found {old_count}. "
            "No files were changed."
        )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup_dir = AGENT.parent / "hotfix-backups" / f"v4.0.2-{stamp}"
    backup_file = backup_dir / "engines" / "device_engine.py"
    backup_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TARGET, backup_file)

    before_hash = sha256(TARGET)
    patched = source.replace(old, new, 1)

    try:
        TARGET.write_text(patched, encoding="utf-8", newline="")

        compile_result = run_command(
            [sys.executable, "-m", "py_compile", str(TARGET)],
            cwd=AGENT,
            timeout=180,
        )
        if compile_result.returncode != 0:
            raise HotfixError("py_compile failed:\n" + compile_result.stdout)

        targeted = run_targeted_acceptance()

        suite = locate_acceptance_suite()
        if suite is None:
            raise HotfixError("Workspace acceptance suite could not be uniquely located.")

        suite_result = run_command(
            [sys.executable, str(suite)],
            cwd=AGENT,
            timeout=1800,
        )
        suite_log = backup_dir / "workspace-acceptance-output.txt"
        suite_log.write_text(suite_result.stdout, encoding="utf-8")
        if suite_result.returncode != 0:
            raise HotfixError(
                f"Workspace acceptance suite failed with exit code "
                f"{suite_result.returncode}. Output: {suite_log}"
            )

        after_hash = sha256(TARGET)
        manifest = {
            "version": VERSION,
            "target": str(TARGET),
            "backup": str(backup_file),
            "before_sha256": before_hash,
            "after_sha256": after_hash,
            "targeted_acceptance": targeted,
            "workspace_acceptance_suite": str(suite),
            "workspace_acceptance_exit_code": suite_result.returncode,
        }
        (backup_dir / "hotfix-manifest.json").write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )
    except Exception:
        shutil.copy2(backup_file, TARGET)
        raise

    print("=" * 72)
    print("AI ENGINEERING WORKSPACE v4.0.2 HOTFIX: PASS")
    print("=" * 72)
    print(f"Patched: {TARGET}")
    print(f"Before SHA-256: {before_hash}")
    print(f"After SHA-256 : {after_hash}")
    for line in targeted:
        print(line)
    print("[PASS] Existing Workspace acceptance suite")
    print(f"Backup: {backup_dir}")
    print()
    print("Correct behavior:")
    print("- PASS real runtime check -> pass")
    print("- FAIL real runtime check -> fail and rollback")
    print("- SKIP real runtime check -> fail")
    print("- SKIP conditional rollback policy -> not applicable")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.TimeoutExpired as error:
        print(f"HOTFIX BLOCKED: command timed out after {error.timeout}s", file=sys.stderr)
        raise SystemExit(2)
    except HotfixError as error:
        print(f"HOTFIX BLOCKED: {error}", file=sys.stderr)
        raise SystemExit(2)
    except Exception as error:
        print(
            f"HOTFIX FAILED SAFELY: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        raise SystemExit(3)
