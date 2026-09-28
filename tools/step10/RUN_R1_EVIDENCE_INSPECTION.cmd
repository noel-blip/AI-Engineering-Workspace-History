@echo off
setlocal
cd /d "%~dp0\..\.."
echo ============================================================
echo STEP 10B - ROUND-1 RESULT EVIDENCE INSPECTION
echo ============================================================
echo Sanitized verdict/index extraction only.
echo No Round-1 artifact bytes are imported.
echo.
py -3 tools\step10\inspect_round1_evidence.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo STEP 10B R1 EVIDENCE INSPECTION: BLOCKED ^(exit %RC%^)
  exit /b %RC%
)
echo STEP 10B R1 EVIDENCE INSPECTION: FINISHED
exit /b 0
