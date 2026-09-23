@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.1.5 MainScreens Current-State Review
echo ====================================================
echo Evidence-first transactional installation
echo.
python install_v4_1_5_mainscreens_current_state_review.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v4.1.5 DID NOT COMMIT.
  echo Read the exact BLOCKED or FAILED evidence above.
) else (
  echo v4.1.5 COMMITTED.
)
echo.
pause
exit /b %RC%
