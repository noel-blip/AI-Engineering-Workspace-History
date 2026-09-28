@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Echo Factory - Resume R1.2
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ============================================================================== 
echo RESUME ECHO FACTORY EQUIPMENT QUALIFICATION R1.2
echo ============================================================================== 
echo Completed tasks will be skipped from the newest incomplete run.
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python is not available on PATH.
  pause
  exit /b 2
)
where ollama >nul 2>nul
if errorlevel 1 (
  echo ERROR: Ollama is not available on PATH.
  pause
  exit /b 3
)

python tools\package_self_check.py
if errorlevel 1 (
  echo Package self-check failed. Resume blocked.
  pause
  exit /b 10
)

python run_r1_2.py --output-root "%~dp0runs" --resume latest
set RC=%ERRORLEVEL%

echo.
if "%RC%"=="0" (
  echo RESUMED RUN FINISHED.
  if exist "%~dp0LATEST_R1_2_RESULT.txt" type "%~dp0LATEST_R1_2_RESULT.txt"
) else (
  echo RESUME STOPPED WITH EXIT CODE %RC%.
  echo Model residency cleanup was attempted.
)
echo.
pause
exit /b %RC%
