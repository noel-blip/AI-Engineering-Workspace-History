@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo Workspace acceptance, guarded install, and baseline resume
echo ============================================================
echo.

call RUN_OWNER_ACCEPTANCE_AND_INSTALL.cmd
if errorlevel 1 (
    set "FINAL_RC=%ERRORLEVEL%"
    echo.
    echo ============================================================
    echo STOPPED: OWNER ACCEPTANCE OR INSTALLATION FAILED
    echo BASELINE RECONCILIATION WAS NOT STARTED
    echo ============================================================
    goto :finish
)

echo.
echo ============================================================
echo OWNER ACCEPTANCE PASSED - RECOVERING THE EXACT REJECTED CONTRACT TRANSACTION
echo ============================================================
cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7"
python.exe main.py reject-contract ^
  --config "examples\config\workspace.local-ollama.json" ^
  --task "echo-baseline-reconciliation-20260801-production-facts" ^
  --contract-sha256 "a529ebf33e5315e882517beccc0616f6be7325401332d1fd862f379c4f70d662" ^
  --reason "Independent owner review rejected the exact unsafe contract. If it was already archived, quarantine the stale DECIDE/provider artifacts left by the failed immediate resume, then regenerate DECIDE from preserved UNDERSTAND evidence."
if errorlevel 1 (
    set "FINAL_RC=%ERRORLEVEL%"
    echo.
    echo ============================================================
    echo STOPPED: EXACT CONTRACT REJECTION OR RECOVERY FAILED
    echo BASELINE RECONCILIATION WAS NOT RESUMED
    echo ============================================================
    goto :finish
)

echo.
echo ============================================================
echo EXACT REJECTION BOUNDARY CLEAN - RESUMING THE SAME TASK AT DECIDE
echo ============================================================
call RUN_ECHO_BASELINE_RECONCILIATION.cmd
set "FINAL_RC=%ERRORLEVEL%"

:finish
echo.
echo ============================================================
echo SESSION FINISHED - SEND THE FINAL OUTPUT TO CHATGPT
echo ============================================================
pause
exit /b %FINAL_RC%
