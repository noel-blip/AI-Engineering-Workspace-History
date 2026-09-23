@echo off
setlocal EnableExtensions
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo ERROR: python.exe was not found on PATH.
  exit /b 125
)
python VERIFY_UPDATE_PACKAGE.py --root "%~dp0"
if errorlevel 1 exit /b %errorlevel%
echo.
echo R8 is sealed. Unlock the Poco, keep USB connected, then PUT THE PHONE DOWN.
echo Autonomous Echo control will begin when the exact device becomes ready.
echo.
python run_autonomous_echo_r8.py
set "RC=%errorlevel%"
echo.
if "%RC%"=="0" (
  echo REAL AUTONOMOUS ECHO R8 RUN: PASS
) else (
  echo REAL AUTONOMOUS ECHO R8 RUN: STOPPED OR BLOCKED ^(exit %RC%^)
)
exit /b %RC%
