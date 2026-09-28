@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo Echo Factory - Equipment Qualification Round 1
echo LOCAL BRAIN CERTIFICATION
echo ============================================================
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python was not found on PATH.
  exit /b 2
)
where ollama >nul 2>nul
if errorlevel 1 (
  echo ERROR: Ollama was not found on PATH.
  exit /b 3
)
echo [1/2] Verifying qualification harness...
python self_test.py
if errorlevel 1 (
  echo.
  echo HARNESS SELF-TEST FAILED. Round 1 was NOT started.
  exit /b 10
)
echo.
echo [2/2] Starting local-only brain qualification...
python run_round1.py --output-root "%~dp0runs"
set RC=%ERRORLEVEL%
echo.
if not "%RC%"=="0" (
  echo ROUND 1 stopped with exit code %RC%.
  exit /b %RC%
)
echo Round 1 completed. See the newest folder and ZIP under:
echo %~dp0runs
endlocal
