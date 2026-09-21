@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "acceptance-logs" mkdir "acceptance-logs"
set LOG=acceptance-logs\echo-readonly-preflight.log
python main.py inspect-project --config "examples\config\workspace.local-ollama.json" --profile "examples\projects\echo-music.json" > "%LOG%" 2>&1
set RC=%ERRORLEVEL%
type "%LOG%"
echo.
if %RC%==0 (
  echo ECHO_READONLY_PREFLIGHT: PASS
) else (
  echo ECHO_READONLY_PREFLIGHT: FAIL
)
echo Log: %CD%\%LOG%
exit /b %RC%
