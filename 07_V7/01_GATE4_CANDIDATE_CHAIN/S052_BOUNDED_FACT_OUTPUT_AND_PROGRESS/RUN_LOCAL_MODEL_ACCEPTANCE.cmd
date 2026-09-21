@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "acceptance-logs" mkdir "acceptance-logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "TS=%%i"
set "OUT=acceptance-logs\local-model-acceptance-%TS%"
set "LOG=acceptance-logs\local-model-acceptance-%TS%.log"
python main.py validate-local-models --config "examples\config\workspace.local-ollama.json" --output-dir "%OUT%" > "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
type "%LOG%"
echo.
if %RC%==0 (
  echo LOCAL_MODEL_ACCEPTANCE: PASS
) else (
  echo LOCAL_MODEL_ACCEPTANCE: FAIL
  echo Confirm that Ollama is running and both configured model tags are installed.
)
echo Log: %CD%\%LOG%
exit /b %RC%
