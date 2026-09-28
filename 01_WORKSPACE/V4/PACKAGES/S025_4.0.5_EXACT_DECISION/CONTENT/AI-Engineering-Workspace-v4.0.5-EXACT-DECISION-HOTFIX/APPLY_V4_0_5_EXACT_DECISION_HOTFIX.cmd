@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.0.5 Exact Decision Hotfix
echo ====================================================
python apply_v4_0_5_exact_decision_hotfix.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo HOTFIX DID NOT COMMIT. Original source and checkpoints were restored.
) else (
  echo HOTFIX COMMITTED.
)
echo.
pause
exit /b %RC%
