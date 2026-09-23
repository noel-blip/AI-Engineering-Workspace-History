@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.1.1 Runtime Evidence Role Fix
echo ====================================================
echo Evidence-first transactional installation
echo.
python install_v4_1_1_runtime_evidence_role_fix.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v4.1.1 DID NOT COMMIT.
  echo Read the exact BLOCKED or FAILED evidence above.
) else (
  echo v4.1.1 COMMITTED.
)
echo.
pause
exit /b %RC%
