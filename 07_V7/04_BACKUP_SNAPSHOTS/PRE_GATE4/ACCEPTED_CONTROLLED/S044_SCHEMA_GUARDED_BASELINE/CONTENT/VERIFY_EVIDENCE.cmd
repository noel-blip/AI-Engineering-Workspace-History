@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: VERIFY_EVIDENCE.cmd C:\path\to\task-evidence.zip
  exit /b 40
)
python main.py verify-evidence --archive "%~1"
exit /b %ERRORLEVEL%
