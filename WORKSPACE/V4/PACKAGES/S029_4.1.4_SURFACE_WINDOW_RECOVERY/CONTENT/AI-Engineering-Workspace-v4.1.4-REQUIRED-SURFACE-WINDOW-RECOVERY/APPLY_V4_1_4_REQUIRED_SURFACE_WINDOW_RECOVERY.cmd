@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.1.4 Required-Surface Window Recovery
echo ====================================================
echo Evidence-first transactional installation
echo.
python install_v4_1_4_required_surface_window_recovery.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v4.1.4 DID NOT COMMIT.
  echo Read the exact BLOCKED or FAILED evidence above.
) else (
  echo v4.1.4 COMMITTED.
)
echo.
pause
exit /b %RC%
