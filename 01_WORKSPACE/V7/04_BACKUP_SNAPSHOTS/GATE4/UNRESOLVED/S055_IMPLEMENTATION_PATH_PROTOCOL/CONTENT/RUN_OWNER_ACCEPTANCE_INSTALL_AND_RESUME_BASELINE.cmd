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
echo OWNER ACCEPTANCE PASSED - RESUMING BASELINE RECONCILIATION
echo ============================================================
cd /d "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7"
call RUN_ECHO_BASELINE_RECONCILIATION.cmd
set "FINAL_RC=%ERRORLEVEL%"

:finish
echo.
echo ============================================================
echo SESSION FINISHED - SEND THE FINAL OUTPUT TO CHATGPT
echo ============================================================
pause
exit /b %FINAL_RC%
