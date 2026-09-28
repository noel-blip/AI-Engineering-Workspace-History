@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.2.1-R2 Task Intent Isolation
echo ====================================================
echo Evidence-first transactional installation
echo.
python install_v4_2_1_r2_task_intent_isolation.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v4.2.1-R2 DID NOT COMMIT.
  echo Read the exact BLOCKED or FAILED evidence above.
) else (
  echo v4.2.1-R2 COMMITTED.
)
echo.
pause
exit /b %RC%
