@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Echo Factory - R1.1 Production Qualifier Rebuild
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ==============================================================================
echo ECHO FACTORY - EQUIPMENT QUALIFICATION ROUND 1.1
echo PRODUCTION QUALIFIER REBUILD
echo ==============================================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python is not available on PATH.
  echo.
  pause
  exit /b 2
)

where ollama >nul 2>nul
if errorlevel 1 (
  echo ERROR: Ollama is not available on PATH.
  echo.
  pause
  exit /b 3
)

echo [PRECHECK 1/2] Package integrity and configuration...
python tools\package_self_check.py
if errorlevel 1 (
  echo.
  echo PACKAGE SELF-CHECK FAILED. Qualification was NOT started.
  pause
  exit /b 10
)

echo.
echo [PRECHECK 2/2] Offline acceptance tests...
python -m unittest discover -s tests -v
if errorlevel 1 (
  echo.
  echo OFFLINE ACCEPTANCE FAILED. Qualification was NOT started.
  pause
  exit /b 11
)

echo.
echo ==============================================================================
echo STARTING REAL LOCAL-BRAIN QUALIFICATION
echo CMD will show model, task, elapsed time, RAM, tools and recovery actions.
echo ==============================================================================
echo.
python run_r1_1.py --output-root "%~dp0runs"
set RC=%ERRORLEVEL%

echo.
echo ==============================================================================
if "%RC%"=="0" (
  echo ROUND 1.1 FINISHED.
  if exist "%~dp0LATEST_R1_1_RESULT.txt" (
    echo Evidence ZIP:
    type "%~dp0LATEST_R1_1_RESULT.txt"
  ) else (
    echo WARNING: completion returned success but latest-result pointer is missing.
  )
) else (
  echo ROUND 1.1 STOPPED WITH EXIT CODE %RC%.
  echo Completed tasks remain checkpointed.
  echo Use RESUME_R1_1.cmd after any infrastructure problem is resolved.
)
echo ==============================================================================
echo.
pause
exit /b %RC%
