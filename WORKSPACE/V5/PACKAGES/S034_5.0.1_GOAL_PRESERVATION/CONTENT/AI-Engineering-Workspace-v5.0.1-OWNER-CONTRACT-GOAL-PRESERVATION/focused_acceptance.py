from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace


def owner_goal() -> str:
    return """ECHO MUSIC — OWNER-APPROVED IMPLEMENTATION

OWNER APPROVAL: GRANTED FOR THE EXACT SCOPE BELOW.

======================================================================
EXACT FILE SCOPE
======================================================================

Allowed source changes:

1. ADD:

app/src/main/kotlin/com/music/echo/localmedia/LocalAudioTechnicalInfo.kt

2. MODIFY:

app/src/main/kotlin/com/music/echo/ui/utils/ShowMediaInfo.kt

3. MODIFY:

app/src/main/res/values/strings.xml

======================================================================
EXACT IMPLEMENTATION
======================================================================

A. LocalAudioTechnicalInfo.kt
Create a complete Kotlin file.

B. ShowMediaInfo.kt
Preserve fun ShowMediaInfo(videoId: String).

C. strings.xml
Add only missing strings.

Build:
gradlew.bat assembleArm64FossDebug

APK:
app/build/outputs/apk/arm64Foss/debug/app-arm64-foss-debug.apk

GROUPED DEVICE VERIFICATION
Run grouped phone verification.

GOAL_ACHIEVED
"""


class FakeResolver:
    def extract_approved_tasks(self, text):
        if "assembleArm64FossDebug" in text:
            return ["assembleArm64FossDebug"]
        return []


class FakeRouter:
    def resolve(self, *_args, **_kwargs):
        return "fake-model"


class FakeClient:
    def structured_chat(self, *_args, **_kwargs):
        return json.dumps(
            {
                "changes": [
                    {
                        "relative_path": (
                            "app/src/main/kotlin/com/music/echo/localmedia/"
                            "LocalAudioTechnicalInfo.kt"
                        ),
                        "operation": "create_file",
                        "new_text": (
                            "package com.music.echo.localmedia\n\n"
                            "data class LocalAudioTechnicalInfo(\n"
                            "    val sampleRateHz: Int?,\n"
                            ")\n"
                        ),
                    }
                ]
            }
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", required=True)
    args = parser.parse_args()

    agent = Path(args.agent).resolve()
    sys.path.insert(0, str(agent))

    try:
        from core.execution_engine import ExecutionEngine, ExecutionTaskType
        from engines.implementation_engine import ImplementationEngine
        from support.owner_contract import (
            owner_contract_model_projection,
            owner_contract_target_operations,
        )

        goal = owner_goal()
        plan = SimpleNamespace(
            goal=goal,
            target_files=[
                (
                    "app/src/main/kotlin/com/music/echo/localmedia/"
                    "LocalAudioTechnicalInfo.kt"
                ),
                (
                    "app/src/main/kotlin/com/music/echo/ui/utils/"
                    "ShowMediaInfo.kt"
                ),
                "app/src/main/res/values/strings.xml",
            ],
            implementation_tasks=[
                {
                    "description": (
                        "CREATE_FILE "
                        "app/src/main/kotlin/com/music/echo/localmedia/"
                        "LocalAudioTechnicalInfo.kt. Apply exact contract."
                    ),
                    "targets": [
                        (
                            "app/src/main/kotlin/com/music/echo/localmedia/"
                            "LocalAudioTechnicalInfo.kt"
                        )
                    ],
                    "operation": "create_file",
                    "owner_contract": True,
                },
                {
                    "description": (
                        "MODIFY_FILE "
                        "app/src/main/kotlin/com/music/echo/ui/utils/"
                        "ShowMediaInfo.kt. Apply exact contract."
                    ),
                    "targets": [
                        (
                            "app/src/main/kotlin/com/music/echo/ui/utils/"
                            "ShowMediaInfo.kt"
                        )
                    ],
                    "operation": "modify_file",
                    "owner_contract": True,
                },
                {
                    "description": (
                        "MODIFY_FILE app/src/main/res/values/strings.xml. "
                        "Apply exact contract."
                    ),
                    "targets": ["app/src/main/res/values/strings.xml"],
                    "operation": "modify_file",
                    "owner_contract": True,
                },
            ],
            verification_plan=[
                "Run approved Gradle task(s): assembleArm64FossDebug",
                (
                    "Run all approved device/runtime checks in one grouped "
                    "phone block."
                ),
            ],
            verification_only=False,
        )

        engine = ExecutionEngine(build_task_resolver=FakeResolver())
        queue = engine.create_queue(plan)

        assert queue.goal == goal.strip()
        assert "\nEXACT FILE SCOPE\n" in queue.goal

        operations = owner_contract_target_operations(queue.goal)
        new_target = (
            "app/src/main/kotlin/com/music/echo/localmedia/"
            "LocalAudioTechnicalInfo.kt"
        )
        assert operations[new_target] == "add"

        modify_tasks = [
            task
            for task in queue.tasks
            if task.task_type == ExecutionTaskType.MODIFY_FILE
        ]
        assert len(modify_tasks) == 3
        assert modify_tasks[0].payload["operation"] == "create_file"

        projection = owner_contract_model_projection(
            queue.goal,
            modify_tasks[0].targets,
        )
        assert "OWNER-APPROVED EXACT IMPLEMENTATION CONTRACT" in projection
        assert f"ADD: {new_target}" in projection

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            implementation = ImplementationEngine(
                FakeClient(),
                FakeRouter(),
                max_attempts=1,
                logs_dir=str(root / "logs"),
            )
            patch = implementation.generate_patch(
                str(root),
                queue.goal,
                modify_tasks[0],
            )

        assert patch.changes[0]["operation"] == "create_file"
        assert patch.changes[0]["relative_path"] == new_target

        print("=" * 72)
        print("v5.0.1 OWNER-CONTRACT GOAL PRESERVATION: PASS")
        print("=" * 72)
        print("Exact multiline contract preserved through queue: PASS")
        print("EXACT FILE SCOPE reparses during implementation: PASS")
        print("ADD operation remains create_file: PASS")
        print("Approved new-file patch generation reached: PASS")
        print("Model calls during installer acceptance: FAKE ONLY")
        return 0
    finally:
        sys.path.remove(str(agent))


if __name__ == "__main__":
    raise SystemExit(main())
