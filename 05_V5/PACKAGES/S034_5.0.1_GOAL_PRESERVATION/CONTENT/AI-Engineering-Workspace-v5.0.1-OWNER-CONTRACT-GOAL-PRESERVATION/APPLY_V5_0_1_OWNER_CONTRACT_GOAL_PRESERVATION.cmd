@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v5.0.1
echo Owner Contract Goal Preservation
echo ====================================================
echo One-file transactional correction
echo.
python install_v5_0_1_owner_contract_goal_preservation.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v5.0.1 DID NOT COMMIT.
  echo Read the exact BLOCKED or FAILED evidence above.
) else (
  echo v5.0.1 COMMITTED.
)
echo.
pause
exit /b %RC%
