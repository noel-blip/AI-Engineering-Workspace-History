@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ============================================================
echo ECHO FACTORY - ROUND 1.5 FINAL ROLE CONTRACT CERTIFICATION
echo Sealed R1.4 evidence - real role tasks only - no model hunt
echo ============================================================
echo.
where python >nul 2>nul || goto :python_missing
where ollama >nul 2>nul || goto :ollama_missing

echo [PRECHECK 1/2] Package integrity, R1.4 baseline seal, role-contract invariants...
python tools\package_self_check.py || goto :precheck_fail

echo.
echo [PRECHECK 2/2] Offline acceptance tests...
python -m unittest discover -s tests -v || goto :precheck_fail

echo.
echo [RUN] Starting FINAL Round-1 production role contracts...
echo       Qwen3.5 4B: Scout role contract
echo       Qwen3.5 9B: Implementer role contract
echo       Existing valid Investigator/Reviewer/Vision evidence is reused.
echo       R1.4 CPU contention becomes a scheduler policy, not a role failure.
echo       Live evidence: %%LOCALAPPDATA%%\EchoFactory\R15\runs
echo.
python run_r1_5.py
set RC=%ERRORLEVEL%

echo.
if not "%RC%"=="0" (
  echo R1.5 stopped with exit code %RC%.
  echo Completed evidence is checkpointed. Use RESUME_R1_5.cmd.
  goto :finish_fail
)

echo ============================================================
echo R1.5 process completed.
echo Upload: LATEST_R1_5_RESULT.zip
echo Round 1 now ends on fair role-contract evidence.
echo ============================================================
goto :finish_ok

:python_missing
echo ERROR: Python was not found on PATH.
goto :finish_fail
:ollama_missing
echo ERROR: Ollama was not found on PATH.
goto :finish_fail
:precheck_fail
echo ERROR: R1.5 precheck failed. Real qualification was NOT started.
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
