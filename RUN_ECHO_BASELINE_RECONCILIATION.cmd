@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "WORKSPACE_LIVE_VIEW=1"
if not exist "runtime\live" mkdir "runtime\live"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "LIVE_TS=%%i"
set "WORKSPACE_LIVE_LOG=%CD%\runtime\live\baseline-live-%LIVE_TS%.jsonl"

echo ============================================================
echo Echo Music verified baseline reconciliation - LIVE WORKBENCH
echo ============================================================
echo You will see phases, engines, files, checkpoints, model-stream
echo progress, hashes, and safety gates. Hidden reasoning is never shown.
echo Echo Music remains untouched until exact owner approval.
echo Live event log: %WORKSPACE_LIVE_LOG%
echo ============================================================
echo.

set "TASK_ID=echo-baseline-reconciliation-20260801-production-facts"
if exist "runtime\tasks\%TASK_ID%\state.json" (
  python main.py resume-task --config "examples\config\workspace.local-ollama.json" --task "%TASK_ID%"
) else (
  python main.py run-task --config "examples\config\workspace.local-ollama.json" --profile "examples\projects\echo-music.json" --request "examples\requests\echo-baseline-reconciliation.json"
)
set "RC=%ERRORLEVEL%"
echo.
if %RC%==10 echo BASELINE_RECONCILIATION: READY_FOR_OWNER_APPROVAL
if %RC%==11 echo BASELINE_RECONCILIATION: WAITING_FOR_DEVICE_VERIFICATION
if %RC%==20 echo BASELINE_RECONCILIATION: BLOCKED_OR_RESUMABLE
if %RC%==30 echo BASELINE_RECONCILIATION: FAILED
echo Live event log: %WORKSPACE_LIVE_LOG%
exit /b %RC%
