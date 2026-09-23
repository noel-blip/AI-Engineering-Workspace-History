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

VERSION = "v4.1.5-mainscreens-current-state-review"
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
FOCUSED = ROOT / "phase7_mainscreens_current_state_acceptance.py"

OLD_HASHES = {'engines/code_review_engine.py': '26ADE8EAAA3097991B784F9335AA6F9A1F0DDE34168AD493A45CEB151DAD0237', 'workspace_acceptance_test.py': '9F590CA40F5A34296D9DCA7429A321D858F5841B663A139BAF96436E8481B14E'}
NEW_HASHES = {'engines/code_review_engine.py': '0207DD18D90E18465BB5854E9204546A07E62095B6B3C9C1D10AF4501C4FB41D', 'workspace_acceptance_test.py': '0DEAF1A4AAD9849506B92A880A517B5C312F3BA8A7B86135A496BEF3A25903B6'}
ACTIVE_IMMUTABLE = {'integrations/ai_collaboration.py': '27272A8379241A0F1E5F5A3836324D4819C2093418850D18E09083D5CD2DDE75', 'engines/investigation_engine.py': '9F69BE76263513DAE0E1E0D51D6AB698C496B53FD1E84D2A71E69FCBE4673FEB', 'main.py': '5D1AC1A8CA117DB3B8F0239789FCF28FB1E0C2D2168771D4DC423A784B11C2D6', 'engines/device_engine.py': '8D5395508F50508FA3ED20604FA8DE42046270F3D874ED6504E8CFC5F8CAE1E2', 'engines/evaluation_engine.py': 'E6CA6B72638CEACEE8B2995ADFB93A0F2B4231457423DC31DC1369B70CD3EC88', 'engines/learning_engine.py': 'FC8BFE10496DBDD444A0570220994A55553AD111FE706C7AF5ADAD3827F99540', 'requests/PHASE7_SECOND_RUNTIME_CRASH.txt': '20B01877B54F4641F3A105BDA74AD4A6B0B41EB379E3DF1FE7B2CCC738281AF7'}
PRESERVED = {'workspace_logs/device/20260718-191731-925321-UTC-logcat.txt': '5FDF779F1BE1B66EA4E6B91ECBD827893E511B4281D45C23E7A88261463E5E73', 'workspace_logs/device/20260719-114316-212174-UTC-device-report.json': '1F1376019010AD59F1FA2E6E16DBD5F9485838E166118081D22113CF31DDDBD6', 'workspace_logs/device/20260719-114316-212174-UTC-logcat.txt': '468293CC780FDE0C37B876220EE16ED7868B999F6C225532BEF5EF6DE47CC828', 'workspace_logs/device/20260719-114316-212174-UTC-package.txt': 'FF6686C889A7A9E5CCF49C6D6105021E63179436CE51C29309894167E7F7CF00', 'workspace_logs/device/20260719-114316-212174-UTC-window.txt': '94E815C3CECAEA67625FA61AB4A20046BB0D434D36A310FA6F98ADCA6BE147B7'}
ECHO_SOURCE_HASHES = {'app/src/main/kotlin/com/music/echo/MainActivity.kt': 'CAF88F43A9F3F3AF407C8239094D803D21CE2853B7AFD13CDA92E169B21C8542', 'app/src/main/kotlin/com/music/echo/constants/PreferenceKeys.kt': 'E83ADD9EEB20D0D63AC03C583EE35F3E1284003010939E259F5B9B5F58319A3F', 'app/src/main/kotlin/com/music/echo/ui/screens/settings/ContentSettings.kt': 'F5EA091888B36B2F2D6CB4BAB10088F323FBC03A0478C79D1BA3E27AB9F8CE8F', 'app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt': 'E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561', 'app/src/main/kotlin/com/music/echo/ui/component/FloatingNavigationToolbar.kt': '3531999FBC6987EE7ED1813208F2746104E9DC37647FBF72306860AFC7747B98'}
DOC_HASHES = {'VISION.md': 'F67E329053433E1932DCBA2829768335285A7EC62FAAD7F96ACF29189939C0A3', 'WORKSPACE_SPECIFICATION.md': '9E57D44C3CD80E20F7732968AB6E4CDE91023E8897F1F05EF4575D4CDFF3267E', 'KNOWLEDGE_BASE.md': 'C66DBD04EEEDF9B3B6BC094CBDDED082AC1D00FC3BABF99F29734E8DA3DAEFCE', 'INVESTIGATION_LOG.md': '8F6E2DF3E0914B90730BCAAB701B00C96B0C7AD24F521C59696E093A1A6E0069'}

TARGETS = [
    "engines/code_review_engine.py",
    "workspace_acceptance_test.py",
]
EXPECTED_HEAD = "e830479df8653721e0a414d0d97f1c17d0a37434"
EXPECTED_STATUS = {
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
APK = "app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk"
APK_SHA = "29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09"
APK_SIZE = 77486709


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
            unexpected.append(f"{relative}: unexpected {actual}")
    if unexpected:
        raise Blocked(
            "Active targets differ from approved states:\n- "
            + "\n- ".join(unexpected)
        )
    if old == len(TARGETS):
        return "PRE_RELEASE"
    if new == len(TARGETS):
        return "INSTALLED"
    raise Blocked("Partial v4.1.5 installation detected.")


def verify_state() -> None:
    for relative, expected in ACTIVE_IMMUTABLE.items():
        verify(AGENT / relative, expected, f"Workspace evidence {relative}")
    for relative, expected in PRESERVED.items():
        verify(AGENT / relative, expected, f"Preserved evidence {relative}")
    for relative, expected in ECHO_SOURCE_HASHES.items():
        verify(REPO / relative, expected, f"Echo source {relative}")
    for name, expected in DOC_HASHES.items():
        verify(REPO / name, expected, f"Permanent document {name}")

    apk = REPO / APK
    verify(apk, APK_SHA, "Verified APK")
    if apk.stat().st_size != APK_SIZE:
        raise Blocked(
            f"APK size changed: expected={APK_SIZE}, actual={apk.stat().st_size}"
        )
    with zipfile.ZipFile(apk, "r") as archive:
        names = archive.namelist()
        corrupt = archive.testzip()
        if corrupt is not None:
            raise Blocked(f"APK corrupt entry: {corrupt}")
        if "AndroidManifest.xml" not in names:
            raise Blocked("APK manifest missing.")
        if not any(
            name == "classes.dex"
            or (name.startswith("classes") and name.endswith(".dex"))
            for name in names
        ):
            raise Blocked("APK dex missing.")

    head = run(["git", "rev-parse", "HEAD"], REPO, 60)
    if head.returncode != 0 or head.stdout.strip().lower() != EXPECTED_HEAD:
        raise Blocked("Git HEAD changed:\n" + head.stdout)

    status = run(["git", "status", "--porcelain=v1"], REPO, 60)
    actual = {
        line.rstrip()
        for line in status.stdout.splitlines()
        if line.strip()
    }
    if status.returncode != 0 or actual != EXPECTED_STATUS:
        raise Blocked(
            "Git working state changed.\nExpected:\n- "
            + "\n- ".join(sorted(EXPECTED_STATUS))
            + "\nActual:\n- "
            + "\n- ".join(sorted(actual))
        )


def restore(backup: Path) -> None:
    for relative in TARGETS:
        source = backup / relative
        target = AGENT / relative
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def install() -> int:
    if not AGENT.is_dir() or not REPO.is_dir():
        raise Blocked("Workspace or Echo Music repository is missing.")

    for relative, expected in NEW_HASHES.items():
        verify(PAYLOAD / relative, expected, f"Payload {relative}")

    state = classify()
    verify_state()

    if state == "INSTALLED":
        print("=" * 72)
        print(
            "AI ENGINEERING WORKSPACE v4.1.5 CURRENT-STATE REVIEW: "
            "ALREADY INSTALLED"
        )
        print("=" * 72)
        return 0

    for relative, expected in OLD_HASHES.items():
        verify(AGENT / relative, expected, f"Pre-release target {relative}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup = (
        AGENT.parent / "release-backups"
        / f"v4.1.5-mainscreens-current-state-review-{stamp}"
    )
    backup.mkdir(parents=True)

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
            verify(AGENT / relative, expected, f"Installed {relative}")

        compile_result = run(
            [
                sys.executable,
                "-m",
                "py_compile",
                str(AGENT / "engines/code_review_engine.py"),
                str(AGENT / "workspace_acceptance_test.py"),
            ],
            AGENT,
            180,
        )
        compile_log = backup / "py-compile-output.txt"
        compile_log.write_text(compile_result.stdout, encoding="utf-8")
        if compile_result.returncode != 0:
            raise Blocked(f"py_compile failed: {compile_log}")

        full = run(
            [sys.executable, str(AGENT / "workspace_acceptance_test.py")],
            AGENT,
            3600,
        )
        full_log = backup / "workspace-acceptance-output.txt"
        full_log.write_text(full.stdout, encoding="utf-8")
        if full.returncode != 0:
            raise Blocked(
                f"Full Workspace acceptance failed: {full_log}"
            )

        focused = run(
            [sys.executable, str(FOCUSED), "--agent", str(AGENT)],
            AGENT,
            1200,
        )
        focused_log = backup / "phase7-current-state-review-output.txt"
        focused_log.write_text(focused.stdout, encoding="utf-8")
        if focused.returncode != 0:
            raise Blocked(
                f"Focused current-state acceptance failed: {focused_log}"
            )

        verify_state()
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
    print("AI ENGINEERING WORKSPACE v4.1.5 CURRENT-STATE REVIEW: PASS")
    print("=" * 72)
    print("Complete collected-state preconditions: PASS")
    print("Exact two-file Workspace replacement: PASS")
    print("Full existing Workspace acceptance suite: PASS")
    print("Normal MainScreens patch review: PASS")
    print("Already-fixed getter current-state review: PASS")
    print("Eager current-state negative control: PASS")
    print("Verification-only model calls: NONE")
    print("Echo Music changed: NO")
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
            f"RELEASE BLOCKED SAFELY: timeout after {error.timeout}s",
            file=sys.stderr,
        )
        raise SystemExit(2)
    except Blocked as error:
        print("RELEASE BLOCKED SAFELY:", file=sys.stderr)
        print(str(error), file=sys.stderr)
        print("Both target files were restored.", file=sys.stderr)
        raise SystemExit(2)
    except Exception as error:
        print(
            f"RELEASE FAILED SAFELY: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        print("Both target files were restored.", file=sys.stderr)
        raise SystemExit(3)
