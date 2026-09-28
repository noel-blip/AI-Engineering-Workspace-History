@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo AI Engineering Workspace v4.0.2 Exact Hotfix
echo ====================================================
python apply_v4_0_2_exact_hotfix.py
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo HOTFIX DID NOT COMMIT. Original file was preserved or restored.
) else (
  echo HOTFIX COMMITTED.
)
echo.
pause
exit /b %RC%
