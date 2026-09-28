@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ============================================================
echo ECHO FACTORY - RESUME ROUND 1.4 FINAL ROLE CLOSURE
echo Completed closure evidence is reused; no clean restart
echo ============================================================
echo.
where python >nul 2>nul || goto :fail
where ollama >nul 2>nul || goto :fail
python tools\package_self_check.py || goto :fail
python run_r1_4.py --resume latest
set RC=%ERRORLEVEL%
echo.
if not "%RC%"=="0" goto :fail
echo Resume/completion finished. Upload LATEST_R1_4_RESULT.zip when present.
echo Press any key to close this window.
pause >nul
exit /b 0
:fail
echo Resume did not complete. Existing evidence remains checkpointed.
echo Press any key to close this window.
pause >nul
exit /b 1
