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

VERSION = "v4.1.0-phase7-final-recovery"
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
PAYLOAD = ROOT / "payload"
FOCUSED_TEST = ROOT / "phase7_final_recovery_acceptance_test.py"

OLD_HASHES = {'Agent/main.py': '396A2D7ED19677CEA3C91F6C5C3AC0B685C39476E276E8C064F74DD607BF0660', 'Agent/integrations/ai_collaboration.py': '793B48ECD596232D22E9871E17AB8DA8144F2B86E51D8B247FD80E945E6B09A3', 'Agent/engines/device_engine.py': 'D1134ADC96F5A3CCD9EEF895E80D785240C730637A3615F599653A2C34C53FF8', 'Agent/engines/evaluation_engine.py': 'D6341E97547706F40660EA5B93369DC9F2ABA2770CC9523BFDAB9A934AC502B1', 'Agent/engines/learning_engine.py': 'DDCD7E6BBCD64E9BE5219BE6C93A8E3B959B230B5BABF151232E0D9CCCF2A3F4', 'Agent/requests/PHASE7_SECOND_RUNTIME_CRASH.txt': 'E2204C3F1C31798DECBBD667B43362775ABC4AE32F08695AA3A3CCCA27B7AA8B', 'Agent/workspace_acceptance_test.py': '3623F5B0C02E4B57E376F119784CCE46219B274151A2BD922AF8FB001F79FD23', 'Echo-Music/PROJECT_STATE.md': 'A7C7F8A43285E4403A6E040D25FBD8522EBFFC97F8A3851D2A23612FD8B84BD9', 'Echo-Music/CHANGELOG.md': 'BC8A8F6BCB19A495924AEB36FF26743B83B128CC5CF306D3B71FE2C1FE80A339', 'Echo-Music/app/src/main/kotlin/com/music/echo/App.kt': '7F2E71ABC1CA67BECEDA6510D7330ACA268FD424C130E0044784797C89EE3B6F', 'Echo-Music/app/src/main/kotlin/com/music/echo/MainActivity.kt': 'CAF88F43A9F3F3AF407C8239094D803D21CE2853B7AFD13CDA92E169B21C8542', 'Echo-Music/app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt': '929DDA0385A2F2786D655EFC08439DCE24EE906A2F0A0107F98E2CD461134BC6', 'Echo-Music/app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt': '60ED1871AA89C84F4BFBDEA8B72BB3D775B8B85B0EA455863ED1F870A5D3FBEC', 'Echo-Music/app/src/main/kotlin/com/music/echo/ui/component/FloatingNavigationToolbar.kt': '3531999FBC6987EE7ED1813208F2746104E9DC37647FBF72306860AFC7747B98', 'Echo-Music/app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt': 'E4DCF8C25F21E77987EC66F29FFDBC6888D2B15056F3DFAC046494D066F8E561', 'Echo-Music/app/build/outputs/apk/arm64Foss/debug/output-metadata.json': 'E74C3D2646C549DD9489EA1E47D4798E29C22E250305DE241CC07482B75EC06C'}
NEW_HASHES = {'Agent/main.py': '5D1AC1A8CA117DB3B8F0239789FCF28FB1E0C2D2168771D4DC423A784B11C2D6', 'Agent/integrations/ai_collaboration.py': '94E821F391DD09B2DC91B7543C56B1C0075FBF21E4C5226CD8D0B0EEF39306E0', 'Agent/engines/device_engine.py': '8D5395508F50508FA3ED20604FA8DE42046270F3D874ED6504E8CFC5F8CAE1E2', 'Agent/engines/evaluation_engine.py': 'E6CA6B72638CEACEE8B2995ADFB93A0F2B4231457423DC31DC1369B70CD3EC88', 'Agent/engines/learning_engine.py': 'FC8BFE10496DBDD444A0570220994A55553AD111FE706C7AF5ADAD3827F99540', 'Agent/requests/PHASE7_SECOND_RUNTIME_CRASH.txt': '20B01877B54F4641F3A105BDA74AD4A6B0B41EB379E3DF1FE7B2CCC738281AF7', 'Echo-Music/VISION.md': 'F67E329053433E1932DCBA2829768335285A7EC62FAAD7F96ACF29189939C0A3', 'Echo-Music/WORKSPACE_SPECIFICATION.md': '9E57D44C3CD80E20F7732968AB6E4CDE91023E8897F1F05EF4575D4CDFF3267E', 'Echo-Music/KNOWLEDGE_BASE.md': 'C66DBD04EEEDF9B3B6BC094CBDDED082AC1D00FC3BABF99F29734E8DA3DAEFCE', 'Echo-Music/INVESTIGATION_LOG.md': '8F6E2DF3E0914B90730BCAAB701B00C96B0C7AD24F521C59696E093A1A6E0069'}
EVIDENCE_HASHES = {'Agent/workspace_logs/device/20260719-114316-212174-UTC-device-report.json': '1F1376019010AD59F1FA2E6E16DBD5F9485838E166118081D22113CF31DDDBD6', 'Agent/workspace_logs/device/20260719-114316-212174-UTC-logcat.txt': '468293CC780FDE0C37B876220EE16ED7868B999F6C225532BEF5EF6DE47CC828', 'Agent/workspace_logs/device/20260719-114316-212174-UTC-package.txt': 'FF6686C889A7A9E5CCF49C6D6105021E63179436CE51C29309894167E7F7CF00', 'Agent/workspace_logs/device/20260719-114316-212174-UTC-window.txt': '94E815C3CECAEA67625FA61AB4A20046BB0D434D36A310FA6F98ADCA6BE147B7', 'Agent/workspace_logs/device/20260718-191731-925321-UTC-logcat.txt': '5FDF779F1BE1B66EA4E6B91ECBD827893E511B4281D45C23E7A88261463E5E73', 'Agent/workspace_logs/builds/20260719-170554-assembleArm64FossDebug.log': '2EB68EE19235C9499F4BE32719C42D555DAC58D89CB48F0436B7E42B4F459C20', 'Agent/workspace_logs/builds/20260719-193949-assembleArm64FossDebug.log': '6FAAF50E9DF679F3D4B339515A513628C87F0075DDB15D58043E0EB5A831AC71'}

APK_RELATIVE = (
    "app/build/outputs/apk/arm64Foss/debug/"
    "app-arm64-foss-debug.apk"
)
APK_SHA256 = (
    "29F6228C8805B4124C11FD87F83C2D6E37CD1BAFB525679D8AC4086561500F09"
)
APK_SIZE = 77486709
EXPECTED_HEAD = "e830479df8653721e0a414d0d97f1c17d0a37434"

REPLACE_AGENT = [
    "main.py",
    "integrations/ai_collaboration.py",
    "engines/device_engine.py",
    "engines/evaluation_engine.py",
    "engines/learning_engine.py",
    "requests/PHASE7_SECOND_RUNTIME_CRASH.txt",
]
CREATE_DOCS = [
    "VISION.md",
    "WORKSPACE_SPECIFICATION.md",
    "KNOWLEDGE_BASE.md",
    "INVESTIGATION_LOG.md",
]
EXPECTED_GIT_STATUS = {
    " M app/src/main/kotlin/com/music/echo/App.kt",
    " M app/src/main/kotlin/com/music/echo/MainActivity.kt",
    " M app/src/main/kotlin/com/music/echo/eq/audio/CustomEqualizerAudioProcessor.kt",
    " M app/src/main/kotlin/com/music/echo/ui/screens/Screens.kt",
    "?? CHANGELOG.md",
    "?? PROJECT_STATE.md",
    "?? app/src/main/kotlin/com/music/echo/utils/EmbeddedArtworkFetcher.kt",
}


class ReleaseBlocked(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def run(command, *, cwd: Path, timeout: int = 180):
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


def absolute(key: str) -> Path:
    if key.startswith("Agent/"):
        return AGENT / key[len("Agent/"):]
    if key.startswith("Echo-Music/"):
        return REPO / key[len("Echo-Music/"):]
    raise ReleaseBlocked(f"Unknown evidence key: {key}")


def verify_hashes(mapping, label: str) -> None:
    errors = []
    for key, expected in mapping.items():
        path = absolute(key)
        if not path.is_file():
            errors.append(f"{key}: missing")
            continue
        actual = sha256(path)
        if actual != expected:
            errors.append(
                f"{key}: expected {expected}, actual {actual}"
            )
    if errors:
        raise ReleaseBlocked(
            f"{label} does not match the complete collected evidence:\n- "
            + "\n- ".join(errors)
        )


def verify_payload() -> None:
    errors = []
    for key, expected in NEW_HASHES.items():
        if key.startswith("Agent/"):
            path = PAYLOAD / "Agent" / key[len("Agent/"):]
        else:
            path = PAYLOAD / "Echo-Music" / key[len("Echo-Music/"):]
        if not path.is_file():
            errors.append(f"{key}: payload missing")
            continue
        actual = sha256(path)
        if actual != expected:
            errors.append(
                f"{key}: payload expected {expected}, actual {actual}"
            )
    if errors:
        raise ReleaseBlocked(
            "Release payload integrity failed:\n- " + "\n- ".join(errors)
        )


def target_state() -> str:
    old = []
    new = []
    mixed = []
    for relative in REPLACE_AGENT:
        key = "Agent/" + relative
        path = AGENT / relative
        if not path.is_file():
            mixed.append(f"{key}: missing")
            continue
        actual = sha256(path)
        if actual == OLD_HASHES[key]:
            old.append(key)
        elif actual == NEW_HASHES[key]:
            new.append(key)
        else:
            mixed.append(f"{key}: unexpected hash {actual}")

    for name in CREATE_DOCS:
        key = "Echo-Music/" + name
        path = REPO / name
        if not path.exists():
            old.append(key)
        elif path.is_file() and sha256(path) == NEW_HASHES[key]:
            new.append(key)
        else:
            mixed.append(f"{key}: exists with unapproved content")

    if mixed:
        raise ReleaseBlocked(
            "Active files are neither the fully collected pre-release state "
            "nor the exact installed release:\n- " + "\n- ".join(mixed)
        )
    if len(new) == 0:
        return "PRE_RELEASE"
    if len(old) == 0:
        return "INSTALLED"
    raise ReleaseBlocked(
        "A partial v4.1.0 installation was detected. No files were changed.\n"
        "Old-state items:\n- " + "\n- ".join(old)
        + "\nNew-state items:\n- " + "\n- ".join(new)
    )


def verify_git_state(*, installed: bool) -> None:
    head = run(["git", "rev-parse", "HEAD"], cwd=REPO)
    if head.returncode != 0:
        raise ReleaseBlocked("Git HEAD could not be read:\n" + head.stdout)
    if head.stdout.strip().lower() != EXPECTED_HEAD:
        raise ReleaseBlocked(
            "Echo Music Git HEAD changed since evidence collection: "
            + head.stdout.strip()
        )

    status = run(["git", "status", "--porcelain=v1"], cwd=REPO)
    if status.returncode != 0:
        raise ReleaseBlocked("Git status failed:\n" + status.stdout)
    actual = {
        line.rstrip()
        for line in status.stdout.splitlines()
        if line.strip()
    }
    expected = set(EXPECTED_GIT_STATUS)
    if installed:
        expected.update("?? " + name for name in CREATE_DOCS)
    if actual != expected:
        raise ReleaseBlocked(
            "Echo Music Git working state changed since evidence collection.\n"
            "Expected:\n- " + "\n- ".join(sorted(expected))
            + "\nActual:\n- " + "\n- ".join(sorted(actual))
        )


def verify_apk() -> None:
    apk = REPO / APK_RELATIVE
    if not apk.is_file():
        raise ReleaseBlocked(f"Verified APK is missing: {apk}")
    if apk.stat().st_size != APK_SIZE:
        raise ReleaseBlocked(
            f"Verified APK size changed: expected={APK_SIZE}, "
            f"actual={apk.stat().st_size}"
        )
    actual = sha256(apk)
    if actual != APK_SHA256:
        raise ReleaseBlocked(
            f"Verified APK hash changed: expected={APK_SHA256}, actual={actual}"
        )
    try:
        with zipfile.ZipFile(apk, "r") as archive:
            names = archive.namelist()
            corrupt = archive.testzip()
            if corrupt is not None:
                raise ReleaseBlocked(
                    f"APK archive contains a corrupt entry: {corrupt}"
                )
            if "AndroidManifest.xml" not in names:
                raise ReleaseBlocked("APK manifest is missing.")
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
        raise ReleaseBlocked("Verified APK is not a valid ZIP archive.") from error


def backup_path(base: Path, source: Path, root: Path) -> Path:
    relative = source.relative_to(root)
    target = base / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def restore(
    backup_dir: Path,
    created_docs,
) -> None:
    for relative in REPLACE_AGENT:
        backup = backup_dir / "Agent" / relative
        target = AGENT / relative
        if backup.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup, target)
    for name in created_docs:
        target = REPO / name
        if target.exists():
            target.unlink()


def install() -> int:
    if not AGENT.is_dir():
        raise ReleaseBlocked(f"Workspace Agent not found: {AGENT}")
    if not REPO.is_dir():
        raise ReleaseBlocked(f"Echo Music repository not found: {REPO}")

    verify_payload()
    state = target_state()

    # These evidence surfaces are required in both pre-release and idempotent
    # states. No implementation proceeds if any differs.
    immutable_checks = {
        key: value
        for key, value in OLD_HASHES.items()
        if (
            key == "Agent/workspace_acceptance_test.py"
            or key.startswith("Echo-Music/")
            and key not in {"Echo-Music/" + name for name in CREATE_DOCS}
        )
    }
    verify_hashes(immutable_checks, "Current source/document/metadata state")
    verify_hashes(EVIDENCE_HASHES, "Preserved build/runtime evidence")
    verify_apk()
    verify_git_state(installed=(state == "INSTALLED"))

    if state == "INSTALLED":
        compile_result = run(
            [
                sys.executable,
                "-m",
                "py_compile",
                *[str(AGENT / item) for item in REPLACE_AGENT if item.endswith(".py")],
            ],
            cwd=AGENT,
            timeout=180,
        )
        if compile_result.returncode != 0:
            raise ReleaseBlocked(
                "Installed release failed py_compile:\n" + compile_result.stdout
            )
        print("=" * 72)
        print("AI ENGINEERING WORKSPACE v4.1.0 FINAL RECOVERY: ALREADY INSTALLED")
        print("=" * 72)
        print("All exact source, evidence, APK, document, and Git preconditions pass.")
        return 0

    # Verify every replaceable active file is exactly the evidence-collected
    # pre-release hash before making a backup.
    verify_hashes(
        {
            "Agent/" + relative: OLD_HASHES["Agent/" + relative]
            for relative in REPLACE_AGENT
        },
        "Current Workspace replacement targets",
    )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup_dir = (
        AGENT.parent
        / "release-backups"
        / f"v4.1.0-phase7-final-recovery-{stamp}"
    )
    (backup_dir / "Agent").mkdir(parents=True, exist_ok=True)
    created_docs = []

    for relative in REPLACE_AGENT:
        source = AGENT / relative
        target = backup_dir / "Agent" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    before = {
        "Agent/" + relative: sha256(AGENT / relative)
        for relative in REPLACE_AGENT
    }

    try:
        for relative in REPLACE_AGENT:
            source = PAYLOAD / "Agent" / relative
            target = AGENT / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)

        for name in CREATE_DOCS:
            target = REPO / name
            if target.exists():
                raise ReleaseBlocked(
                    f"Permanent document appeared during installation: {target}"
                )
            shutil.copy2(PAYLOAD / "Echo-Music" / name, target)
            created_docs.append(name)

        # Post-copy hash verification before executing any acceptance test.
        for key, expected in NEW_HASHES.items():
            path = absolute(key)
            if not path.is_file() or sha256(path) != expected:
                raise ReleaseBlocked(
                    f"Post-copy hash verification failed: {key}"
                )

        compile_result = run(
            [
                sys.executable,
                "-m",
                "py_compile",
                *[str(AGENT / item) for item in REPLACE_AGENT if item.endswith(".py")],
            ],
            cwd=AGENT,
            timeout=180,
        )
        (backup_dir / "py-compile-output.txt").write_text(
            compile_result.stdout,
            encoding="utf-8",
        )
        if compile_result.returncode != 0:
            raise ReleaseBlocked(
                "Replacement source failed py_compile. "
                f"Evidence: {backup_dir / 'py-compile-output.txt'}"
            )

        full_suite = run(
            [sys.executable, str(AGENT / "workspace_acceptance_test.py")],
            cwd=AGENT,
            timeout=2400,
        )
        full_log = backup_dir / "workspace-acceptance-output.txt"
        full_log.write_text(full_suite.stdout, encoding="utf-8")
        if full_suite.returncode != 0:
            raise ReleaseBlocked(
                "Existing Workspace acceptance suite failed with exit code "
                f"{full_suite.returncode}. Evidence: {full_log}"
            )

        focused = run(
            [
                sys.executable,
                str(FOCUSED_TEST),
                "--agent",
                str(AGENT),
                "--repo",
                str(REPO),
            ],
            cwd=AGENT,
            timeout=900,
        )
        focused_log = backup_dir / "phase7-focused-acceptance-output.txt"
        focused_log.write_text(focused.stdout, encoding="utf-8")
        if focused.returncode != 0:
            raise ReleaseBlocked(
                "Phase 7 focused acceptance failed with exit code "
                f"{focused.returncode}. Evidence: {focused_log}"
            )

        # The installer itself must not create a Git commit or touch the APK.
        verify_apk()
        verify_git_state(installed=True)

        after = {
            key: sha256(absolute(key))
            for key in NEW_HASHES
        }
        manifest = {
            "version": VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "agent": str(AGENT),
            "repository": str(REPO),
            "before_sha256": before,
            "after_sha256": after,
            "created_documents": created_docs,
            "apk_sha256": APK_SHA256,
            "preserved_evidence_sha256": EVIDENCE_HASHES,
            "existing_acceptance_exit_code": full_suite.returncode,
            "focused_acceptance_exit_code": focused.returncode,
            "phone_or_adb_touched": False,
            "echo_kotlin_modified_by_installer": False,
            "git_commit_created_by_installer": False,
        }
        (backup_dir / "release-manifest.json").write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )
    except Exception:
        restore(backup_dir, created_docs)
        raise

    print("=" * 72)
    print("AI ENGINEERING WORKSPACE v4.1.0 FINAL RECOVERY: PASS")
    print("=" * 72)
    print("Complete evidence preconditions: PASS")
    print("Exact transactional Workspace replacement: PASS")
    print("Four missing permanent documents bootstrapped: PASS")
    print("Python compilation: PASS")
    print("Existing Workspace acceptance suite: PASS")
    print("Phase 7 focused acceptance suite: PASS")
    print("Actual APK hash/archive/manifest/dex: PASS")
    print("Actual preserved grouped runtime evidence, without ADB: PASS")
    print("Echo Music Kotlin changed by installer: NO")
    print("Phone/ADB touched by installer: NO")
    print("Git commit created by installer: NO")
    print(f"Backup and evidence: {backup_dir}")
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
            "No release was committed. Any copied Workspace files were restored "
            "and newly created documents were removed.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    except Exception as error:
        print(
            f"RELEASE FAILED SAFELY: {type(error).__name__}: {error}",
            file=sys.stderr,
        )
        print(
            "No release was committed. Any copied Workspace files were restored "
            "and newly created documents were removed.",
            file=sys.stderr,
        )
        raise SystemExit(3)
