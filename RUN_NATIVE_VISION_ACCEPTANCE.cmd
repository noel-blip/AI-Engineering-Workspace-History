@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "acceptance-logs" mkdir "acceptance-logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "TS=%%i"
set "OUT=acceptance-logs\native-vision-acceptance-%TS%"
python main.py validate-native-vision --config "examples\config\workspace.local-ollama.json" --output-dir "%OUT%"
set "RC=%ERRORLEVEL%"
if %RC%==0 (
  echo NATIVE_VISION_ACCEPTANCE: PASS
) else (
  echo NATIVE_VISION_ACCEPTANCE: FAIL
)
exit /b %RC%
