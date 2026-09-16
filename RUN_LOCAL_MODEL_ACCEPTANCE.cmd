@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "acceptance-logs" mkdir "acceptance-logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "TS=%%i"
set "OUT=acceptance-logs\local-model-acceptance-%TS%"
set "LOG=acceptance-logs\local-model-acceptance-%TS%.log"
set "WORKSPACE_LOCAL_ACCEPTANCE_LOG=%CD%\%LOG%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "& { & python main.py validate-local-models --config 'examples\config\workspace.local-ollama.json' --output-dir '%OUT%' 2>&1 | Tee-Object -FilePath $env:WORKSPACE_LOCAL_ACCEPTANCE_LOG; exit $LASTEXITCODE }"
set "RC=%ERRORLEVEL%"
echo.
if %RC%==0 (
  echo LOCAL_MODEL_ACCEPTANCE: PASS
) else (
  echo LOCAL_MODEL_ACCEPTANCE: FAIL
  echo See the typed provider failure above. Installation was not started.
)
echo Log: %CD%\%LOG%
exit /b %RC%
