@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1

echo ============================================================
echo ECHO FACTORY - RESUME ROUND 1.3
echo Reuses checkpointed evidence; completed work is not repeated
echo ============================================================
echo.
where python >nul 2>nul || goto :fail
where ollama >nul 2>nul || goto :fail
python tools\package_self_check.py || goto :fail
python run_r1_3.py --resume latest
set RC=%ERRORLEVEL%
echo.
if not "%RC%"=="0" (
  echo Resume stopped with exit code %RC%.
  goto :fail
)
echo Resume/completion finished. Upload LATEST_R1_3_RESULT.zip when present.
echo.
echo Press any key to close this window.
pause >nul
exit /b 0
:fail
echo Resume did not complete. Existing evidence remains checkpointed.
echo Press any key to close this window.
pause >nul
exit /b 1
