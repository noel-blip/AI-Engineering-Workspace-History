@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist "acceptance-logs" mkdir "acceptance-logs"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "TS=%%i"
set "OUT=acceptance-logs\native-vision-device-%TS%"
python main.py native-vision-device-probe --config "examples\config\workspace.local-ollama.json" --output-dir "%OUT%"
set "RC=%ERRORLEVEL%"
if %RC%==0 (
  echo NATIVE_VISION_DEVICE_PROBE: PASS
) else (
  echo NATIVE_VISION_DEVICE_PROBE: FAIL
)
exit /b %RC%
