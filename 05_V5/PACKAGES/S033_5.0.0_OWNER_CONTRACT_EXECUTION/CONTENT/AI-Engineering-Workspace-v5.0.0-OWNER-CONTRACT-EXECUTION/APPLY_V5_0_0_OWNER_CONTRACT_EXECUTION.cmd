@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v5.0.0 Owner Contract Execution
echo ====================================================
echo One consolidated transactional release
echo.
python install_v5_0_0_owner_contract_execution.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo v5.0.0 DID NOT COMMIT.
  echo Existing Workspace was restored.
) else (
  echo v5.0.0 COMMITTED.
)
echo.
pause
exit /b %RC%
