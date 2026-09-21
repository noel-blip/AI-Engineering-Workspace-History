@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title Echo Music Engineering Worksite
python.exe -m workspace.construction_site
set "FINAL_RC=%ERRORLEVEL%"

echo.
echo ============================================================
echo WORKSITE WINDOW FINISHED
if "%FINAL_RC%"=="10" echo A NEW SEALED PLAN IS WAITING FOR OWNER INSPECTION.
if "%FINAL_RC%"=="20" echo THE JOB STOPPED SAFELY AND REMAINS RESUMABLE.
if "%FINAL_RC%"=="30" echo THE JOB FAILED; CHECK THE SAVED TECHNICAL SESSION LOG.
echo ============================================================
pause
exit /b %FINAL_RC%
