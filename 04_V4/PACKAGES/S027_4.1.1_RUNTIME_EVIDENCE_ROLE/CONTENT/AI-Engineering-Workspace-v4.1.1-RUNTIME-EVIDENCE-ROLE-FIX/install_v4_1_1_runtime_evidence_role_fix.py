from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "v4.1.1-runtime-evidence-role-fix"
AGENT = Path(
    os.environ.get(
        "AI_WORKSPACE_AGENT",
        r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent",
    )
)
REPO = Path(
    os.environ.get(
        "ECHO_MUSIC_REPO",
        r"C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main",
    )
)
ROOT = Path(__file__).resolve().parent
PAYLOAD = ROOT / "payload" / "Agent"
FOCUSED_ACCEPTANCE = ROOT / "phase7_exact_understand_role_acceptance.py"

OLD_HASHES = {'engines/investigation_engine.py': 'B9008921C095C534E19E2BD462578403453390B980D82917900C9255189348C5', 'workspace_acceptance_test.py': '3623F5B0C02E4B57E376F119784CCE46219B274151A2BD922AF8FB001F79FD23', 'support/runtime_evidence.py': '4105705A2A8ACDD70EE66D6BC9DA84BFCF74A3B3D8A6C8BFD2BEA6E3BF9AB774', 'requests/PHASE7_SECOND_RUNTIME_CRASH.txt': '20B01877B54F4641F3A105BDA74AD4A6B0B41EB379E3DF1FE7B2CCC738281AF7'}
NEW_HASHES = {'engines/investigation_engine.py': '9F69BE76263513DAE0E1E0D51D6AB698C496B53FD1E84D2A71E69FCBE4673FEB', 'workspace_acceptance_test.py': 'AB0C99479A8DD15AC57469B64E8CDE80F7414BDCFFD997640BC3C4AADE0BB433'}
V410_ACTIVE_HASHES = {'main.py': '5D1AC1A8CA117DB3B8F0239789FCF28FB1E0C2D2168771D4DC423A784B11C2D6', 'integrations/ai_collaboration.py': '94E821F391DD09B2DC91B7543C56B1C0075FBF21E4C5226CD8D0B0EEF39306E0', 'engines/device_engine.py': '8D5395508F50508FA3ED20604FA8DE42046270F3D874ED6504E8CFC5F8CAE1E2', 'engines/evaluation_engine.py': 'E6CA6B72638CEACEE8B2995ADFB93A0F2B4231457423DC31DC1369B70CD3EC88', 'engines/learning_engine.py': 'FC8BFE10496DBDD444A0570220994A55553AD111FE706C7AF5ADAD3827F99540'}
ECHO_DOC_HASHES = {'VISION.md': 'F67E329053433E1932DCBA2829768335285A7EC62FAAD7F96ACF29189939C0A3', 'WORKSPACE_SPECIFICATION.md': '9E57D44C3CD80E20F7732968AB6E4CDE91023E8897F1F05EF4575D4CDFF3267E', 'KNOWLEDGE_BASE.md': 'C66DBD04EEEDF9B3B6BC094CBDDED082AC1D00FC3BABF99F29734E8DA3DAEFCE', 'INVESTIGATION_LOG.md': '8F6E2DF3E0914B90730BCAAB701B00C96B0C7AD24F521C59696E093A1A6E0069'}
PRESERVED_EVIDENCE_HASHES = {'workspace_logs/device/20260718-191731-925321-UTC-logcat.txt': '5FDF779F1BE1B66EA4E6B91ECBD827893E511B4281D45C23E7A88261463E5E73', 'workspace_logs/device/20260719-114316-212174-UTC-device-report.json': '1F1376019010AD59F1FA2E6E16DBD5F9485838E166118081D22113CF31DDDBD6', 'workspace_logs/device/20260719-114316-212174-UTC-logcat.txt': '468293CC780FDE0C37B876220EE16ED7868B999F6C225532BEF5EF6DE47CC828', 'workspace_logs/device/20260719-114316-212174-UTC-package.txt': 'FF6686C889A7A9E5CCF49C6D6105021E63179436CE51C29309894167E7F7CF00', 'workspace_logs/device/20260719-114316-212174-UTC-window.txt': '94E815C3CECAEA67625FA61AB4A20046BB0D434D36A310FA6F98ADCA6BE147B7', 'workspace_logs/builds/20260719-193949-assembleArm64FossDebug.log': '6FAAF50E9DF679F3D4B339515A513628C87F0075DDB15D58043E0EB5A831AC71'}

TARGETS = [
    "engines/investigation_engine.py",
    "workspace_acceptance_test.py",
]
IMMUTABLE_WORKSPACE = {
    "support/runtime_evidence.py":
        OLD_HASHES["support/runtime_evidence.py"],
    "requests/PHASE7_SECOND_RUNTIME_CRASH.txt":
        OLD_HASHES["requests/PHASE7_SECOND_RUNTIME_CRASH.txt"],
    **V410_ACTIVE_HASHES,
}

EXPECTED_HEAD = "e830479df8653721e0a414d0d97f1c17d0a37434"
EXPECTED_GIT_STATUS = {
    " M app/src/main/kotlin/com/music/echo/App.kt",
    " M app/src/main/kotlin/com/music/echo/MainActivity.kt",
    " M app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt",
    " M app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt",
    "?? CHANGELOG.md",
    "?? INVESTIGATION_LOG.md",
    "?? KNOWLEDGE_BASE.md",
    "?? PROJECT_STATE.md",
    "?? VISION.md",
    "?? WORKSPACE_SPECIFICATION.md",
    "?? app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
}

SCREEN_PATH = (
    "app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt"
)
SCREEN_SHA256 = (
    "E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561"
)
APK_PATH = (
    "app/build/outputs/apk/arm64Foss/debug/"
    "app-arm64-foss-debug.apk"
)
APK_SHA256 = (
    "29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09"
)
APK_SIZE = 77486709


class ReleaseBlocked(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def run(command, *, cwd: Path, timeout: int):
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


def verify_file(path: Path, expected: str, label: str) -> None:
    if not path.is_file():
        raise ReleaseBlocked(f"{label} is missing: {path}")
    actual = sha256(path)
    if actual != expected:
        raise ReleaseBlocked(
            f"{label} changed since evidence collection: {path}\n"
            f"expected={expected}\nactual={actual}"
        )


def verify_payload() -> None:
    for relative, expected in NEW_HASHES.items():
        path = PAYLOAD / relative
        verify_file(path, expected, f"Release payload {relative}")


def classify_install_state() -> str:
    old = 0
    new = 0
    unexpected = []
    for relative in TARGETS:
        path = AGENT / relative
        if not path.is_file():
            unexpected.append(f"{relative}: missing")
            continue
        actual = sha256(path)
        if actual == OLD_HASHES[relative]:
            old += 1
        elif actual == NEW_HASHES[relative]:
            new += 1
        else:
            unexpected.append(f"{relative}: unexpected hash {actual}")

    if unexpected:
        raise ReleaseBlocked(
            "Target state differs from all collected/approved states:\n- "
            + "\n- ".join(unexpected)
        )
    if old == len(TARGETS):
        return "PRE_RELEASE"
    if new == len(TARGETS):
        return "INSTALLED"
    raise ReleaseBlocked(
        "Partial v4.1.1 installation detected. No files were changed."
    )


def verify_critical_state(*, installed: bool) -> None:
    for relative, expected in IMMUTABLE_WORKSPACE.items():
        verify_file(
            AGENT / relative,
            expected,
            f"Immutable Workspace evidence {relative}",
        )

    for relative, expected in PRESERVED_EVIDENCE_HASHES.items():
        verify_file(
            AGENT / relative,
            expected,
            f"Preserved build/runtime evidence {relative}",
        )

    for name, expected in ECHO_DOC_HASHES.items():
        verify_file(
            REPO / name,
            expected,
            f"Permanent document {name}",
        )

    verify_file(
        REPO / SCREEN_PATH,
        SCREEN_SHA256,
        "Verified Screens.kt source",
    )

    apk = REPO / APK_PATH
    verify_file(apk, APK_SHA256, "Verified APK")
    if apk.stat().st_size != APK_SIZE:
        raise ReleaseBlocked(
            f"Verified APK size changed: expected={APK_SIZE}, "
            f"actual={apk.stat().st_size}"
        )
    try:
        with zipfile.ZipFile(apk, "r") as archive:
            names = archive.namelist()
            corrupt = archive.testzip()
            if corrupt is not None:
                raise ReleaseBlocked(f"APK corrupt entry: {corrupt}")
            if "AndroidManifest.xml" not in names:
                raise ReleaseBlocked("APK AndroidManifest.xml is missing.")
            if not any(
                name == "classes.dex"
                or (
                    name.startswith("classes")
                    and name.endswith(".dex")
                )
                for name in names
            ):
                raise ReleaseBlocked("APK contains no dex entry.")
    except zipfile.BadZipFile as error:
        raise ReleaseBlocked("Verified APK is not a valid archive.") from error

    head = run(["git", "rev-parse", "HEAD"], cwd=REPO, timeout=60)
    if head.returncode != 0:
        raise ReleaseBlocked("Unable to read Git HEAD:\n" + head.stdout)
    if head.stdout.strip().lower() != EXPECTED_HEAD:
        raise ReleaseBlocked(
            "Git HEAD changed since evidence collection: "
            + head.stdout.strip()
        )

    status = run(
        ["git", "status", "--porcelain=v1"],
        cwd=REPO,
        timeout=60,
    )
    if status.returncode != 0:
        raise ReleaseBlocked("Unable to read Git status:\n" + status.stdout)
    actual_status = {
        line.rstrip()
        for line in status.stdout.splitlines()
        if line.strip()
    }
    if actual_status != EXPECTED_GIT_STATUS:
        raise ReleaseBlocked(
            "Echo Music Git working state changed since evidence collection.\n"
            "Expected:\n- "
            + "\n- ".join(sorted(EXPECTED_GIT_STATUS))
            + "\nActual:\n- "
            + "\n- ".join(sorted(actual_status))
        )


def restore(backup: Path) -> None:
    for relative in TARGETS:
        source = backup / relative
        target = AGENT / relative
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def install() -> int:
    if not AGENT.is_dir():
        raise ReleaseBlocked(f"Workspace Agent not found: {AGENT}")
    if not REPO.is_dir():
        raise ReleaseBlocked(f"Echo Music repository not found: {REPO}")

    verify_payload()
    state = classify_install_state()
    verify_critical_state(installed=(state == "INSTALLED"))

    if state == "INSTALLED":
        print("=" * 72)
        print("AI ENGINEERING WORKSPACE v4.1.1 RUNTIME ROLE FIX: ALREADY INSTALLED")
        print("=" * 72)
        print("All exact source, APK, evidence, document, and Git checks pass.")
        return 0

    for relative in TARGETS:
        verify_file(
            AGENT / relative,
            OLD_HASHES[relative],
            f"Active pre-release target {relative}",
        )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup = (
        AGENT.parent
        / "release-backups"
        / f"v4.1.1-runtime-evidence-role-fix-{stamp}"
    )
    backup.mkdir(parents=True, exist_ok=True)

    for relative in TARGETS:
        source = AGENT / relative
        destination = backup / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    try:
        for relative in TARGETS:
            source = PAYLOAD / relative
            destination = AGENT / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)

        for relative, expected in NEW_HASHES.items():
            verify_file(
                AGENT / relative,
                expected,
                f"Installed target {relative}",
            )

        compile_result = run(
            [
                sys.executable,
                "-m",
                "py_compile",
                str(AGENT / "engines/investigation_engine.py"),
                str(AGENT / "workspace_acceptance_test.py"),
            ],
            cwd=AGENT,
            timeout=180,
        )
        compile_log = backup / "py-compile-output.txt"
        compile_log.write_text(compile_result.stdout, encoding="utf-8")
        if compile_result.returncode != 0:
            raise ReleaseBlocked(
                f"Python compilation failed. Evidence: {compile_log}"
            )

        full_suite = run(
            [sys.executable, str(AGENT / "workspace_acceptance_test.py")],
            cwd=AGENT,
            timeout=2700,
        )
        full_log = backup / "workspace-acceptance-output.txt"
        full_log.write_text(full_suite.stdout, encoding="utf-8")
        if full_suite.returncode != 0:
            raise ReleaseBlocked(
                "Existing Workspace acceptance suite failed with exit code "
                f"{full_suite.returncode}. Evidence: {full_log}"
            )

        focused = run(
            [
                sys.executable,
                str(FOCUSED_ACCEPTANCE),
                "--agent",
                str(AGENT),
                "--repo",
                str(REPO),
            ],
            cwd=AGENT,
            timeout=1200,
        )
        focused_log = backup / "phase7-exact-understand-output.txt"
        focused_log.write_text(focused.stdout, encoding="utf-8")
        if focused.returncode != 0:
            raise ReleaseBlocked(
                "Exact Phase 7 UNDERSTAND acceptance failed with exit code "
                f"{focused.returncode}. Evidence: {focused_log}"
            )

        # Prove the acceptance run did not alter critical project/runtime state.
        verify_critical_state(installed=True)
        for relative, expected in NEW_HASHES.items():
            verify_file(
                AGENT / relative,
                expected,
                f"Post-acceptance target {relative}",
            )

        manifest = {
            "version": VERSION,
            "installed_utc": datetime.now(timezone.utc).isoformat(),
            "agent": str(AGENT),
            "repository": str(REPO),
            "before_sha256": {
                relative: OLD_HASHES[relative]
                for relative in TARGETS
            },
            "after_sha256": NEW_HASHES,
            "full_acceptance_exit_code": full_suite.returncode,
            "focused_acceptance_exit_code": focused.returncode,
            "echo_music_files_changed": [],
            "apk_changed": False,
            "phone_or_adb_used": False,
            "git_commit_created": False,
        }
        (backup / "release-manifest.json").write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )
    except Exception:
        restore(backup)
        raise

    print("=" * 72)
    print("AI ENGINEERING WORKSPACE v4.1.1 RUNTIME ROLE FIX: PASS")
    print("=" * 72)
    print("Complete collected-state preconditions: PASS")
    print("Exact two-file Workspace replacement: PASS")
    print("Python compilation: PASS")
    print("Full existing Workspace acceptance suite: PASS")
    print("Exact production Phase 7 UNDERSTAND acceptance: PASS")
    print("Original crash Logcat role: crash_required")
    print("Successful-run Logcat role: clean_verification")
    print("Successful-run clean status: accepted")
    print("Echo Music files changed: NO")
    print("APK changed: NO")
    print("Phone/ADB touched: NO")
    print("Git commit created: NO")
    print(f"Backup and evidence: {backup}")
    print()
    print("NEXT:")
    print(
        r'cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\Agent" '
        r'&& RUN_PHASE7_SECOND_RUNTIME_CRASH.cmd'
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(install())
    except subprocess.TimeoutExpired as error:
        print(
            f"RELEASE BLOCKED SAFELY: command timed out after {error.timeout}s",
            file=sys.stderr,
        )
        raise SystemExit(2)
    except ReleaseBlocked as error:
        print("RELEASE BLOCKED SAFELY:", file=sys.stderr)
        print(str(error), file=sys.stderr)
        print(
            "No release was committed. Both target files were restored.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    except Exception as error:
        print(
            f"RELEASE FAILED SAFELY: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        print(
            "No release was committed. Both target files were restored.",
            file=sys.stderr,
        )
        raise SystemExit(3)
