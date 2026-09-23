@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo AI Engineering Workspace V7 Local-Only Owner Acceptance
echo ============================================================
echo.

call RUN_OFFLINE_ACCEPTANCE.cmd
if errorlevel 1 exit /b %ERRORLEVEL%

echo.
echo Running real structured-protocol checks against both local Ollama models...
call RUN_LOCAL_MODEL_ACCEPTANCE.cmd
if errorlevel 1 exit /b %ERRORLEVEL%

echo.
echo Installing transactionally...
powershell -NoProfile -ExecutionPolicy Bypass -File installer\INSTALL_WORKSPACE_V7.ps1
if errorlevel 1 exit /b %ERRORLEVEL%

echo.
echo Running installed Echo Music read-only preflight...
call "C:\Users\91939\Documents\Evidence Collection on Agent\WorkspaceV7\RUN_ECHO_PREFLIGHT.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%

echo.
echo OWNER_ACCEPTANCE: PASS
exit /b 0
