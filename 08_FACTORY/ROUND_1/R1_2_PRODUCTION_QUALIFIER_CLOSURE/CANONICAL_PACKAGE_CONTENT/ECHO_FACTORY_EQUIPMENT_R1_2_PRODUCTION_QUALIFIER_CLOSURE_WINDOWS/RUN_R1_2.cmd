@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Echo Factory - R1.2 Production Qualifier Closure
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ============================================================================== 
echo ECHO FACTORY - EQUIPMENT QUALIFICATION ROUND 1.2
echo PRODUCTION CLOSURE - LOCAL BRAINS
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

echo [PRECHECK 1/2] Package integrity and production configuration...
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
echo STARTING REAL LOCAL-BRAIN QUALIFICATION R1.2
echo CMD shows model, phase, task, elapsed time, RAM, tools, recovery and escalation.
echo Fast paths do NOT permanently disable model capability: hard tasks may escalate to
echo bounded thinking when a completed fast answer is inadequate.
echo ============================================================================== 
echo.
python run_r1_2.py --output-root "%~dp0runs"
set RC=%ERRORLEVEL%

echo.
echo ============================================================================== 
if "%RC%"=="0" (
  echo ROUND 1.2 CAMPAIGN FINISHED.
  if exist "%~dp0LATEST_R1_2_RESULT.txt" (
    echo Evidence ZIP:
    type "%~dp0LATEST_R1_2_RESULT.txt"
  ) else (
    echo WARNING: completion returned success but latest-result pointer is missing.
  )
  echo.
  echo Read the final CMD banner for ROUND 1 PRODUCTION GRADE: PASS / NOT YET PASSED.
) else (
  echo ROUND 1.2 STOPPED WITH EXIT CODE %RC%.
  echo Completed tasks remain checkpointed.
  echo Model residency cleanup was attempted.
  echo Use RESUME_R1_2.cmd after any infrastructure problem is resolved.
)
echo ============================================================================== 
echo.
pause
exit /b %RC%
