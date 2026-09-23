@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: RUN_PHASE8_CONTRACT.cmd C:\path\to\owner-workspace-config.json
  echo The config must contain tested provider/model IDs and use environment-variable credentials.
  exit /b 40
)
python main.py run-task --config "%~1" --profile "examples\projects\echo-music.json" --request "examples\requests\echo-phase8-technical-metadata.json"
exit /b %ERRORLEVEL%
