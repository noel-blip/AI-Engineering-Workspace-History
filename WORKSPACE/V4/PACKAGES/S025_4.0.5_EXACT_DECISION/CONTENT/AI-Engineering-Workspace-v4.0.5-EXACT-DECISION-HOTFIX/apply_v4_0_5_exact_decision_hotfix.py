from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

VERSION = "4.0.4-exact-decision-hotfix"
AGENT = Path(
    os.environ.get(
        "AI_WORKSPACE_AGENT",
        r"C:\Users\91939\Documents\Evidence Collection on Agent\Agent",
    )
)
CHECKPOINT_DIR = AGENT / "workspace_logs" / "decision_checkpoints"


EXCLUDED_SEARCH_DIRS = {
    ".git",
    "__pycache__",
    "workspace_logs",
    "hotfix-backups",
    ".venv",
    "venv",
    "build",
    "dist",
}


def locate_target() -> Path:
    candidates: list[Path] = []
    for path in AGENT.rglob("*.py"):
        try:
            relative_parts = path.relative_to(AGENT).parts
        except ValueError:
            continue
        if any(part in EXCLUDED_SEARCH_DIRS for part in relative_parts):
            continue

        try:
            text = read_text(path)
        except (OSError, HotfixError):
            continue

        original_match = (
            OLD_RESUME_BLOCK.replace("\n", "\r\n" if "\r\n" in text else "\n") in text
            and OLD_REPAIR_INSERTION.replace(
                "\n", "\r\n" if "\r\n" in text else "\n"
            ) in text
        )
        already_patched_match = (
            "Stage B: resumed revalidated decision package from checkpoint." in text
            and "Decision repair completed by deterministic MainScreens compiler"
            in text
        )
        if original_match or already_patched_match:
            candidates.append(path)

    if len(candidates) != 1:
        detail = "\n".join(f"- {path}" for path in candidates) or "- none"
        raise HotfixError(
            "Expected exactly one decision-collaboration source containing the "
            f"confirmed Stage-B and repair blocks, found {len(candidates)}:\n"
            f"{detail}\nNo files were changed."
        )
    return candidates[0]

OLD_RESUME_BLOCK = '        if can_resume_stage_b:\n            package = json.loads(json.dumps(saved_stage_b))\n            self._canonicalize_decision_references(package, records, goal)\n            self._last_decision_package = package\n            print("Stage B: resumed completed decision package from checkpoint.")\n            return package\n'
NEW_RESUME_BLOCK = '        if can_resume_stage_b:\n            package = json.loads(json.dumps(saved_stage_b))\n            self._canonicalize_decision_references(package, records, goal)\n            validation_candidate = json.loads(json.dumps(package))\n            resume_errors = self.validate_decision_package(\n                validation_candidate, records, goal,\n            )\n            if not resume_errors:\n                self._last_decision_package = package\n                print("Stage B: resumed revalidated decision package from checkpoint.")\n                return package\n\n            self._invalidate_stage_b_checkpoint(\n                checkpoint,\n                "Stage B checkpoint package failed current semantic validation: "\n                + "; ".join(resume_errors),\n            )\n            self._save_decision_checkpoint(goal, records, checkpoint)\n            print(\n                "Stage B: checkpoint package failed current semantic validation; "\n                "discarded before deterministic recompilation. No model repair "\n                "was started."\n            )\n'
OLD_REPAIR_INSERTION = '            exact_feedback = "\\n".join(\n                f"- {error}" for error in deterministic_errors\n            )\n            prompt = self.build_repair_prompt(\n'
NEW_REPAIR_INSERTION = '            guard = package.get("decision_guard", {})\n            deterministic_main_screens = (\n                isinstance(guard, dict)\n                and guard.get("action")\n                == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER"\n            )\n            if deterministic_main_screens:\n                recompiled = self._compile_runtime_crash_decision(\n                    goal,\n                    records,\n                    list(self._last_validated_facts),\n                )\n                if recompiled is None:\n                    raise StrictPolicyViolation(\n                        "Deterministic MainScreens decision repair failed closed: "\n                        "the exact runtime compiler did not reproduce its package. "\n                        "No model fallback was started."\n                    )\n                self._canonicalize_decision_references(\n                    recompiled, records, goal,\n                )\n                recompiled_errors = self.validate_decision_package(\n                    recompiled, records, goal,\n                )\n                if recompiled_errors:\n                    raise StrictPolicyViolation(\n                        "Deterministic MainScreens decision repair failed current "\n                        "validation: "\n                        + "; ".join(recompiled_errors)\n                        + ". No model fallback was started."\n                    )\n                checkpoint = self._load_decision_checkpoint(goal, records)\n                checkpoint["stage_b_completed"] = True\n                checkpoint["stage_b_package"] = recompiled\n                checkpoint["stage_b_factset_sha256"] = str(\n                    checkpoint.get("stage_a_factset_sha256", "")\n                )\n                checkpoint["stage_b_package_sha256"] = hashlib.sha256(\n                    json.dumps(\n                        recompiled,\n                        ensure_ascii=False,\n                        sort_keys=True,\n                    ).encode("utf-8")\n                ).hexdigest().upper()\n                checkpoint["stage_b_validation_errors"] = []\n                checkpoint["decision_compiler"] = "runtime-crash-v4.0.5"\n                self._save_decision_checkpoint(goal, records, checkpoint)\n                self._last_decision_package = recompiled\n                print(\n                    "Decision repair completed by deterministic MainScreens "\n                    "compiler; no model repair was called."\n                )\n                return recompiled\n\n            exact_feedback = "\\n".join(\n                f"- {error}" for error in deterministic_errors\n            )\n            prompt = self.build_repair_prompt(\n'


class HotfixError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise HotfixError(f"Unable to decode {path}")


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    newline = "\r\n" if "\r\n" in source else "\n"
    old_n = old.replace("\n", newline)
    new_n = new.replace("\n", newline)
    count = source.count(old_n)
    if count != 1:
        raise HotfixError(
            f"Expected exactly one {label} block, found {count}. "
            "No files were changed."
        )
    return source.replace(old_n, new_n, 1)


def patch_source(source: str) -> str:
    patched = replace_exact(
        source,
        OLD_RESUME_BLOCK,
        NEW_RESUME_BLOCK,
        "Stage-B checkpoint resume",
    )
    patched = replace_exact(
        patched,
        OLD_REPAIR_INSERTION,
        NEW_REPAIR_INSERTION,
        "decision repair insertion",
    )
    ast.parse(patched)
    return patched


def matching_checkpoints() -> list[Path]:
    if not CHECKPOINT_DIR.is_dir():
        return []
    matches = []
    for path in CHECKPOINT_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        package = data.get("stage_b_package")
        guard = package.get("decision_guard", {}) if isinstance(package, dict) else {}
        if (
            isinstance(guard, dict)
            and guard.get("action")
            == "DETERMINISTIC_MAIN_SCREENS_INIT_COMPILER"
        ):
            matches.append(path)
    return sorted(matches)


def invalidate_checkpoint(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    data["stage_b_completed"] = False
    data["stage_b_package"] = None
    data["stage_b_factset_sha256"] = ""
    data["stage_b_package_sha256"] = ""
    data["stage_b_validation_errors"] = [
        "Invalidated by v4.0.5: completed deterministic Stage-B checkpoint "
        "must be revalidated and recompiled under the current semantic gate."
    ]
    data["decision_compiler"] = ""
    data["updated_utc"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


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


def targeted_acceptance(patched: str) -> list[str]:
    checks = [
        (
            "resumed Stage-B package is revalidated",
            "resume_errors = self.validate_decision_package(" in patched,
        ),
        (
            "invalid checkpoint is discarded",
            "discarded before deterministic recompilation" in patched,
        ),
        (
            "MainScreens repair uses deterministic compiler",
            "recompiled = self._compile_runtime_crash_decision(" in patched,
        ),
        (
            "MainScreens repair prohibits model fallback",
            patched.count("No model fallback was started.") >= 2,
        ),
        (
            "ordinary non-deterministic repair path remains",
            "prompt = self.build_repair_prompt(" in patched
            and 'stage="decision_repair"' in patched,
        ),
    ]
    failed = [name for name, passed in checks if not passed]
    if failed:
        raise HotfixError("Targeted acceptance failed: " + "; ".join(failed))
    return [f"[PASS] {name}" for name, _ in checks]


def main() -> int:
    target = locate_target()
    source = read_text(target)
    if (
        "Stage B: resumed revalidated decision package from checkpoint." in source
        and "Decision repair completed by deterministic MainScreens compiler" in source
    ):
        print("AI ENGINEERING WORKSPACE v4.0.5 HOTFIX: ALREADY APPLIED")
        print(f"Target: {target}")
        print(f"SHA-256: {sha256(target)}")
        return 0

    patched = patch_source(source)
    checks = targeted_acceptance(patched)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-UTC")
    backup_dir = AGENT.parent / "hotfix-backups" / f"v4.0.5-{stamp}"
    source_backup = backup_dir / target.relative_to(AGENT)
    source_backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, source_backup)

    checkpoint_backups: list[tuple[Path, Path]] = []
    for checkpoint in matching_checkpoints():
        backup = backup_dir / "decision_checkpoints" / checkpoint.name
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(checkpoint, backup)
        checkpoint_backups.append((checkpoint, backup))

    before_hash = sha256(target)

    try:
        target.write_text(patched, encoding="utf-8", newline="")

        for checkpoint, _backup in checkpoint_backups:
            invalidate_checkpoint(checkpoint)

        compile_result = run_command(
            [sys.executable, "-m", "py_compile", str(target)],
            cwd=AGENT,
            timeout=180,
        )
        if compile_result.returncode != 0:
            raise HotfixError("py_compile failed:\n" + compile_result.stdout)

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

        after_hash = sha256(target)
        manifest = {
            "version": VERSION,
            "target": str(target),
            "before_sha256": before_hash,
            "after_sha256": after_hash,
            "invalidated_checkpoints": [
                str(path) for path, _backup in checkpoint_backups
            ],
            "targeted_acceptance": checks,
            "workspace_acceptance_suite": str(suite),
            "workspace_acceptance_exit_code": suite_result.returncode,
        }
        (backup_dir / "hotfix-manifest.json").write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )
    except Exception:
        shutil.copy2(source_backup, target)
        for checkpoint, backup in checkpoint_backups:
            shutil.copy2(backup, checkpoint)
        raise

    print("=" * 72)
    print("AI ENGINEERING WORKSPACE v4.0.5 HOTFIX: PASS")
    print("=" * 72)
    print(f"Patched: {target}")
    print(f"Before SHA-256: {before_hash}")
    print(f"After SHA-256 : {after_hash}")
    for line in checks:
        print(line)
    print("[PASS] Existing Workspace acceptance suite")
    print(
        f"[PASS] Invalidated {len(checkpoint_backups)} matching Stage-B "
        "checkpoint(s) while preserving Stage-A evidence"
    )
    print(f"Backup: {backup_dir}")
    print()
    print("Correct behavior:")
    print("- completed Stage-B checkpoint is revalidated before use")
    print("- invalid checkpoint is discarded and deterministically recompiled")
    print("- deterministic MainScreens decisions never call model repair")
    print("- general tasks retain the existing bounded model-repair path")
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
