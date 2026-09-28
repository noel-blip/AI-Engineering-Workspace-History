@echo off
setlocal EnableExtensions
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0UPDATE_WORKSPACE_R8_ADB_RESILIENCE.ps1"
set "RC=%errorlevel%"
echo.
if "%RC%"=="0" (
  echo R8 UPDATE LAUNCHER: PASS
  echo Next: when you are ready to put the Poco down, run RUN_RESUME_AUTONOMOUS_ECHO.cmd
) else (
  echo R8 UPDATE LAUNCHER: BLOCKED ^(exit %RC%^)
)
exit /b %RC%
