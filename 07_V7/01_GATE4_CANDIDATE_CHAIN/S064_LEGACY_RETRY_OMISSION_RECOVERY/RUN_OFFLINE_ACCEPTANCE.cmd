@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "acceptance-logs" mkdir "acceptance-logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "TS=%%i"
set "LOG=acceptance-logs\offline-acceptance-%TS%.log"
set "RC=0"
(
  echo AI Engineering Workspace V7 Offline Acceptance
  echo Root: %CD%
  echo.
  python main.py verify-release --root "%CD%"
  if errorlevel 1 (
    echo.
    echo OFFLINE ACCEPTANCE: FAIL - release verification
    set "RC=1"
  ) else (
    python main.py self-test --start-dir "%CD%\tests"
    if errorlevel 1 (
      echo.
      echo OFFLINE ACCEPTANCE: FAIL - self-test
      set "RC=1"
    ) else (
      echo.
      echo OFFLINE ACCEPTANCE: PASS
    )
  )
) > "%LOG%" 2>&1
type "%LOG%"
echo.
echo Log: %CD%\%LOG%
exit /b %RC%
