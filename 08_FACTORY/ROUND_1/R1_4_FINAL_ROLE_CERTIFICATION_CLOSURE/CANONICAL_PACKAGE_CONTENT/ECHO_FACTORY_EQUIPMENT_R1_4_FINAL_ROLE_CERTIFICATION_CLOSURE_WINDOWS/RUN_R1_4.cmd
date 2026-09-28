@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ============================================================
echo ECHO FACTORY - ROUND 1.4 FINAL ROLE CERTIFICATION CLOSURE
echo Sealed R1.3 evidence reuse - no model hunt - role tests only
echo ============================================================
echo.
where python >nul 2>nul || goto :python_missing
where ollama >nul 2>nul || goto :ollama_missing

echo [PRECHECK 1/2] Package integrity, baseline seal, role-closure invariants...
python tools\package_self_check.py || goto :precheck_fail

echo.
echo [PRECHECK 2/2] Offline acceptance tests...
python -m unittest discover -s tests -v || goto :precheck_fail

echo.
echo [RUN] Starting FINAL Round-1 role closure...
echo       Only invalidated R1.3 role evidence will run.
echo       Live evidence: %%LOCALAPPDATA%%\EchoFactory\R14\runs
echo.
python run_r1_4.py
set RC=%ERRORLEVEL%

echo.
if not "%RC%"=="0" (
  echo R1.4 stopped with exit code %RC%.
  echo Completed evidence is checkpointed. Use RESUME_R1_4.cmd.
  goto :finish_fail
)

echo ============================================================
echo R1.4 process completed.
echo Upload: LATEST_R1_4_RESULT.zip
echo Do not create another Round-1 qualifier unless evidence audit
echo proves a MATERIAL QUALIFIER DEFECT.
echo ============================================================
goto :finish_ok

:python_missing
echo ERROR: Python was not found on PATH.
goto :finish_fail
:ollama_missing
echo ERROR: Ollama was not found on PATH.
goto :finish_fail
:precheck_fail
echo ERROR: R1.4 precheck failed. Real qualification was NOT started.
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
