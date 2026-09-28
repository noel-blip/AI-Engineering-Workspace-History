@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 9 - FACTORY DONOR ARTIFACT DISCOVERY
echo ============================================================
echo Read-only discovery and hashing only.
echo Round 1 is excluded. No donor artifact bytes are imported.
echo.
py -3 tools\step9\discover_factory_donor_artifacts.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 9 DONOR DISCOVERY: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 9 DONOR DISCOVERY: FINISHED
exit /b 0
