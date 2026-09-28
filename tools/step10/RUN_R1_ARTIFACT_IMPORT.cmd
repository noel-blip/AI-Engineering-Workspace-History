@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 10D - EXACT ROUND-1 ARTIFACT IMPORT
echo ============================================================
echo Preserves package source, run results and baselines separately.
echo Verifies hashes before and after copy.
echo.
py -3 tools\step10\import_round1_artifacts.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 10D R1 ARTIFACT IMPORT: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 10D R1 ARTIFACT IMPORT: FINISHED
exit /b 0
