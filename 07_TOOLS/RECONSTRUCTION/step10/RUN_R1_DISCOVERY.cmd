@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 10 - FACTORY ROUND-1 LINEAGE DISCOVERY
echo ============================================================
echo Read-only discovery and hashing only.
echo No Round-1 artifact bytes are imported.
echo.
py -3 tools\step10\discover_round1_lineage.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 10 ROUND-1 DISCOVERY: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 10 ROUND-1 DISCOVERY: FINISHED
exit /b 0
