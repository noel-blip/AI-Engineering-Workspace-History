@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ============================================================
echo ECHO FACTORY - ROUND 1.3 PRODUCTION CERTIFICATION CLOSURE
echo Targeted rerun only - validated R1.2 evidence is reused
echo ============================================================
echo.
where python >nul 2>nul || goto :python_missing
where ollama >nul 2>nul || goto :ollama_missing

echo [PRECHECK 1/2] Package integrity, closure seals and embedded baseline...
python tools\package_self_check.py || goto :precheck_fail

echo.
echo [PRECHECK 2/2] Offline acceptance tests...
python -m unittest discover -s tests -v || goto :precheck_fail

echo.
echo [RUN] Starting targeted R1.3 local-model certification closure...
echo       Live evidence is stored under %%LOCALAPPDATA%%\EchoFactory\R13\runs
echo       Final easy-to-find ZIP will be copied beside this launcher.
echo.
python run_r1_3.py
set RC=%ERRORLEVEL%

echo.
if not "%RC%"=="0" (
  echo R1.3 stopped with exit code %RC%.
  echo Completed evidence is checkpointed. Use RESUME_R1_3.cmd rather than starting over.
  goto :finish_fail
)

echo ============================================================
echo R1.3 process completed.
echo Upload: LATEST_R1_3_RESULT.zip
echo Read FINAL_REPORT.md inside the result only after evidence audit.
echo ============================================================
goto :finish_ok

:python_missing
echo ERROR: Python was not found on PATH.
goto :finish_fail
:ollama_missing
echo ERROR: Ollama was not found on PATH.
goto :finish_fail
:precheck_fail
echo ERROR: R1.3 precheck failed. Real qualification was NOT started.
goto :finish_fail
:finish_ok
echo.
echo Press any key to close this window.
pause >nul
exit /b 0
:finish_fail
echo.
echo Press any key to close this window.
pause >nul
exit /b 1
