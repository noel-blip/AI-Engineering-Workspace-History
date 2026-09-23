@echo off
setlocal EnableExtensions
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0UPDATE_WORKSPACE_NATIVE_VISION.ps1"
set "RC=%ERRORLEVEL%"
echo.
if %RC%==0 (
  echo UPDATE LAUNCHER: PASS
) else (
  echo UPDATE LAUNCHER: FAIL ^(exit %RC%^)
)
pause
exit /b %RC%
