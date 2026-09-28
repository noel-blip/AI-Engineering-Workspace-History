@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 10C - ROUND-1 PROVENANCE RESOLUTION
echo ============================================================
echo Resolves duplicate baseline-audit provenance and original R1 output.
echo Read-only against historical artifacts. No artifact bytes imported.
echo.
py -3 tools\step10\resolve_round1_provenance.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 10C R1 PROVENANCE: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 10C R1 PROVENANCE: FINISHED
exit /b 0
