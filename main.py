from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List

WORKSPACE_ROOT = Path(__file__).resolve().parent
os.chdir(WORKSPACE_ROOT)

from core.analysis_runner import run_analysis
from core.contract_runner import run_contract_cycle
from integrations.model_router import ModelRouter
from integrations.ollama_client import OllamaClient
from support.console import configure_console_output
from support.project_boundary import resolve_project_boundary
from support.workspace_paths import (
    CONFIG_PATH,
    LAST_PROJECT_PATH,
    MODELS_PATH,
    ensure_workspace_directories,
)

configure_console_output()
WORKSPACE_RELEASE = "6.1.0"


def load_config() -> Dict[str, Any]:
    """Load optional local settings while remaining compatible with old config.json."""
    config: Dict[str, Any] = {
        "ollama_url": "http://localhost:11434",
        "device": {"package_name": "iad1tya.echo.music.debug"},
    }
    if CONFIG_PATH.is_file():
        with CONFIG_PATH.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if not isinstance(loaded, dict):
            raise ValueError("config.json must be a JSON object.")
        config.update(loaded)
        device = loaded.get("device")
        if isinstance(device, dict):
            config["device"] = {
                "package_name": "iad1tya.echo.music.debug",
                **device,
            }
    ollama_url = str(config.get("ollama_url") or "http://localhost:11434").strip()
    if not ollama_url.startswith(("http://", "https://")):
        raise ValueError("ollama_url must begin with http:// or https://")
    config["ollama_url"] = ollama_url.rstrip("/")
    return config


def select_project(explicit_path: str = "") -> str:
    project_path = explicit_path.strip().strip('"')
    interactive = not bool(project_path)
    if project_path and not os.path.isdir(project_path):
        raise ValueError(f"Project folder does not exist: {project_path}")

    if not project_path and LAST_PROJECT_PATH.is_file():
        saved = LAST_PROJECT_PATH.read_text(encoding="utf-8").strip()
        if saved.startswith("PROJECT_PATH="):
            candidate = saved.replace("PROJECT_PATH=", "", 1)
            if os.path.isdir(candidate):
                print("\nLast Project:")
                print(candidate)
                if input("\nUse this project? (Y/N): ").strip().lower() == "y":
                    project_path = candidate

    while not project_path:
        entered = input("\nEnter project folder path:\n> ").strip().strip('"')
        if not os.path.isdir(entered):
            print("\n❌ Folder does not exist.")
            continue
        project_path = entered

    selected = os.path.abspath(project_path)
    boundary = resolve_project_boundary(selected)
    canonical = boundary.project_root
    print("\n✅ Project Selected")
    print(selected)
    if os.path.normcase(selected) != os.path.normcase(canonical):
        print("\n✅ Canonical Project Root")
        print(canonical)
    if interactive:
        LAST_PROJECT_PATH.parent.mkdir(parents=True, exist_ok=True)
        LAST_PROJECT_PATH.write_text(f"PROJECT_PATH={canonical}", encoding="utf-8")
    return canonical


def print_project_documentation(project_path: str) -> None:
    root = Path(project_path)
    names = (
        "PROJECT_STATE.md",
        "CHANGELOG.md",
        "KNOWLEDGE_BASE.md",
        "INVESTIGATION_LOG.md",
        "VISION.md",
        "WORKSPACE_SPECIFICATION.md",
    )
    present = [name for name in names if (root / name).is_file()]
    print("\nProject documentation detected:")
    if present:
        for name in present:
            print(f"- {name}")
    else:
        print("- None of the standard project documents were found.")
    print(
        "Documentation is inventory evidence only. v6 never edits documentation "
        "unless the owner-approved immutable contract explicitly includes it as a target."
    )


def load_request_file(path: str) -> str:
    request_path = Path(path).expanduser().resolve()
    if not request_path.is_file():
        raise ValueError(f"Request file does not exist: {request_path}")
    lines = request_path.read_text(encoding="utf-8-sig").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip() == "END":
        lines.pop()
    request = "\n".join(lines).strip()
    if not request:
        raise ValueError(f"Request file is empty: {request_path}")
    return request


def read_multiline_request() -> str:
    print("\nYou:")
    print("Paste or type one investigation/decision request.")
    print("Type END on a new line to send; type quit to exit.\n")
    lines: List[str] = []
    while True:
        line = input()
        if not lines and line.strip().lower() in {"quit", "exit"}:
            raise SystemExit
        if line.strip() == "END":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def run_analysis_cycle(
    *,
    project_path: str,
    goal: str,
    client: Any,
    model_router: ModelRouter,
) -> None:
    print("\n" + "=" * 70)
    print("PHASES 1–2 — READ-ONLY UNDERSTAND & DECIDE")
    print("=" * 70)
    print("This lane inventories evidence, reads complete selected files, and creates one ZIP.")
    print("It has no source-writing, build, repair, or Git-commit capability.")
    result = run_analysis(
        project_path=project_path,
        request=goal,
        client=client,
        model_router=model_router,
    )
    decision = result["result"]["decision"]
    print("\nOwner review status: " + str(decision.get("status", "UNKNOWN")))
    print("Evidence ZIP: " + result["zip_path"])
    print(
        "A READY_FOR_CONTRACT result is not permission for Qwen to implement. "
        "It is a bounded evidence package for the owner/architect to review before "
        "a separate immutable execution contract is created."
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "AI Engineering Workspace v6.1.0: read-only evidence analysis and "
            "one-cycle immutable contract execution"
        )
    )
    parser.add_argument(
        "--request-file",
        default="",
        help="Run one read-only evidence request from a UTF-8 text file.",
    )
    parser.add_argument(
        "--contract-file",
        default="",
        help="Execute one owner-approved immutable JSON change contract.",
    )
    parser.add_argument(
        "--project",
        default="",
        help="Use this project path without asking for project selection.",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Do not ask owner prompts; intended for controlled acceptance/replay only.",
    )
    return parser.parse_args()


def main() -> None:
    ensure_workspace_directories()
    args = parse_arguments()
    if args.request_file and args.contract_file:
        raise ValueError("Use either --request-file or --contract-file, not both.")

    print("=" * 70)
    print(f"AI Engineering Workspace v{WORKSPACE_RELEASE} — Evidence-First Contract Mode")
    print("=" * 70)
    print("Natural-language requests are read-only. Only sealed contracts can modify files.")

    config = load_config()
    project_path = select_project(args.project)
    print_project_documentation(project_path)

    model_router = ModelRouter(
        config_path=str(MODELS_PATH),
        ollama_url=str(config["ollama_url"]),
    )
    print("\nModel routes loaded:")
    for capability, candidates in model_router.describe_routes().items():
        print(f"- {capability}: {' -> '.join(candidates)}")

    client = OllamaClient(ollama_url=str(config["ollama_url"]))
    installed_models = client.health_check()
    print("\n✅ Local Ollama reachable: " + str(config["ollama_url"]))
    print("Installed models: " + (", ".join(installed_models) if installed_models else "none"))

    try:
        if args.contract_file:
            print("\nLoaded immutable contract: " + str(Path(args.contract_file).resolve()))
            status = run_contract_cycle(
                project_path=project_path,
                contract_path=args.contract_file,
                client=client,
                model_router=model_router,
                config=config,
                interactive=not args.non_interactive,
            )
            print("\nFinal contract status: " + status)
            return

        if args.request_file:
            goal = load_request_file(args.request_file)
            print("\nLoaded read-only request: " + str(Path(args.request_file).resolve()))
            run_analysis_cycle(
                project_path=project_path,
                goal=goal,
                client=client,
                model_router=model_router,
            )
            return

        while True:
            goal = read_multiline_request()
            if goal:
                run_analysis_cycle(
                    project_path=project_path,
                    goal=goal,
                    client=client,
                    model_router=model_router,
                )
    finally:
        client.unload_all_models()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrupted by user.")
    except SystemExit:
        print("\nEnding conversation.")
    except Exception as error:
        print("\n❌ Workspace failed safely.")
        print(f"{type(error).__name__}: {error}")
        sys.exit(1)
