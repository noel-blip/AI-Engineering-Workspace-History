from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone

VERSION = "v4.2.1-r2-task-intent-isolation"
AGENT = Path(os.environ.get(
    "AI_WORKSPACE_AGENT",
    r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent",
))
REPO = Path(os.environ.get(
    "ECHO_MUSIC_REPO",
    r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main",
))
ROOT = Path(__file__).resolve().parent
PAYLOAD = ROOT / "payload" / "Agent"
FOCUSED = ROOT / "task_intent_isolation_acceptance.py"

OLD_HASHES = {'engines/investigation_engine.py': '9F69BE76263513DAE0E1E0D51D6AB698C496B53FD1E84D2A71E69FCBE4673FEB', 'integrations/ai_collaboration.py': '27272A8379241A0F1E5F5A3836324D4819C2093418850D18E09083D5CD2DDE75', 'workspace_acceptance_test.py': '8C5380AC6D96141547E668BAA8E4146795F92CD8437D97C91438A8B139BB335C'}
NEW_HASHES = {'support/task_intent.py': '880BCE70FA2C8144ADB1B6BAB238E96D2F3C834E7111B006F76B99F438637F5F', 'engines/investigation_engine.py': '991A7F70E3CAD0896F8D53BDC1FB43754A7F9CB0F13FC0665202380832EA9EDF', 'integrations/ai_collaboration.py': 'D0165B440D5AF8B2178DB6296A5216E82DCFD18A331A4628306DB522637807A1', 'workspace_acceptance_test.py': '5717D843108E6CB93889A430F36855A70E5762D915AE1A973983A5A765045174'}
IMMUTABLE = {'main.py': '7DCC9477322EF01BA4F2D64421B1FCE1D611D1E9C88ADA9BA89EC316635C46D8', 'support/project_boundary.py': 'FC63CB32D3655BEAEFAFF76B26CC78EBBF999CDDF92F5352CC90A85FB27363FA', 'support/source_finder.py': '12256277E0F28F8DF885A82E3EC2BCBB41C4CF68C887174F0A7489E4345DED35', 'support/project_loader.py': 'E7B179BDFD5AA7C5EBC4A012B4E20DD2D76C77228C692D2A86BB7F04D0287D6E', 'support/project_docs.py': '826955133AFBBC416D2DF4221489A8CE7A3FCC70AB1B4A90D9A7BDFAFB858FB0', 'engines/code_review_engine.py': '0207DD18D90E18465BB5854E9204546A07E62095B6B3C9C1D10AF4501C4FB41D'}
EXPECTED_REPO_HEAD = '3ff05fc21552aec3d044fc2ef84c75a1588fb70d'
EXPECTED_REPO_STATUS = {'?? app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt', ' M app/src/main/kotlin/com/music/echo/MainActivity.kt', ' M app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt', ' M app/src/main/kotlin/com/music/echo/App.kt'}
EXPECTED_APK_SHA = '29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09'
EXPECTED_APK_SIZE = 77486709

EXISTING_TARGETS = [
    "engines/investigation_engine.py",
    "integrations/ai_collaboration.py",
    "workspace_acceptance_test.py",
]
NEW_TARGET = "support/task_intent.py"
ALL_TARGETS = [NEW_TARGET, *EXISTING_TARGETS]
APK = Path("app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk")


class Blocked(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def verify(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise Blocked(f"{label} missing: {path}")
    actual = sha256(path)
    if actual != expected:
        raise Blocked(
            f"{label} changed since evidence collection: {path}\n"
            f"expected={expected}\nactual={actual}"
        )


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


def classify() -> str:
    old_count = 0
    new_count = 0
    unexpected = []

    for relative in EXISTING_TARGETS:
        path = AGENT / relative
        if not path.is_file():
            unexpected.append(f"{relative}: missing")
            continue
        actual = sha256(path)
        if actual == OLD_HASHES[relative]:
            old_count += 1
        elif actual == NEW_HASHES[relative]:
            new_count += 1
        else:
            unexpected.append(f"{relative}: unexpected {actual}")

    new_path = AGENT / NEW_TARGET
    if not new_path.exists():
        old_count += 1
    elif not new_path.is_file():
        unexpected.append(f"{NEW_TARGET}: exists but is not a file")
    elif sha256(new_path) == NEW_HASHES[NEW_TARGET]:
        new_count += 1
    else:
        unexpected.append(f"{NEW_TARGET}: unexpected {sha256(new_path)}")

    if unexpected:
        raise Blocked("Active targets differ from approved states:\n- " + "\n- ".join(unexpected))
    if old_count == len(ALL_TARGETS):
        return "PRE_RELEASE"
    if new_count == len(ALL_TARGETS):
        return "INSTALLED"
    raise Blocked("Partial v4.2.1-R2 installation detected.")


def verify_workspace_baseline() -> None:
    for relative, expected in IMMUTABLE.items():
        verify(AGENT / relative, expected, f"Workspace baseline {relative}")


def verify_echo_state() -> None:
    head = run(["git", "rev-parse", "HEAD"], REPO, 60)
    if head.returncode != 0 or head.stdout.strip().lower() != EXPECTED_REPO_HEAD:
        raise Blocked("Echo Music Git HEAD changed:\n" + head.stdout)

    status = run(["git", "status", "--porcelain=v1"], REPO, 60)
    actual = {line.rstrip() for line in status.stdout.splitlines() if line.strip()}
    if status.returncode != 0 or actual != EXPECTED_REPO_STATUS:
        raise Blocked(
            "Echo Music working state changed.\nExpected:\n- "
            + "\n- ".join(sorted(EXPECTED_REPO_STATUS))
            + "\nActual:\n- "
            + "\n- ".join(sorted(actual))
        )

    apk = REPO / APK
    verify(apk, EXPECTED_APK_SHA, "Verified Phase 7 APK")
    if apk.stat().st_size != EXPECTED_APK_SIZE:
        raise Blocked(
            f"Verified APK size changed: expected={EXPECTED_APK_SIZE}, actual={apk.stat().st_size}"
        )
    with zipfile.ZipFile(apk, "r") as archive:
        if archive.testzip() is not None:
            raise Blocked("Verified APK archive integrity failed.")
        names = archive.namelist()
        if "AndroidManifest.xml" not in names:
            raise Blocked("Verified APK manifest is missing.")
        if not any(
            name == "classes.dex" or (name.startswith("classes") and name.endswith(".dex"))
            for name in names
        ):
            raise Blocked("Verified APK dex is missing.")


def restore(backup: Path) -> None:
    for relative in EXISTING_TARGETS:
        source = backup / relative
        target = AGENT / relative
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    new_path = AGENT / NEW_TARGET
    if new_path.exists():
        new_path.unlink()


def install() -> int:
    if not AGENT.is_dir() or not REPO.is_dir():
        raise Blocked("Workspace or Echo Music repository is missing.")

    for relative, expected in NEW_HASHES.items():
        verify(PAYLOAD / relative, expected, f"Payload {relative}")

    state = classify()
    verify_workspace_baseline()
    verify_echo_state()

    if state == "INSTALLED":
        print("=" * 72)
        print("AI ENGINEERING WORKSPACE v4.2.1-R2 TASK INTENT ISOLATION: ALREADY INSTALLED")
        print("=" * 72)
        return 0

    for relative, expected in OLD_HASHES.items():
        verify(AGENT / relative, expected, f"Pre-release target {relative}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup = AGENT.parent / "release-backups" / f"v4.2.1-r2-task-intent-isolation-{stamp}"
    backup.mkdir(parents=True)

    for relative in EXISTING_TARGETS:
        source = AGENT / relative
        destination = backup / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    try:
        for relative in ALL_TARGETS:
            source = PAYLOAD / relative
            destination = AGENT / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

        for relative, expected in NEW_HASHES.items():
            verify(AGENT / relative, expected, f"Installed {relative}")

        compile_result = run(
            [
                sys.executable,
                "-m",
                "py_compile",
                str(AGENT / "support/task_intent.py"),
                str(AGENT / "engines/investigation_engine.py"),
                str(AGENT / "integrations/ai_collaboration.py"),
                str(AGENT / "workspace_acceptance_test.py"),
            ],
            AGENT,
            180,
        )
        compile_log = backup / "py-compile-output.txt"
        compile_log.write_text(compile_result.stdout, encoding="utf-8")
        if compile_result.returncode != 0:
            raise Blocked(f"py_compile failed: {compile_log}")

        full = run([sys.executable, str(AGENT / "workspace_acceptance_test.py")], AGENT, 4200)
        full_log = backup / "workspace-acceptance-output.txt"
        full_log.write_text(full.stdout, encoding="utf-8")
        if full.returncode != 0:
            raise Blocked(f"Full Workspace acceptance failed: {full_log}")

        focused = run([sys.executable, str(FOCUSED), "--agent", str(AGENT)], AGENT, 1200)
        focused_log = backup / "task-intent-output.txt"
        focused_log.write_text(focused.stdout, encoding="utf-8")
        if focused.returncode != 0:
            raise Blocked(f"Focused task-intent acceptance failed: {focused_log}")

        verify_workspace_baseline()
        verify_echo_state()
        for relative, expected in NEW_HASHES.items():
            verify(AGENT / relative, expected, f"Post-test {relative}")

        manifest = {
            "version": VERSION,
            "installed_utc": datetime.now(timezone.utc).isoformat(),
            "before_sha256": OLD_HASHES,
            "after_sha256": NEW_HASHES,
            "full_acceptance_exit_code": full.returncode,
            "focused_acceptance_exit_code": focused.returncode,
            "echo_music_files_changed": [],
            "apk_changed": False,
            "git_write": False,
            "models_used": False,
            "phone_or_adb_used": False,
        }
        (backup / "release-manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
    except Exception:
        restore(backup)
        raise

    print("=" * 72)
    print("AI ENGINEERING WORKSPACE v4.2.1-R2 TASK INTENT ISOLATION: PASS")
    print("=" * 72)
    print("Complete v4.2.0 collected-state preconditions: PASS")
    print("Exact four-file Workspace installation: PASS")
    print("Full existing Workspace acceptance suite: PASS")
    print("Phase 8 guardrail/crash false-positive test: PASS")
    print("Phase 8 source-search projection test: PASS")
    print("Positive Phase 7 runtime-crash protocol: PRESERVED")
    print("Positive Collector navigation protocol: PRESERVED")
    print("Echo Music changed: NO")
    print("APK changed: NO")
    print("Git write created: NO")
    print("Models used: NO")
    print("Phone/ADB touched: NO")
    print(f"Backup and evidence: {backup}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(install())
    except subprocess.TimeoutExpired as error:
        print(f"RELEASE BLOCKED SAFELY: timeout after {error.timeout}s", file=sys.stderr)
        raise SystemExit(2)
    except Blocked as error:
        print("RELEASE BLOCKED SAFELY:", file=sys.stderr)
        print(str(error), file=sys.stderr)
        print("All replaced files were restored.", file=sys.stderr)
        raise SystemExit(2)
    except Exception as error:
        print(f"RELEASE FAILED SAFELY: {type(error).__name__}: {error}", file=sys.stderr)
        print("All replaced files were restored.", file=sys.stderr)
        raise SystemExit(3)
