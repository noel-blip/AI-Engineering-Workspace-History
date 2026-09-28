@echo off
setlocal
set "AGENT=C:\Users\91939\Documents\Evidence Collection on Agent\Agent"
set "PROJECT=C:\Users\91939\Downloads\Echo-Music-main\Echo-Music-main"
set "PYTHON=C:\Users\91939\AppData\Local\Programs\Python\Python312\python.exe"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if not exist "%PYTHON%" (
  echo BLOCKED: exact Python executable not found: %PYTHON%
  exit /b 1
)
if not exist "%AGENT%\requests\PHASE7_SECOND_RUNTIME_CRASH.txt" (
  echo BLOCKED: exact request file is missing.
  exit /b 1
)
"%PYTHON%" "%AGENT%\main.py" --project "%PROJECT%" --request-file "%AGENT%\requests\PHASE7_SECOND_RUNTIME_CRASH.txt"
exit /b %ERRORLEVEL%
