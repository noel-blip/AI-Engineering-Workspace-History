@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 9C - EXACT FACTORY DONOR ARTIFACT IMPORT
echo ============================================================
echo Imports only pre-Round-1 donor evidence.
echo Exact source hashes and extracted-tree fingerprints are verified.
echo Round 1 remains excluded.
echo.
py -3 tools\step9\import_factory_donor_artifacts.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 9C DONOR ARTIFACT IMPORT: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 9C DONOR ARTIFACT IMPORT: FINISHED
exit /b 0
