@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "FACTORY_ROOT=%USERPROFILE%\Documents\PI_FACTORY_TEST"
set "RETURN_ZIP=%FACTORY_ROOT%\RETURN_TO_CHATGPT_FACTORY_V4_1_6.zip"
set "RETURN_SHA=%RETURN_ZIP%.sha256"

echo ============================================================
echo Echo Factory V4.1.6 - Hermes adapter syntax closure + preserved Cline runtime
echo ============================================================
echo.
echo This window will show live stage progress and heartbeats.
echo On SUCCESS, Explorer will open with the return ZIP selected.
echo On FAILURE, Explorer will open the Factory folder and this CMD stays open.
echo.

where py.exe >nul 2>nul
if not errorlevel 1 (
  py.exe -3 factory_v4_1_6_closure.py
) else (
  where python.exe >nul 2>nul
  if not errorlevel 1 (
    python.exe factory_v4_1_6_closure.py
  ) else (
    echo ERROR: Python was not found.
    if exist "%FACTORY_ROOT%" start "" explorer.exe "%FACTORY_ROOT%"
    echo.
    pause
    exit /b 90
  )
)
set "RC=%ERRORLEVEL%"

echo.
echo ============================================================
echo Factory V4.1.6 finished with exit code %RC%.
echo ============================================================
echo.

if exist "%RETURN_ZIP%" (
  echo Return ZIP: %RETURN_ZIP%
  if exist "%RETURN_SHA%" echo SHA sidecar: %RETURN_SHA%
  start "" explorer.exe /select,"%RETURN_ZIP%"
) else (
  echo Return ZIP was not created.
  if exist "%FACTORY_ROOT%" start "" explorer.exe "%FACTORY_ROOT%"
)

if "%RC%"=="0" if exist "%RETURN_ZIP%" (
  echo.
  echo SUCCESS. Explorer is opening the completed artifact now.
  timeout /t 3 /nobreak >nul
  exit /b 0
)

echo.
echo The run did not achieve GOAL_ACHIEVED. The evidence folder/ZIP has been opened.
echo This window will remain open so the failure cannot disappear before you see it.
pause
exit /b %RC%
