@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 10 FINAL - COMPLETE ROUND-1 RECONSTRUCTION
echo ============================================================
echo Transactional staging, exact preservation, import, audit and closure.
echo Historical source artifacts are read-only.
echo.
py -3 tools\step10\complete_round1_reconstruction.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 10 FINAL: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 10 FINAL: GOAL_ACHIEVED
exit /b 0
