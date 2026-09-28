@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.1.0 Phase 7 Final Recovery
echo ====================================================
echo Evidence-first transactional installation
echo.
python install_v4_1_0_phase7_final_recovery.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo FINAL RECOVERY DID NOT COMMIT.
  echo Read the exact BLOCKED/FAILED evidence above.
) else (
  echo FINAL RECOVERY COMMITTED.
)
echo.
pause
exit /b %RC%
