@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if %ERRORLEVEL%==0 (
  py.exe -3 factory_v4_1_closure.py
) else (
  where python.exe >nul 2>nul
  if %ERRORLEVEL%==0 (
    python.exe factory_v4_1_closure.py
  ) else (
    echo Python was not found.
    exit /b 90
  )
)
set RC=%ERRORLEVEL%
echo.
echo Factory V4.1 launcher finished with exit code %RC%.
echo Return artifact: C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_V4_1.zip
echo SHA sidecar:    C:\Users\91939\Documents\PI_FACTORY_TEST\RETURN_TO_CHATGPT_FACTORY_V4_1.zip.sha256
exit /b %RC%
