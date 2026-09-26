@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 8 - EXACT FOUNDATION EVIDENCE IMPORT
echo ============================================================
echo Verifies and archives S039, S040 and S041 only.
echo Historical accepted branches and tags are not modified.
echo.
py -3 tools\step8\import_foundation_evidence.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 8 FOUNDATION IMPORT: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 8 FOUNDATION IMPORT: PASS
exit /b 0
